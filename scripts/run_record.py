#!/usr/bin/env python3
"""Structured attempt records for AutoResearch Arena runs.

The manifest is additive: legacy `workspace/`, `logs/e2e.log`,
`local_metrics.json` and batch `summary.json` remain readable. It records
execution, scoring, trajectory and process-review states separately, plus
artifact hashes and the exact provenance needed to decide whether a result is
rank-eligible.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import uuid
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROTOCOL_VERSION = "arena-run-manifest/v1"


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def new_attempt_id() -> str:
    return uuid.uuid4().hex


def _slug(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug or "model"


def _condition_id(topic: str, framework: str, model: str) -> str:
    """Stable logical condition id: task × framework × model configuration."""
    return f"{topic}--{framework}--{_slug(model)}"


def condition_id(topic: str, framework: str, model: str) -> str:
    return _condition_id(topic, framework, model)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def artifact_hashes(run_dir: Path, *, subdir: str = "workspace") -> dict[str, dict]:
    root = run_dir / subdir
    if not root.is_dir() or root.is_symlink():
        return {}
    rows: dict[str, dict] = {}
    for path in sorted(root.rglob("*")):
        if path.is_symlink() or not path.is_file():
            continue
        relative = path.relative_to(run_dir).as_posix()
        try:
            size = path.stat().st_size
            digest = sha256_file(path)
        except PermissionError:
            rows[relative] = {
                "size": _safe_size(path),
                "sha256": None,
                "readable": False,
                "reason": "permission_denied",
            }
        except OSError:
            rows[relative] = {
                "size": _safe_size(path),
                "sha256": None,
                "readable": False,
                "reason": "unreadable",
            }
        else:
            rows[relative] = {"size": size, "sha256": digest, "readable": True}
    return rows


def _safe_size(path: Path) -> int | None:
    try:
        return path.stat().st_size
    except OSError:
        return None


def dataset_fingerprint(dataset_root: Path | None) -> dict | None:
    if dataset_root is None:
        return None
    dataset_root = Path(dataset_root)
    markers = ["split_manifest.json", "dataset_manifest.json", "source_manifest.json"]
    files = {}
    for name in markers:
        path = dataset_root / name
        if path.is_file() and not path.is_symlink():
            files[name] = sha256_file(path)
    for candidate in (dataset_root / "scoring" / "metadata.json",
                      dataset_root / "visible-validation" / "metadata.json",
                      dataset_root / "public" / "dataset_manifest.json"):
        if candidate.is_file() and not candidate.is_symlink():
            files[candidate.relative_to(dataset_root).as_posix()] = sha256_file(candidate)
    return {"root": str(dataset_root), "markers": files} if files else {"root": str(dataset_root), "markers": {}}


def code_commit() -> str | None:
    try:
        return subprocess.check_output(
            ["git", "-C", str(ROOT), "rev-parse", "HEAD"],
            text=True, stderr=subprocess.DEVNULL,
        ).strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def provider_record(provider: dict[str, str]) -> dict:
    """Record model configuration without keys or private endpoints."""
    endpoint = provider.get("OPENAI_BASE_URL", "")
    return {
        "model": provider.get("OPENAI_MODEL"),
        "endpoint_sha256": sha256_bytes(endpoint.encode("utf-8")) if endpoint else None,
        "api_key_recorded": False,
        "credentials_recorded": False,
    }


def build_run_manifest(
    run_dir: Path,
    *,
    topic: str,
    framework: str,
    model: str,
    provider: dict[str, str],
    attempt_id: str | None = None,
    condition_id: str | None = None,
    adapter: dict | None = None,
    route: dict | None = None,
    dataset_root: Path | None = None,
    timeout_seconds: int | None = None,
) -> dict:
    run_dir = Path(run_dir)
    adapter = adapter or {}
    route = route or {}
    manifest = {
        "schema_version": PROTOCOL_VERSION,
        "attempt_id": attempt_id or new_attempt_id(),
        "condition_id": condition_id or _condition_id(topic, framework, model),
        "protocol_version": PROTOCOL_VERSION,
        "created_at": now_iso(),
        "updated_at": now_iso(),
        "code_commit": code_commit(),
        "topic": topic,
        "framework": framework,
        "model": model,
        "model_requested": model,
        "model_actual": None,
        "model_actual_source": "unknown",
        "provider": provider_record(provider),
        "upstream_commit": adapter.get("upstream_commit"),
        "image": route.get("image"),
        "dataset": dataset_fingerprint(dataset_root),
        "budget": {
            "timeout_seconds": timeout_seconds,
            "retry_policy": "single_attempt",
        },
        "execution": {
            "state": "pending",
            "log_path": "logs/e2e.log",
            "native_marker": route.get("native_marker"),
            "reason": None,
        },
        "scoring": {
            "state": "not_run",
            "score_path": None,
            "score": None,
            "score_source": None,
            "split": None,
            "rank_eligible": False,
            "attempt_id": attempt_id,
            "reason": None,
        },
        "trajectory": {"state": "not_requested", "path": None, "sha256": None, "reason": None},
        "review": {"state": "not_requested", "path": None, "reason": None},
        "selection": {
            "selected_experiment_id": None,
            "prediction_artifact": None,
            "verified": False,
        },
        "artifacts": artifact_hashes(run_dir),
    }
    write_manifest(run_dir / "run_manifest.json", manifest)
    return manifest


def write_manifest(path: Path, manifest: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def update_manifest(run_dir: Path, **updates: object) -> dict:
    path = Path(run_dir) / "run_manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    for key, value in updates.items():
        if isinstance(value, dict) and isinstance(manifest.get(key), dict):
            manifest[key] = {**manifest[key], **value}
        else:
            manifest[key] = value
    manifest["updated_at"] = now_iso()
    manifest["artifacts"] = artifact_hashes(Path(run_dir))
    write_manifest(path, manifest)
    return manifest


def refresh_artifacts(run_dir: Path) -> dict:
    return update_manifest(Path(run_dir))["artifacts"]