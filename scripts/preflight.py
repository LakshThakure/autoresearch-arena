#!/usr/bin/env python3
"""Offline-first adapter preflight shared by the runner and the matrix scheduler.

The preflight answers one question before any download, image build or paid
model call: can this topic/framework/model configuration be attempted, and if
not, exactly which evidence is missing?

It deliberately does not:
  * contact a model provider or claim an account/key is usable;
  * pull, build or inspect Docker images unless ``check_runtime=True``;
  * rewrite a display-model label into a different service model.

Statuses:
  ready               all known requirements are satisfied
  needs_verification  attemptable, but an unverifiable prerequisite remains
  blocked             a known prerequisite is missing; do not spend money
  unsupported         the adapter does not declare this route
"""
from __future__ import annotations

import csv
import json
import os
import platform as platform_module
import re
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HISTORICAL_RESULTS = ROOT / "results" / "leaderboard.csv"

PROVIDER_KEYS = ("OPENAI_BASE_URL", "OPENAI_API_KEY", "OPENAI_MODEL")

# These are the model identifiers the pinned AI-Scientist-v2 tree accepts on
# both its LLM and VLM paths. They are service-returned identifiers, never
# historical display labels.
AI_SCIENTIST_V2_SUPPORTED_MODELS = (
    "gpt-4o-2024-05-13",
    "gpt-4o-2024-08-06",
    "gpt-4o-mini-2024-07-18",
)

COMMON_ARTIFACTS = ("research_idea.json", "experiment_trace.json", "final_report.md")
TOPIC_ARTIFACTS = {
    "psydefdetect": ("predictions.jsonl", "submission.csv"),
    "arc_wbe_2026": ("estimator.py", "submission.json"),
    "tdc_admet_tox": ("predictions.csv",),
    "mountaincar_continuous": ("config.yaml", "src", "checkpoints"),
    "babylm": (),
}
TOPIC_DATASET_DIRS = {
    "psydefdetect": "psydefdetect",
    "arc_wbe_2026": "arc_white_box_estimation_2026",
    "tdc_admet_tox": "tdc_admet_tox",
    "mountaincar_continuous": "mountaincar_continuous",
    "babylm": "babylm",
}

# A subdirectory that a native framework commonly writes into, while the
# runner only reads root-level contract artifacts.
_SUBDIR_OUTPUTS = re.compile(
    r"(?:/workspace/|workspace\s*/\s*[\"'])(native-artifacts|outputs?|results?|runs?|experiments?)(?:[/\"']|$)"
)


def historical_model_labels() -> list[str]:
    """Read the reviewed paper snapshot instead of hardcoding labels.

    The labels are display names. They are not service model IDs and must not
    be treated as evidence that an upstream framework supports them.
    """
    try:
        with HISTORICAL_RESULTS.open(encoding="utf-8-sig", newline="") as handle:
            rows = list(csv.DictReader(handle))
    except OSError:
        return []
    return sorted({row["model"] for row in rows if row.get("model")})


def resolve_model_alias(model: str, env: dict[str, str] | None = None) -> str | None:
    """Resolve an explicit local alias, never an implicit fallback.

    ``ARENA_MODEL_ALIASES`` is a JSON object, for example
    ``{"Display-Name": "service-model-id"}``. Only an explicit mapping is
    accepted; a missing mapping leaves the label unresolved.
    """
    raw = (env if env is not None else os.environ).get("ARENA_MODEL_ALIASES", "").strip()
    if not raw:
        return None
    try:
        aliases = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(aliases, dict):
        return None
    value = aliases.get(model)
    return value if isinstance(value, str) and value.strip() else None


def _reason(code: str, message: str, *, blocking: bool = True) -> dict:
    return {"code": code, "message": message, "blocking": blocking}


