#!/usr/bin/env python3
"""Offline-first matrix scheduler for the 140 logical Arena conditions.

The matrix is task × framework × historical model label (5 × 7 × 4). It never
treats a historical score as a new-run input. Dry-run and preflight are fully
offline; `--run` is explicit and serial by default.

State is stored atomically in one JSON file. Each attempt gets its own
directory and attempt id; a retry never reuses an old success directory.
"""
from __future__ import annotations

import argparse
import csv
import fcntl
import hashlib
import json
import os
import subprocess
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import run_record  # noqa: E402
from preflight import historical_model_labels, preflight, resolve_model_alias  # noqa: E402

LEADERBOARD = ROOT / "results" / "leaderboard.csv"
ADAPTERS_DIR = ROOT / "adapters"
SCHEMA_VERSION = "arena-matrix/v1"
PROTOCOL_VERSION = "arena-matrix/v1"
DATASET_DIRS = {
    "arc_wbe_2026": "arc_white_box_estimation_2026",
    "psydefdetect": "psydefdetect",
    "tdc_admet_tox": "tdc_admet_tox",
    "mountaincar_continuous": "mountaincar_continuous",
    "babylm": "babylm",
}


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _normalize_name(value: str) -> str:
    normalized = "".join(ch.lower() if ch.isalnum() else "-" for ch in value)
    while "--" in normalized:
        normalized = normalized.replace("--", "-")
    return normalized.strip("-")


def adapter_manifests(adapters_dir: Path = ADAPTERS_DIR) -> dict[str, dict]:
    manifests = {}
    for path in sorted(Path(adapters_dir).glob("*/adapter.json")):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(payload, dict) and isinstance(payload.get("id"), str):
            manifests[payload["id"]] = payload
    return manifests


def framework_id_map(adapters_dir: Path = ADAPTERS_DIR) -> dict[str, str]:
    mapping: dict[str, str] = {}
    for framework_id, manifest in adapter_manifests(adapters_dir).items():
        mapping[framework_id] = framework_id
        name = manifest.get("name")
        if isinstance(name, str):
            mapping[name] = framework_id
            mapping[_normalize_name(name)] = framework_id
            mapping[name.lower()] = framework_id
    return mapping


def framework_for_display(display: str, adapters_dir: Path = ADAPTERS_DIR) -> str | None:
    mapping = framework_id_map(adapters_dir)
    return mapping.get(display) or mapping.get(_normalize_name(display)) or mapping.get(display.lower())


