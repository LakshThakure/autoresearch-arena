#!/usr/bin/env python3
"""Resolve a run directory's task/framework/model identity without guessing.

Order of evidence:
  1. run_manifest.json (the runner's structured record)
  2. the batch summary.json that names this run directory
  3. an explicit legacy directory-name pattern, only when both tokens match a
     known topic and a known built-in adapter
  4. insufficient evidence (never a guessed identity)

Model identity is only read from (1) or (2). A directory name never proves
which service model actually ran.
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ADAPTERS_DIR = ROOT / "adapters"

TOPIC_FAMILIES = {
    "arc_wbe_2026": "arc",
    "arc": "arc",
    "psydefdetect": "psydef",
    "psydef": "psydef",
    "tdc_admet_tox": "tdc",
    "tdc": "tdc",
    "mountaincar_continuous": "mountaincar",
    "mountaincar": "mountaincar",
    "babylm": "babylm",
}
CANONICAL_TOPIC = {
    "arc": "arc_wbe_2026",
    "psydef": "psydefdetect",
    "tdc": "tdc_admet_tox",
    "mountaincar": "mountaincar_continuous",
    "babylm": "babylm",
}
TOPIC_IDS = tuple(topic for topic in TOPIC_FAMILIES if topic not in {"arc", "psydef", "tdc", "mountaincar"})
TOPIC_TOKENS = tuple(sorted(TOPIC_FAMILIES, key=len, reverse=True))


def known_frameworks() -> tuple[str, ...]:
    names = []
    for path in sorted(ADAPTERS_DIR.glob("*/adapter.json")):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        identifier = payload.get("id")
        if isinstance(identifier, str) and identifier:
            names.append(identifier)
    return tuple(sorted(set(names), key=len, reverse=True))


def _read_json(path: Path) -> object | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _manifest_candidates(run_dir: Path) -> list[Path]:
    return [
        run_dir / "run_manifest.json",
        run_dir / "workspace" / "run_manifest.json",
    ]


def _from_manifest(run_dir: Path) -> dict[str, object] | None:
    for path in _manifest_candidates(run_dir):
        payload = _read_json(path)
        if not isinstance(payload, dict):
            continue
        nested = payload.get("condition")
        topic = payload.get("topic") or (nested.get("topic") if isinstance(nested, dict) else None)
        framework = payload.get("framework") or (nested.get("framework") if isinstance(nested, dict) else None)
        if "model_actual" in payload:
            model = payload.get("model_actual")
            model_source = "run_manifest_actual" if isinstance(model, str) and model.strip() else "unknown"
        else:
            model = payload.get("model")
            model_source = "run_manifest" if isinstance(model, str) and model.strip() else "unknown"
        if not topic and not framework and not model:
            continue
        return {
            "topic": topic if isinstance(topic, str) else None,
            "framework": framework if isinstance(framework, str) else None,
            "model": model if isinstance(model, str) and model.strip() else None,
            "model_source": model_source,
            "attempt_id": payload.get("attempt_id"),
            "condition_id": payload.get("condition_id"),
            "identity_source": "run_manifest",
            "identity_reason": None,
            "manifest_path": str(path),
        }
    return None


def _from_summary(run_dir: Path) -> dict[str, object] | None:
    summary_path = run_dir.parent / "summary.json"
    payload = _read_json(summary_path)
    if not isinstance(payload, list):
        return None
    for row in payload:
        if not isinstance(row, dict):
            continue
        directory = row.get("directory")
        if not isinstance(directory, str):
            continue
        if Path(directory).resolve() != run_dir.resolve() and Path(directory).name != run_dir.name:
            continue
        topic = row.get("topic")
        framework = row.get("framework")
        if "model_actual" in row:
            model = row.get("model_actual")
            model_source = "batch_summary_actual" if isinstance(model, str) and model.strip() else "unknown"
        else:
            model = row.get("model")
            model_source = "batch_summary" if isinstance(model, str) and model.strip() else "unknown"
        return {
            "topic": topic if isinstance(topic, str) else None,
            "framework": framework if isinstance(framework, str) else None,
            "model": model if isinstance(model, str) and model.strip() else None,
            "model_source": model_source,
            "attempt_id": row.get("attempt_id"),
            "condition_id": row.get("condition_id"),
            "identity_source": "batch_summary",
            "identity_reason": None,
            "manifest_path": str(summary_path),
        }
    return None


def _legacy_directory(run_dir: Path) -> dict[str, object] | None:
    name = run_dir.name
    frameworks = known_frameworks()

    if "--" in name:
        left, right = name.split("--", 1)
        if left in TOPIC_FAMILIES and right in frameworks:
            topic, framework = left, right
        elif right in TOPIC_FAMILIES and left in frameworks:
            topic, framework = right, left
        else:
            return None
        return {
            "topic": CANONICAL_TOPIC.get(topic, topic),
            "framework": framework,
            "model": None,
            "model_source": "unknown",
            "attempt_id": None,
            "condition_id": None,
            "identity_source": "legacy_directory",
            "identity_reason": "legacy directory name contains no model identity",
            "manifest_path": None,
        }

    # <framework>-<topic>-<timestamp> (rules §5.2), including hyphenated ids.
    for framework in frameworks:
        prefix = framework + "-"
        if not name.startswith(prefix):
            continue
        remainder = name[len(prefix):]
        for token in TOPIC_TOKENS:
            if remainder == token or remainder.startswith(token + "-"):
                return {
                    "topic": CANONICAL_TOPIC.get(token, token),
                    "framework": framework,
                    "model": None,
                    "model_source": "unknown",
                    "attempt_id": None,
                    "condition_id": None,
                    "identity_source": "legacy_directory",
                    "identity_reason": "legacy directory name contains no model identity",
                    "manifest_path": None,
                }
    return None


def resolve_run_identity(run_dir: Path) -> dict[str, object]:
    run_dir = Path(run_dir).resolve()
    for resolver in (_from_manifest, _from_summary, _legacy_directory):
        result = resolver(run_dir)
        if result is not None:
            return result
    return {
        "topic": None,
        "framework": None,
        "model": None,
        "model_source": "unknown",
        "attempt_id": None,
        "condition_id": None,
        "identity_source": "insufficient",
        "identity_reason": (
            "no run_manifest.json, no matching batch summary.json, and the directory "
            "name does not contain a known topic/framework pair"
        ),
        "manifest_path": None,
    }