def _preflight_reasons(
    topic_id: str,
    adapter: dict,
    *,
    model: str,
    provider: dict[str, str] | None,
    check_runtime: bool,
    system: dict[str, str] | None,
    env: dict[str, str] | None,
    data_dir: Path | None,
) -> tuple[list[dict], dict]:
    reasons: list[dict] = []
    checks: dict[str, object] = {}
    identifier = adapter["id"]
    route = (adapter.get("topics") or {}).get(topic_id)
    checks["route_declared"] = route is not None
    if route is None:
        reasons.append(
            _reason("unsupported_route", f"{identifier} does not declare the {topic_id} route")
        )
        return reasons, checks
    if "reason" in route:
        reasons.append(_reason("unsupported_route", str(route["reason"])))
        return reasons, checks

    # ── Model identity and framework-native capability ────────────────────
    checks["model"] = model
    labels = historical_model_labels()
    resolved = resolve_model_alias(model, env)
    checks["resolved_model"] = resolved
    if resolved is not None and resolved != model:
        checks["model_alias_applied"] = True
    effective_model = resolved or model
    if identifier == "ai-scientist-v2":
        if model in labels:
            reasons.append(
                _reason(
                    "historical_model_label_unmapped",
                    "AI-Scientist-v2 received a historical display label without an "
                    "authorized service mapping. Provide the actual service-returned model ID "
                    "and evidence that it is vision-capable; a label is not a model ID.",
                )
            )
        elif effective_model not in AI_SCIENTIST_V2_SUPPORTED_MODELS:
            reasons.append(
                _reason(
                    "model_not_in_native_allowlist",
                    "AI-Scientist-v2's native LLM and VLM paths only accept "
                    + ", ".join(AI_SCIENTIST_V2_SUPPORTED_MODELS)
                    + ". Pass one of those service model IDs or an explicit reviewed alias.",
                )
            )
        checks["vision_capability_verified"] = effective_model in AI_SCIENTIST_V2_SUPPORTED_MODELS

    provider = provider or {}
    provider_model = str(provider.get("OPENAI_MODEL") or "").strip()
    if provider_model and provider_model != model:
        reasons.append(
            _reason(
                "model_mismatch",
                f"configured provider model {provider_model!r} does not match requested {model!r}",
            )
        )
    missing_credentials = [key for key in PROVIDER_KEYS if not str(provider.get(key) or "").strip()]
    checks["credentials_present"] = not missing_credentials
    if missing_credentials:
        reasons.append(
            _reason(
                "missing_credentials",
                "missing model configuration: " + ", ".join(missing_credentials),
            )
        )
    checks["account_verified"] = False  # preflight never claims a paid account works

    # ── Platform and runtime ──────────────────────────────────────────────
    system = system or {
        "machine": platform_module.machine(),
        "platform": platform_module.system(),
    }
    checks["system"] = dict(system)
    if identifier == "aris" and str(system.get("machine", "")).lower() not in {
        "x86_64",
        "amd64",
    }:
        reasons.append(
            _reason(
                "unsupported_architecture",
                "ARIS ships an upstream Linux x86_64 binary; "
                f"this host reports {system.get('machine')!r}.",
            )
        )
    if route.get("gpu"):
        checks["gpu_required"] = True
        if check_runtime and shutil.which("nvidia-smi") is None:
            reasons.append(_reason("gpu_unavailable", "route requires a GPU but nvidia-smi is absent"))
    else:
        checks["gpu_required"] = False

    if check_runtime:
        docker = shutil.which("docker")
        checks["docker"] = docker
        if docker is None:
            reasons.append(_reason("docker_unavailable", "docker executable is not on PATH"))
        else:
            probe = subprocess.run(
                ["docker", "info", "--format", "{{.ServerVersion}}"],
                capture_output=True,
                text=True,
                check=False,
                timeout=30,
            )
            checks["docker_server"] = probe.returncode == 0
            if probe.returncode != 0:
                reasons.append(
                    _reason("docker_unavailable", "docker daemon is not reachable")
                )
            elif "dockerfile" in route:
                reasons.append(
                    _reason(
                        "image_build_required",
                        "route builds its runtime from an adapter Dockerfile; "
                        "the image is not assumed to exist.",
                        blocking=False,
                    )
                )
            elif route.get("image"):
                inspect = subprocess.run(
                    ["docker", "image", "inspect", route["image"]],
                    capture_output=True,
                    text=True,
                    check=False,
                    timeout=30,
                )
                checks["image_cached"] = inspect.returncode == 0
                if inspect.returncode != 0:
                    reasons.append(
                        _reason(
                            "image_not_cached",
                            f"image {route['image']} is not present locally",
                            blocking=False,
                        )
                    )

    # ── Dataset and output-shape checks ───────────────────────────────────
    if data_dir is not None:
        dataset = Path(data_dir) / TOPIC_DATASET_DIRS.get(topic_id, topic_id)
        checks["dataset_root"] = str(dataset)
        checks["dataset_prepared"] = dataset.is_dir()
        if not dataset.is_dir():
            reasons.append(
                _reason(
                    "dataset_not_prepared",
                    f"dataset is not materialized at {dataset}",
                    blocking=False,
                )
            )

    launch_file = adapter.get("directory")
    checks["required_artifacts"] = [
        *COMMON_ARTIFACTS,
        *TOPIC_ARTIFACTS.get(topic_id, ()),
    ]
    if isinstance(launch_file, Path):
        entry = launch_file / "launch.py"
        try:
            source = entry.read_text(encoding="utf-8", errors="replace")
        except OSError:
            source = ""
        if _SUBDIR_OUTPUTS.search(source):
            reasons.append(
                _reason(
                    "output_subdirectory_risk",
                    "adapter source references a workspace subdirectory while the runner "
                    "only accepts root-level contract artifacts; verify the native finalizer.",
                    blocking=False,
                )
            )
        checks["adapter_entry"] = str(entry)
    return reasons, checks


def preflight(
    topic_id: str,
    adapter: dict,
    *,
    model: str,
    provider: dict[str, str] | None = None,
    check_runtime: bool = False,
    system: dict[str, str] | None = None,
    env: dict[str, str] | None = None,
    data_dir: Path | None = None,
) -> dict:
    reasons, checks = _preflight_reasons(
        topic_id,
        adapter,
        model=model,
        provider=provider,
        check_runtime=check_runtime,
        system=system,
        env=env,
        data_dir=data_dir,
    )
    if any(reason["code"] == "unsupported_route" for reason in reasons):
        status = "unsupported"
    elif any(reason["blocking"] for reason in reasons):
        status = "blocked"
    elif reasons:
        status = "needs_verification"
    else:
        status = "ready"
    return {
        "condition": {"topic": topic_id, "framework": adapter.get("id"), "model": model},
        "status": status,
        "reasons": reasons,
        "checks": checks,
        "scope": "runtime_probe" if check_runtime else "offline_only",
        "account_verified": False,
    }