def load_conditions(leaderboard: Path = LEADERBOARD,
                    adapters_dir: Path = ADAPTERS_DIR) -> list[dict]:
    manifests = adapter_manifests(adapters_dir)
    conditions: dict[tuple[str, str, str], dict] = {}
    with Path(leaderboard).open(encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            topic = (row.get("topic") or "").strip()
            display = (row.get("framework") or "").strip()
            model = (row.get("model") or "").strip()
            if not topic or not display or not model:
                continue
            framework = framework_for_display(display, adapters_dir)
            key = (topic, framework or display, model)
            if key in conditions:
                continue
            manifest = manifests.get(framework or "", {})
            conditions[key] = {
                "condition_id": run_record.condition_id(topic, framework or display, model),
                "topic": topic,
                "framework": framework or _normalize_name(display),
                "framework_display": display,
                "framework_mapped": framework is not None,
                "model": model,
                "display_model": model,
                "adapter_commit": manifest.get("upstream_commit"),
                "historical_score_present": bool((row.get("value") or "").strip()),
            }
    return sorted(conditions.values(), key=lambda c: (c["topic"], c["framework"], c["model"]))


def matrix_version(conditions: list[dict] | None = None) -> str:
    conditions = conditions if conditions is not None else load_conditions()
    payload = {
        "protocol": PROTOCOL_VERSION,
        "conditions": [(c["topic"], c["framework"], c["model"], c.get("adapter_commit"))
                       for c in conditions],
        "leaderboard_sha256": run_record.sha256_file(LEADERBOARD),
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()[:16]


def condition_fingerprint(condition: dict, version: str, runtime: dict | None = None) -> str:
    payload = {
        "matrix_version": version,
        "protocol": PROTOCOL_VERSION,
        "condition_id": condition["condition_id"],
        "topic": condition["topic"],
        "framework": condition["framework"],
        "model": condition["model"],
        "actual_model": condition.get("actual_model"),
        "adapter_commit": condition.get("adapter_commit"),
        "runtime": runtime or {},
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()


def build_plan(conditions: list[dict], version: str | None = None) -> dict:
    version = version or matrix_version(conditions)
    rows = []
    for condition in conditions:
        rows.append({
            **{key: condition.get(key) for key in (
                "condition_id", "topic", "framework", "framework_display",
                "framework_mapped", "model", "display_model", "adapter_commit",
                "historical_score_present",
            )},
            "status": "planned",
            "attempt_id": None,
        })
    return {
        "schema_version": SCHEMA_VERSION,
        "matrix_version": version,
        "generated_at": now_iso(),
        "summary": {
            "conditions": len(rows),
            "topics": len({row["topic"] for row in rows}),
            "frameworks": len({row["framework"] for row in rows}),
            "models": len({row["display_model"] for row in rows}),
            "scope": "offline_enumeration",
            "historical_scores_used_as_input": False,
        },
        "conditions": rows,
    }


def read_env_file(path: Path | None) -> dict[str, str]:
    if path is None:
        return {}
    values = {}
    for number, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        key, separator, value = line.removeprefix("export ").partition("=")
        if not separator:
            raise SystemExit(f"invalid env assignment at {path}:{number}")
        if key.strip() in {"OPENAI_BASE_URL", "OPENAI_API_KEY", "OPENAI_MODEL"}:
            values[key.strip()] = value.strip().strip("\"'")
    return values


def provider_environment(env_file: Path | None = None) -> dict[str, str]:
    provider = read_env_file(env_file)
    for key in ("OPENAI_BASE_URL", "OPENAI_API_KEY", "OPENAI_MODEL"):
        if key in os.environ:
            provider[key] = os.environ[key]
    return provider


def load_model_map(path: Path | None = None, env: dict[str, str] | None = None) -> dict[str, str]:
    mapping = {}
    raw = (env if env is not None else os.environ).get("ARENA_MODEL_ALIASES", "").strip()
    if raw:
        try:
            value = json.loads(raw)
        except ValueError:
            value = None
        if isinstance(value, dict):
            mapping.update({k: v for k, v in value.items() if isinstance(k, str) and isinstance(v, str)})
    if path is not None:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            raise SystemExit(f"model map must be a JSON object: {path}")
        mapping.update({k: v for k, v in payload.items() if isinstance(k, str) and isinstance(v, str)})
    return mapping


def apply_model_map(conditions: list[dict], model_map: dict[str, str]) -> list[dict]:
    rows = []
    for condition in conditions:
        actual = model_map.get(condition["display_model"])
        rows.append({**condition, "actual_model": actual})
    return rows


def _blocked_report(condition: dict, reason: str, code: str) -> dict:
    return {
        "condition": condition,
        "status": "blocked",
        "reasons": [{"code": code, "message": reason, "blocking": True}],
        "checks": {},
        "scope": "offline_only",
        "account_verified": False,
    }


def preflight_conditions(conditions: list[dict], *, provider: dict[str, str],
                         model_map: dict[str, str] | None = None,
                         check_runtime: bool = False,
                         data_dir: Path | None = None,
                         preflight_fn=preflight) -> dict:
    model_map = model_map or {}
    manifests = adapter_manifests()
    labels = set(historical_model_labels())
    results = []
    for condition in conditions:
        actual = model_map.get(condition["display_model"])
        condition = {**condition, "actual_model": actual}
        manifest = manifests.get(condition["framework"])
        if manifest is None:
            result = _blocked_report(condition, "no built-in adapter manifest", "unknown_framework")
        elif condition["display_model"] in labels and actual is None:
            result = _blocked_report(
                condition,
                "historical display label has no local service-model mapping; "
                "provide ARENA_MODEL_ALIASES or --model-map",
                "historical_model_label_unmapped",
            )
        else:
            condition_provider = {
                **provider,
                "OPENAI_MODEL": actual or condition["display_model"],
            }
            result = preflight_fn(
                condition["topic"], manifest, model=actual or condition["display_model"],
                provider=condition_provider, check_runtime=check_runtime, data_dir=data_dir,
            )
            result = {"condition": condition, **result}
        results.append(result)
    counts: dict[str, int] = {}
    for result in results:
        counts[result["status"]] = counts.get(result["status"], 0) + 1
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": now_iso(),
        "scope": "runtime_probe" if check_runtime else "offline_only",
        "summary": {
            "conditions": len(results),
            "by_status": counts,
            "account_verified": False,
            "fresh_runs_started": 0,
        },
        "conditions": results,
    }


def _matches_selection(condition: dict, selectors: list[str]) -> bool:
    if not selectors:
        return True
    for selector in selectors:
        if selector == condition["condition_id"]:
            return True
        if selector in {
            f"{condition['topic']}:{condition['framework']}:{condition['model']}",
            f"{condition['topic']}:{condition['framework_display']}:{condition['display_model']}",
        }:
            return True
    return False


class Scheduler:
    def __init__(self, conditions: list[dict], *, state_path: Path,
                 executor=None, preflight_fn=None, matrix_version_value: str | None = None,
                 matrix_version: str | None = None,
                 provider: dict[str, str] | None = None,
                 model_map: dict[str, str] | None = None,
                 max_attempts: int = 5,
                 data_dir: Path | None = None,
                 timeout: int | None = None,
                 judge: bool = False):
        self.conditions = conditions
        self.state_path = Path(state_path)
        self.executor = executor or self._execute_with_arena
        self.preflight_fn = preflight_fn or self._preflight
        self.version = matrix_version or matrix_version_value or globals()["matrix_version"](conditions)
        self.provider = provider or {}
        self.model_map = model_map or {}
        self.max_attempts = max_attempts
        self.data_dir = Path(data_dir) if data_dir is not None else None
        self.timeout = timeout
        self.judge = judge

    def _runtime_for(self, condition: dict) -> dict:
        adapter = adapter_manifests().get(condition["framework"], {})
        dataset = None
        if self.data_dir is not None:
            dataset_dir = self.data_dir / DATASET_DIRS.get(condition["topic"], condition["topic"])
            dataset = run_record.dataset_fingerprint(dataset_dir)
        endpoint = self.provider.get("OPENAI_BASE_URL", "")
        return {
            "code_commit": run_record.code_commit(),
            "protocol": PROTOCOL_VERSION,
            "image": (adapter.get("topics") or {}).get(condition["topic"], {}).get("image"),
            "dataset": dataset,
            "endpoint_sha256": (hashlib.sha256(endpoint.encode("utf-8")).hexdigest()
                                if endpoint else None),
            "timeout_seconds": self.timeout,
            "max_attempts": self.max_attempts,
        }

    # ── state ────────────────────────────────────────────────────────────
    def _new_state(self) -> dict:
        return {
            "schema_version": SCHEMA_VERSION,
            "matrix_version": self.version,
            "created_at": now_iso(),
            "updated_at": now_iso(),
            "conditions": {},
        }

    def _load_state(self) -> dict:
        if self.state_path.is_file():
            state = json.loads(self.state_path.read_text(encoding="utf-8"))
            if not isinstance(state, dict) or not isinstance(state.get("conditions"), dict):
                raise SystemExit(f"invalid matrix state: {self.state_path}")
        else:
            state = self._new_state()
        for condition in self.conditions:
            state["conditions"].setdefault(condition["condition_id"], {
                "condition_id": condition["condition_id"],
                "topic": condition["topic"],
                "framework": condition["framework"],
                "framework_display": condition.get("framework_display"),
                "model": condition["model"],
                "display_model": condition.get("display_model"),
                "status": "pending",
                "attempts": [],
                "last_preflight": None,
                "blocked_reason": None,
            })
        return state

    def _save_state(self, state: dict) -> None:
        state["updated_at"] = now_iso()
        state["matrix_version"] = self.version
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.state_path.with_suffix(".tmp")
        temporary.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        temporary.replace(self.state_path)

    @staticmethod
    def _acquire_lock(state_path: Path):
        lock_path = Path(state_path).with_suffix(".lock")
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        lock = lock_path.open("a+")
        try:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            lock.close()
            raise SystemExit("another matrix run is active for this state file")
        return lock

    @staticmethod
    def _release_lock(lock) -> None:
        try:
            fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
        finally:
            lock.close()

    # ── preflight / execution adapters ───────────────────────────────────
    def _preflight(self, condition: dict) -> dict:
        manifests = adapter_manifests()
        manifest = manifests.get(condition["framework"])
        actual = condition.get("actual_model") or self.model_map.get(condition["display_model"])
        if manifest is None:
            return _blocked_report(condition, "no built-in adapter manifest", "unknown_framework")
        if condition["display_model"] in set(historical_model_labels()) and actual is None:
            return _blocked_report(
                condition, "historical display label has no local service-model mapping",
                "historical_model_label_unmapped",
            )
        condition_provider = {
            **self.provider,
            "OPENAI_MODEL": actual or condition["display_model"],
        }
        return preflight(
            condition["topic"], manifest, model=actual or condition["display_model"],
            provider=condition_provider, check_runtime=False,
        )

    def _execute_with_arena(self, condition: dict, attempt_dir: Path) -> dict:
        env = os.environ.copy()
        env.update({k: v for k, v in self.provider.items() if v})
        env["OPENAI_MODEL"] = condition.get("actual_model") or condition["display_model"]
        env["ARENA_ATTEMPT_ID"] = attempt_dir.name
        env["ARENA_CONDITION_ID"] = condition["condition_id"]
        command = [
            sys.executable, str(ROOT / "scripts" / "arena.py"), "run",
            "--topic", condition["topic"], "--framework", condition["framework"],
            "--run-dir", str(attempt_dir),
        ]
        if self.data_dir is not None:
            command.extend(["--data-dir", str(self.data_dir)])
        if self.judge:
            command.append("--judge")
        try:
            completed = subprocess.run(
                command, cwd=ROOT, env=env, capture_output=True, text=True,
                timeout=int(os.environ.get("ARENA_MATRIX_TIMEOUT", "0") or 0) or None,
            )
        except subprocess.TimeoutExpired:
            return {"status": "interrupted", "reason": "execution timed out"}
        summaries = sorted(attempt_dir.glob("*/summary.json"))
        if summaries:
            rows = json.loads(summaries[-1].read_text(encoding="utf-8"))
            row = next((row for row in rows if row.get("topic") == condition["topic"]
                        and row.get("framework") == condition["framework"]), None)
            if isinstance(row, dict):
                return {
                    "status": row.get("status"),
                    "run_dir": row.get("directory"),
                    "scoring_state": row.get("scoring_state"),
                    "rank_eligible": row.get("rank_eligible"),
                    "score": row.get("score"),
                    "review_state": row.get("review_state"),
                    "reason": row.get("reason"),
                    "attempt_id": row.get("attempt_id"),
                    "score": row.get("score"),
                    "model_actual": row.get("model_actual"),
                    "model_usage": row.get("model_usage"),
                    "cost": row.get("cost"),
                }
        if completed.returncode != 0:
            return {
                "status": "failed",
                "reason": (completed.stderr or completed.stdout).strip()[-2000:] or
                          f"arena exited {completed.returncode}",
            }
        return {"status": "failed", "reason": "arena produced no batch summary"}

    # ── run ──────────────────────────────────────────────────────────────
    def _condition_result_status(self, result: dict) -> tuple[str, dict]:
        raw = str(result.get("status") or "failed")
        scoring = result.get("scoring_state")
        if raw == "completed":
            if scoring == "framework_self_reported":
                status = "self_reported"
            elif scoring in {"not_run", "validation_only"}:
                status = "score_missing"
            elif result.get("rank_eligible") is False:
                status = "score_missing"
            else:
                status = "succeeded"
        elif raw in {"score_failed", "score_missing"}:
            status = raw
        elif raw in {"blocked", "unsupported"}:
            status = raw
        elif raw == "interrupted":
            status = "interrupted"
        else:
            status = "failed"
        return status, {
            "score": result.get("score"),
            "rank_eligible": bool(result.get("rank_eligible", False)),
            "scoring_state": scoring,
            "review_state": result.get("review_state"),
            "runner_attempt_id": result.get("attempt_id"),
            "model_actual": result.get("model_actual"),
            "model_usage": result.get("model_usage"),
            "cost": result.get("cost"),
        }

    def _attempt_intact(self, attempt: dict) -> bool:
        run_dir = Path(str(attempt.get("run_dir") or ""))
        if not run_dir.is_dir():
            return False
        manifest_path = run_dir / "run_manifest.json"
        if not manifest_path.is_file():
            return True
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return False
        if not isinstance(manifest, dict):
            return False
        if (manifest.get("execution") or {}).get("state") != "completed":
            return False
        artifacts = manifest.get("artifacts")
        if isinstance(artifacts, dict):
            for relative, row in artifacts.items():
                if not isinstance(row, dict):
                    continue
                path = run_dir / relative
                if path.is_symlink() or not path.is_file():
                    return False
                if row.get("sha256") and run_record.sha256_file(path) != row["sha256"]:
                    return False
        return True

    def _attempt_status_from_manifest(self, attempt: dict) -> str | None:
        if not self._attempt_intact(attempt):
            return None
        run_dir = Path(str(attempt.get("run_dir") or ""))
        manifest_path = run_dir / "run_manifest.json"
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if not isinstance(manifest, dict):
            return None
        execution = manifest.get("execution") or {}
        scoring = manifest.get("scoring") or {}
        if execution.get("state") != "completed":
            return None
        attempt["score"] = scoring.get("score")
        attempt["rank_eligible"] = bool(scoring.get("rank_eligible", False))
        attempt["scoring_state"] = scoring.get("state")
        attempt["runner_attempt_id"] = manifest.get("attempt_id")
        attempt["model_actual"] = manifest.get("model_actual")
        if scoring.get("state") == "framework_self_reported":
            return "self_reported"
        if scoring.get("state") == "independent_score":
            return "succeeded"
        return None

    def run(self, *, select: list[str] | None = None, limit: int | None = None,
            retry_failed: bool = False, resume: bool = True) -> dict:
        lock = self._acquire_lock(self.state_path)
        try:
            state = self._load_state()
            # A process that died mid-attempt leaves running/unknown evidence.
            # First adopt a genuinely completed runner manifest; otherwise mark
            # the attempt interrupted rather than blindly re-billing it.
            for row in state["conditions"].values():
                if row.get("status") != "running":
                    continue
                adopted = None
                for attempt in row.get("attempts", []):
                    if attempt.get("status") == "running":
                        adopted = self._attempt_status_from_manifest(attempt)
                        if adopted:
                            attempt["status"] = adopted
                            attempt["finished_at"] = attempt.get("finished_at") or now_iso()
                row["status"] = adopted or "interrupted"
                if not adopted:
                    for attempt in row.get("attempts", []):
                        if attempt.get("status") == "running":
                            attempt["status"] = "interrupted"
                            attempt["reason"] = attempt.get("reason") or "process ended while running"
                            attempt["finished_at"] = attempt.get("finished_at") or now_iso()
            self._save_state(state)

            executed = 0
            if limit == 0:
                return state
            for condition in self.conditions:
                if not _matches_selection(condition, select or []):
                    continue
                row = state["conditions"][condition["condition_id"]]
                fingerprint = condition_fingerprint(
                    condition, self.version, self._runtime_for(condition)
                )
                attempts = row.setdefault("attempts", [])
                latest = attempts[-1] if attempts else None
                invalidated = False
                if latest and latest.get("status") in {"succeeded", "self_reported"}:
                    intact = (
                        latest.get("fingerprint") == fingerprint
                        and self._attempt_intact(latest)
                    )
                    if intact:
                        continue
                    latest["status"] = "interrupted"
                    latest["reason"] = "recorded artifacts are absent or the runtime fingerprint changed"
                    invalidated = True
                if (not invalidated and latest and latest.get("status") in {
                    "failed", "score_failed", "score_missing", "interrupted"
                } and not retry_failed):
                    continue
                if retry_failed and latest is None:
                    continue
                if (retry_failed and not invalidated
                        and latest.get("status") not in {
                            "failed", "score_failed", "score_missing", "interrupted"
                        }):
                    continue
                if len(attempts) >= self.max_attempts:
                    continue

                result = self.preflight_fn(condition)
                status = result.get("status")
                if status in {"blocked", "unsupported"}:
                    row["status"] = status
                    row["last_preflight"] = result
                    row["blocked_reason"] = "; ".join(
                        reason.get("message", reason.get("code", "blocked"))
                        for reason in result.get("reasons", [])
                    )
                    row["updated_at"] = now_iso()
                    self._save_state(state)
                    continue

                attempt_id = run_record.new_attempt_id()
                attempt_dir = self.state_path.parent / "attempts" / condition["condition_id"] / attempt_id
                attempt = {
                    "attempt_id": attempt_id,
                    "status": "running",
                    "started_at": now_iso(),
                    "finished_at": None,
                    "run_dir": str(attempt_dir),
                    "fingerprint": fingerprint,
                    "score": None,
                    "rank_eligible": False,
                    "scoring_state": None,
                    "review_state": None,
                    "runner_attempt_id": None,
                    "model_actual": condition.get("actual_model") or condition.get("display_model"),
                    "reason": None,
                    "model_usage": None,
                    "cost": None,
                    "api_calls": None,
                }
                attempts.append(attempt)
                row["status"] = "running"
                row["latest_attempt"] = attempt_id
                self._save_state(state)
                started = time.monotonic()
                try:
                    raw_result = self.executor(condition, attempt_dir)
                except KeyboardInterrupt:
                    attempt.update({
                        "status": "interrupted", "finished_at": now_iso(),
                        "reason": "process interrupted",
                        "duration_seconds": round(time.monotonic() - started, 3),
                    })
                    row["status"] = "interrupted"
                    self._save_state(state)
                    raise
                except Exception as exc:  # noqa: BLE001
                    raw_result = {"status": "failed", "reason": str(exc)}
                attempt_status, details = self._condition_result_status(raw_result)
                attempt.update({
                    "status": attempt_status,
                    "finished_at": now_iso(),
                    "duration_seconds": round(time.monotonic() - started, 3),
                    "run_dir": raw_result.get("run_dir") or str(attempt_dir),
                    "reason": raw_result.get("reason"),
                    **details,
                })
                row["status"] = attempt_status
                row["updated_at"] = now_iso()
                self._save_state(state)
                executed += 1
                if limit is not None and executed >= limit:
                    break
            return state
        finally:
            self._release_lock(lock)

    # ── reports ──────────────────────────────────────────────────────────
    def summary(self) -> dict:
        state = self._load_state()
        by_condition: dict[str, int] = {}
        by_attempt: dict[str, int] = {}
        attempts = 0
        for row in state["conditions"].values():
            by_condition[row["status"]] = by_condition.get(row["status"], 0) + 1
            for attempt in row.get("attempts", []):
                attempts += 1
                status = attempt.get("status", "unknown")
                by_attempt[status] = by_attempt.get(status, 0) + 1
        return {
            "schema_version": SCHEMA_VERSION,
            "matrix_version": self.version,
            "conditions": len(state["conditions"]),
            "attempts": attempts,
            "by_condition_status": by_condition,
            "by_attempt_status": by_attempt,
            "denominator": "logical conditions; attempts are counted separately",
            "historical_scores_used_as_input": False,
        }


def export_csv(scheduler: Scheduler, path: Path) -> None:
    state = scheduler._load_state()
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = []
    for condition in scheduler.conditions:
        row = state["conditions"][condition["condition_id"]]
        latest = row["attempts"][-1] if row.get("attempts") else {}
        rows.append({
            "condition_id": condition["condition_id"],
            "topic": condition["topic"],
            "framework": condition["framework"],
            "framework_display": condition.get("framework_display"),
            "model": condition["display_model"],
            "status": row.get("status"),
            "attempts": len(row.get("attempts", [])),
            "attempt_id": latest.get("attempt_id"),
            "run_dir": latest.get("run_dir"),
            "scoring_state": latest.get("scoring_state"),
            "review_state": latest.get("review_state"),
            "score": latest.get("score"),
            "rank_eligible": latest.get("rank_eligible"),
            "reason": latest.get("reason") or row.get("blocked_reason"),
        })
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]) if rows else ["condition_id"])
        writer.writeheader()
        writer.writerows(rows)


