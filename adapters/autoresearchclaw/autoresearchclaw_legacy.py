#!/usr/bin/env python3
"""Port of the prior AutoResearchClaw Stage 8 idea-lock adapter.

The native Stage 8 synthesis writes ``research_idea.json`` and
``research_idea_lock_event.json`` before the first experiment. The handoff
validator later checks that the idea is framework-authored, locked before the
first experiment, and bound to the event by SHA-256.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path


class LegacyPatchError(RuntimeError):
    """The pinned upstream source no longer has the expected insertion point."""


TEMPLATE_ROOT = Path(__file__).resolve().parent / "legacy" / "templates"
PATCH_ROOT = Path(__file__).resolve().parent / "legacy" / "patches"


def render_config(template_text: str, *, model: str, base_url: str,
                  artifact_root: str, python_path: str) -> str:
    """Fill the topic config placeholders without embedding credentials."""
    return (
        template_text
        .replace("__OPENAI_MODEL__", model)
        .replace("__OPENAI_BASE_URL__", base_url)
        .replace("__ARTIFACT_ROOT__", artifact_root)
        .replace("__PYTHON_PATH__", python_path)
    )


def prepare_workspace(
    *,
    workspace: Path,
    framework_root: Path,
    topic: str,
    artifact_root: Path,
    model: str,
    base_url: str,
    scoring_dir: Path = Path("/arena-scoring"),
    input_dir: Path = Path("/input"),
    data_link: Path | None = None,
    dataset_target: Path = Path("/dataset"),
    apply_patches: bool = True,
) -> Path:
    """Lay out the framework, topic templates and config in the workspace.

    Only the PsyDefDetect route is ported so far. The framework source is copied
    into the workspace so the prior source patches can run against the same
    layout they were written for; the installed command still resolves the
    patched package through ``PYTHONPATH``.
    """
    if topic != "psydefdetect":
        raise LegacyPatchError(f"AutoResearchClaw legacy handoff is not ported for {topic}")
    workspace = Path(workspace)
    workspace.mkdir(parents=True, exist_ok=True)
    framework_root = Path(framework_root)
    if not framework_root.is_dir():
        raise LegacyPatchError(f"framework source is missing: {framework_root}")
    skip = {".git", ".venv", "__pycache__", ".pytest_cache", ".ruff_cache"}
    for item in framework_root.iterdir():
        if item.name in skip:
            continue
        destination = workspace / item.name
        if item.is_dir():
            shutil.copytree(item, destination, dirs_exist_ok=True)
        else:
            shutil.copy2(item, destination)

    template_dir = TEMPLATE_ROOT / topic
    if not template_dir.is_dir():
        raise LegacyPatchError(f"topic templates are missing: {template_dir}")
    (workspace / "evaluation_prompts").mkdir(exist_ok=True)
    (workspace / "automation" / "scripts").mkdir(parents=True, exist_ok=True)
    (workspace / "knowledge_base").mkdir(exist_ok=True)
    shutil.copy2(template_dir / "topic.txt", workspace / "topic.psydefdetect.txt")
    shutil.copy2(
        template_dir / "benchmark_knowledge.yaml",
        workspace / "psydefdetect_benchmark_knowledge.yaml",
    )
    for source in (template_dir / "evaluation_prompts").glob("*.md"):
        shutil.copy2(source, workspace / "evaluation_prompts" / source.name)
    shutil.copy2(
        template_dir / "automation" / "execution_budget.md",
        workspace / "automation" / "psydefdetect_execution_budget.md",
    )
    shutil.copy2(
        template_dir / "automation" / "contract.md",
        workspace / "automation" / "psydefdetect_contract.md",
    )
    shutil.copy2(
        template_dir / "execution_contract.md",
        workspace / "automation" / "execution_contract.md",
    )
    shutil.copy2(
        Path(scoring_dir) / "run_psydefdetect_local_score.py",
        workspace / "automation" / "scripts" / "run_psydefdetect_local_score.py",
    )
    shutil.copy2(
        Path(input_dir) / "psydefdetect_split.canonical.json",
        workspace / "automation" / "psydefdetect_split.json",
    )
    config_text = render_config(
        (template_dir / "config.yaml").read_text(encoding="utf-8"),
        model=model,
        base_url=base_url,
        artifact_root=str(artifact_root),
        python_path=sys.executable,
    )
    (workspace / "config.psydefdetect.yaml").write_text(config_text, encoding="utf-8")

    data_link = Path(data_link) if data_link is not None else Path("/") / "data" / "psydefdetect"
    data_link.parent.mkdir(parents=True, exist_ok=True)
    if data_link.is_symlink() or data_link.exists():
        if data_link.is_symlink():
            data_link.unlink()
        else:
            raise LegacyPatchError(f"dataset link path already exists and is not a symlink: {data_link}")
    os.symlink(Path(dataset_target), data_link, target_is_directory=True)

    if apply_patches:
        apply_legacy_patches(workspace)
    return workspace


def apply_legacy_patches(workspace: Path) -> None:
    """Apply the prior topic/framework/literature/idea-lock source patches."""
    workspace = Path(workspace)
    env = {**os.environ, "PYTHONPATH": str(workspace)}
    for script in ("psydefdetect.py", "literature_screen.py", "framework.py"):
        subprocess.run(
            [sys.executable, str(PATCH_ROOT / script), str(workspace)],
            cwd=str(workspace), env=env, check=True,
        )
    from topic_init_patch import patch_topic_init

    patch_topic_init(workspace / "researchclaw" / "pipeline" / "stage_impls" / "_topic.py")
    apply_stage8_idea_lock(workspace)


ADAPTER_FUNCTION = '''

def _framework_stage8_idea_fields(hypotheses_text: str) -> dict[str, object]:
    paragraphs = [part.strip() for part in hypotheses_text.split("\\n\\n") if part.strip()]

    def section(*keywords: str) -> str:
        active = False
        collected: list[str] = []
        for line in hypotheses_text.splitlines():
            normalized = line.strip()
            if normalized.startswith("#"):
                active = any(keyword in normalized.lower() for keyword in keywords)
                continue
            if active and normalized:
                collected.append(normalized)
        return "\\n".join(collected).strip()

    hypothesis = section("hypothesis") or (paragraphs[0] if paragraphs else "")
    method = section("method", "approach", "proposal") or hypotheses_text.strip()
    failures = section("failure", "risk", "limitation") or hypotheses_text.strip()
    discrimination = section("discrimin", "comparison", "experiment") or hypotheses_text.strip()
    return {
        "hypothesis": hypothesis,
        "method_rationale": method,
        "expected_failure_modes": failures,
        "comparison_logic": discrimination,
    }
'''

LOCK_CODE = '''    (stage_dir / "hypotheses.md").write_text(hypotheses_md, encoding="utf-8")

    locked_at = _utcnow_iso()
    lock_event_id = f"stage-08-research-idea-{locked_at}"
    idea_payload = {
        "framework": "AutoResearchClaw",
        "writer": "AutoResearchClaw",
        "framework_writer": "AutoResearchClaw",
        "topic": config.research.topic,
        "source_artifact": "stage-08/hypotheses.md",
        **_framework_stage8_idea_fields(hypotheses_md),
        "idea_locked_before_experiments": True,
        "lock_event_id": lock_event_id,
        "locked_at": locked_at,
    }
    idea_path = Path("/workspace/research_idea.json")
    idea_path.write_text(
        json.dumps(idea_payload, ensure_ascii=False, indent=2) + "\\n",
        encoding="utf-8",
    )
    lock_event = {
        "framework": "AutoResearchClaw",
        "framework_writer": "AutoResearchClaw",
        "event": "research_idea_locked",
        "event_id": lock_event_id,
        "owner": "framework",
        "writer": "AutoResearchClaw",
        "artifact": "research_idea.json",
        "source_artifact": "stage-08/hypotheses.md",
        "timestamp": locked_at,
        "artifact_sha256": hashlib.sha256(idea_path.read_bytes()).hexdigest(),
    }
    Path("/workspace/research_idea_lock_event.json").write_text(
        json.dumps(lock_event, ensure_ascii=False, indent=2) + "\\n",
        encoding="utf-8",
    )
    logger.info("Stage 8 framework-authored research idea locked before experiments")
'''


def verify_idea(workspace: Path) -> None:
    """Validate the framework-authored idea and its pre-experiment lock event."""
    workspace = Path(workspace)
    idea_path = workspace / "research_idea.json"
    trace_path = workspace / "experiment_trace.json"
    event_path = workspace / "research_idea_lock_event.json"
    for path in (idea_path, trace_path, event_path):
        if not path.is_file():
            raise LegacyPatchError(f"missing {path}")
    try:
        idea = json.loads(idea_path.read_text(encoding="utf-8"))
        trace = json.loads(trace_path.read_text(encoding="utf-8"))
        event = json.loads(event_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise LegacyPatchError(f"invalid JSON: {exc}") from exc
    if not isinstance(idea, dict) or idea.get("framework") != "AutoResearchClaw":
        raise LegacyPatchError("artifact is not marked as framework-authored")
    if idea.get("idea_locked_before_experiments") is not True:
        raise LegacyPatchError("idea_locked_before_experiments is not true")
    if not idea.get("source_artifact") or not str(idea["source_artifact"]).startswith("stage-08/"):
        raise LegacyPatchError("source_artifact is not the native Stage 8 synthesis output")
    for key in ("hypothesis", "method_rationale", "comparison_logic"):
        value = idea.get(key)
        if not isinstance(value, str) or not value.strip():
            raise LegacyPatchError(f"artifact lacks non-empty {key}")
    if not isinstance(idea.get("expected_failure_modes"), str) or not idea["expected_failure_modes"].strip():
        raise LegacyPatchError("artifact lacks non-empty expected_failure_modes")
    if not isinstance(event, dict) or event.get("event") != "research_idea_locked":
        raise LegacyPatchError("lock event is not a native research_idea_locked event")
    if event.get("owner") != "framework" or event.get("writer") != "AutoResearchClaw":
        raise LegacyPatchError("lock event is not framework-owned")
    if event.get("artifact") != "research_idea.json" or not event.get("event_id"):
        raise LegacyPatchError("lock event does not identify the idea artifact")
    actual_sha256 = hashlib.sha256(idea_path.read_bytes()).hexdigest()
    if event.get("artifact_sha256") != actual_sha256:
        raise LegacyPatchError("artifact hash does not match the framework lock event")
    if idea.get("lock_event_id") != event["event_id"]:
        raise LegacyPatchError("artifact lock_event_id does not match the framework lock event")
    if idea.get("locked_at") != event.get("timestamp"):
        raise LegacyPatchError("artifact locked_at does not match the framework lock timestamp")
    if trace.get("idea_artifact") != "research_idea.json":
        raise LegacyPatchError("experiment trace does not identify research_idea.json")
    if trace.get("idea_locked_before_experiments") is not True:
        raise LegacyPatchError("experiment trace does not confirm the pre-experiment lock")

    def parse_timestamp(value: object, name: str) -> datetime:
        if not isinstance(value, str) or not value:
            raise LegacyPatchError(f"missing {name}")
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as exc:
            raise LegacyPatchError(f"invalid {name}") from exc
        if parsed.tzinfo is None:
            raise LegacyPatchError(f"timezone missing from {name}")
        return parsed

    locked_at = parse_timestamp(event.get("timestamp"), "lock timestamp")
    first_experiment_at = parse_timestamp(
        trace.get("first_experiment_started_at"), "first_experiment_started_at"
    )
    if locked_at >= first_experiment_at:
        raise LegacyPatchError("framework idea lock did not precede the first experiment")


def apply_stage8_idea_lock(root: Path) -> bool:
    """Insert the framework-authored idea lock into ``_synthesis.py``.

    Returns ``True`` when the file was patched and ``False`` when it was already
    patched. Raises ``LegacyPatchError`` when the expected upstream anchors are
    missing, so a changed upstream cannot silently produce an unlocked idea.
    """
    path = Path(root) / "researchclaw" / "pipeline" / "stage_impls" / "_synthesis.py"
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise LegacyPatchError(f"cannot read {path}: {exc}") from exc
    if "def _framework_stage8_idea_fields(" in text:
        return False
    if "import hashlib\n" not in text:
        if "import json\n" not in text:
            raise LegacyPatchError(
                f"Stage 8 JSON import insertion point not found in {path}"
            )
        text = text.replace("import json\n", "import hashlib\nimport json\n", 1)
    marker = '    (stage_dir / "hypotheses.md").write_text(hypotheses_md, encoding="utf-8")\n'
    if marker not in text:
        raise LegacyPatchError(
            f"Stage 8 hypothesis artifact insertion point not found in {path}"
        )
    anchor = "\n\ndef _execute_hypothesis_gen("
    if anchor not in text:
        raise LegacyPatchError(
            f"Stage 8 hypothesis generator insertion point not found in {path}"
        )
    text = text.replace(anchor, ADAPTER_FUNCTION + anchor, 1)
    text = text.replace(marker, LOCK_CODE, 1)
    path.write_text(text, encoding="utf-8")
    return True