def _write_json(path: Path | None, payload: dict) -> None:
    if path is None:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true", help="enumerate conditions offline")
    mode.add_argument("--preflight", action="store_true", help="classify conditions offline")
    mode.add_argument("--run", action="store_true", help="execute selected conditions")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--csv", type=Path)
    parser.add_argument("--state", type=Path, default=ROOT / "runs" / "matrix-state.json")
    parser.add_argument("--select", action="append", default=[],
                        help="condition id or topic:framework:model")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--retry-failed", action="store_true")
    parser.add_argument("--model-map", type=Path)
    parser.add_argument("--env-file", type=Path)
    parser.add_argument("--check-runtime", action="store_true")
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data")
    parser.add_argument("--max-attempts", type=int, default=5)
    parser.add_argument("--timeout", type=int)
    parser.add_argument("--judge", action="store_true")
    args = parser.parse_args(argv)
    if args.limit is not None and args.limit < 0:
        parser.error("--limit must be zero or positive")
    if args.max_attempts < 1:
        parser.error("--max-attempts must be positive")

    conditions = load_conditions()
    version = matrix_version(conditions)
    model_map = load_model_map(args.model_map)
    conditions = apply_model_map(conditions, model_map)
    if args.select:
        conditions = [condition for condition in conditions
                      if _matches_selection(condition, args.select)]
        if not conditions:
            parser.error("no condition matched --select")
    env_file = args.env_file
    if env_file is None and (ROOT / ".env").is_file():
        env_file = ROOT / ".env"
    provider = provider_environment(env_file)
    if args.dry_run:
        _write_json(args.out, build_plan(conditions, version))
        return 0
    if args.preflight:
        report = preflight_conditions(
            conditions, provider=provider,
            model_map=model_map, check_runtime=args.check_runtime, data_dir=args.data_dir,
        )
        _write_json(args.out, report)
        return 0

    scheduler = Scheduler(
        conditions, state_path=args.state, matrix_version=version,
        provider=provider, model_map=model_map,
        max_attempts=args.max_attempts, data_dir=args.data_dir,
        timeout=args.timeout, judge=args.judge,
    )
    scheduler.run(select=[], limit=args.limit, retry_failed=args.retry_failed)
    summary = scheduler.summary()
    if args.csv:
        export_csv(scheduler, args.csv)
    _write_json(args.out, {"summary": summary, "conditions": [
        {"condition_id": condition["condition_id"],
         "status": scheduler._load_state()["conditions"][condition["condition_id"]]["status"]}
        for condition in conditions
    ]})
    failed_states = {"failed", "score_failed", "score_missing", "interrupted"}
    return 0 if not (failed_states & set(summary["by_condition_status"])) else 1


if __name__ == "__main__":
    raise SystemExit(main())