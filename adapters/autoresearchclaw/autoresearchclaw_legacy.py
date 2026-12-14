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
    apply_host_scoring_boundary(workspace)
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

def apply_host_scoring_boundary(root: Path) -> None:
    """Retarget the ported patch from old eval scoring to the Arena host scorer.

    The prior harness mounted evaluation labels and required the generated code
    to call the local scorer and write ``score.json``. The Arena runner keeps
    evaluation labels on the host. Rewrite the patched code-generation prompt,
    delivery markers, and runtime handoff validator so the same pipeline uses a
    train-internal holdout and leaves the official score to the host.
    """
    import re

    root = Path(root)
    code_generation = root / "researchclaw/pipeline/stage_impls/_code_generation.py"
    code_agent = root / "researchclaw/pipeline/code_agent.py"
    execution = root / "researchclaw/pipeline/stage_impls/_execution.py"
    for path in (code_generation, code_agent, execution):
        if not path.is_file():
            raise LegacyPatchError(f"host-scoring boundary target is missing: {path}")

    # 1) Replace the old package/scorer prompt with the host-scoring prompt.
    text = code_generation.read_text(encoding="utf-8")
    start = 'if "psydefdetect" in config.research.topic.lower():\n        pkg_hint = ('
    end = '\n        )\n\n    # --- Compute budget hint ---'
    i, j = text.find(start), text.find(end)
    if i < 0 or j < 0:
        raise LegacyPatchError("AutoResearchClaw package-guidance prompt block not found")
    new_prompt = '''if "psydefdetect" in config.research.topic.lower():
        pkg_hint = (
            "\\nPSYDEFDETECT PACKAGE CONTRACT: Experiment code may use only Python "
            "standard library, numpy, pandas, and scikit-learn. Do not import "
            "statsmodels, torch, transformers, or any package outside "
            "config.experiment.sandbox.allowed_imports. Training rows have labels; "
            "evaluation rows do not. Fit and select only on train_record_ids; never "
            "read, require, or assert a label for an eval row. Use a deterministic "
            "stratified holdout from training ids for selection. The generated "
            "main.py MUST run exactly two framework-selected conditions, write "
            "/workspace/predictions.jsonl for every eval id, "
            "/workspace/experiment_trace.json with internal_validation_score "
            "values, and /workspace/final_report.md. Do not write "
            "/workspace/score.json and do not call the local scorer. The trace MUST "
            "include experiment_id, internal_validation_score, "
            "selected_experiment_id, framework_native_execution=true, "
            "consumed_topic_input=true (boolean true, never a dict), "
            "workspace_trace_root=/workspace, prediction_artifact, "
            "idea_artifact=research_idea.json, idea_locked_before_experiments=true, "
            "framework_internal_model=<OPENAI_MODEL>, "
            "framework_internal_api_base_url=<OPENAI_BASE_URL>, and "
            "first_experiment_started_at=<ISO-8601 timestamp after the idea lock>. "
            "No fallback scorer is allowed.\\n"'''
    text = text[:i] + new_prompt + text[j:]
    code_generation.write_text(text, encoding="utf-8")

    # 2) Replace delivery-marker tuples in both validators.
    markers = (
        "/workspace/predictions.jsonl",
        "/workspace/experiment_trace.json",
        "/workspace/final_report.md",
        "experiments",
        "experiment_id",
        "internal_validation_score",
        "selected_experiment_id",
        "framework_native_execution",
        "consumed_topic_input",
        "workspace_trace_root",
        "prediction_artifact",
        "idea_artifact",
        "research_idea.json",
        "idea_locked_before_experiments",
        "framework_internal_model",
        "framework_internal_api_base_url",
        "OPENAI_MODEL",
        "OPENAI_BASE_URL",
    )
    marker_pattern = re.compile(
        r"required_delivery_markers = \(\n(?:.*\n)*?\s*\)\n(\s*)missing_delivery_markers"
    )

    def marker_replacement(match: re.Match) -> str:
        gap = match.group(1)
        pad = " " * (len(gap) + 4)
        lines = ["required_delivery_markers = ("]
        lines.extend(f'{pad}"{marker}",' for marker in markers)
        lines.append(f"{gap})")
        lines.append(f"{gap}missing_delivery_markers")
        return "\n".join(lines)

    for path in (code_generation, code_agent):
        text = path.read_text(encoding="utf-8")
        text, count = marker_pattern.subn(marker_replacement, text, count=1)
        if count != 1:
            raise LegacyPatchError(f"delivery-marker tuple not found in {path}")
        path.write_text(text, encoding="utf-8")

    # 2b) Retarget the remaining AST/scorer checks in both validators.
    text = code_generation.read_text(encoding="utf-8")
    sub_start = text.find("            subprocess_runs = [")
    sub_error = text.find(
        "missing subprocess.run(..., check=True) scorer call", sub_start
    )
    if sub_start < 0 or sub_error < 0:
        raise LegacyPatchError("code-generation scorer-call AST block not found")
    sub_end = text.find("                )\n", sub_error)
    if sub_end < 0:
        raise LegacyPatchError("code-generation scorer-call AST block end not found")
    text = text[:sub_start] + text[sub_end + len("                )\n") :]
    replacements = (
        (
            'score_literal = literal_items.get("psydefdetect_score")',
            'metric_literal = literal_items.get("internal_validation_score")',
        ),
        (
            "if isinstance(score_literal, ast.Constant) and score_literal.value is None:",
            "if isinstance(metric_literal, ast.Constant) and metric_literal.value is None:",
        ),
        (
            '"psydefdetect_score has a None/null placeholder"',
            '"internal_validation_score has a None/null placeholder"',
        ),
        (
            '"generated run_psydefdetect_local_score.py shadows the mounted official scorer"',
            '"generated local scorer script is forbidden; the host computes the official score"',
        ),
        (
            '"PsyDefDetect generated code still substitutes or falls back from the mounted "\n'
            '                "official scorer: "',
            '"PsyDefDetect generated code still substitutes or falls back from the host "\n'
            '                "score: "',
        ),
        (
            'required_trace_keys = {\n                "experiments",',
            'required_trace_keys = {\n'
            '                "idea_artifact",\n'
            '                "idea_locked_before_experiments",\n'
            '                "experiments",',
        ),
    )
    for old, new in replacements:
        if text.count(old) != 1:
            raise LegacyPatchError(f"code-generation boundary anchor not unique: {old!r}")
        text = text.replace(old, new, 1)

    # 2c) Old scorer-absence heuristics reject ordinary experiment code
    # ("placeholder" in a comment, a model fallback path). Keep only the
    # sandbox-wide runpy ban; Stage 12 validates the actual numeric metric.
    old_patterns = (
        '        forbidden_delivery_patterns = (\n'
        '            "fallback_summary",\n'
        '            "run_official_or_fallback",\n'
        '            "placeholder",\n'
        '            "runpy",\n'
        '        )'
    )
    new_patterns = (
        '        forbidden_delivery_patterns = (\n'
        '            "runpy",\n'
        '        )'
    )
    if text.count(old_patterns) != 1:
        raise LegacyPatchError("code-generation forbidden-pattern block is not unique")
    text = text.replace(old_patterns, new_patterns, 1)
    if text.count("            none_score_found = False\n") != 1:
        raise LegacyPatchError("code-generation metric placeholder flag is not unique")
    text = text.replace("            none_score_found = False\n", "", 1)
    metric_block = (
        '                metric_literal = literal_items.get("internal_validation_score")\n'
        '                if isinstance(metric_literal, ast.Constant) and metric_literal.value is None:\n'
        '                    none_score_found = True\n'
    )
    if text.count(metric_block) != 1:
        raise LegacyPatchError("code-generation metric placeholder check is not unique")
    text = text.replace(metric_block, "", 1)
    none_block = (
        '            if none_score_found:\n'
        '                delivery_semantic_errors.append(\n'
        '                    "internal_validation_score has a None/null placeholder"\n'
        '                )\n'
    )
    if text.count(none_block) != 1:
        raise LegacyPatchError("code-generation metric placeholder error is not unique")
    text = text.replace(none_block, "", 1)
    code_generation.write_text(text, encoding="utf-8")

    text = code_agent.read_text(encoding="utf-8")
    checked_start = text.find("                checked_runs = [")
    checked_error = text.find(
        '"[main.py] Missing subprocess.run(..., check=True) official scorer call"',
        checked_start,
    )
    checked_end = text.find('official scorer call"\n                    )\n', checked_error)
    if checked_start < 0 or checked_error < 0 or checked_end < 0:
        raise LegacyPatchError("code-agent scorer-call AST block not found")
    text = (
        text[:checked_start]
        + text[checked_end + len('official scorer call"\n                    )\n') :]
    )
    replacements = (
        (
            'f"[{fname}] PsyDefDetect official scorer must run through "\n'
            '                        "subprocess.run(..., check=True); importing runpy in any generated "\n'
            '                        "file is forbidden"',
            'f"[{fname}] runpy is forbidden in PsyDefDetect generated files"',
        ),
        (
            '"PsyDefDetect framework-owned delivery is incomplete in generated code; "\n'
            '                    "the executable program itself must invoke the official scorer and write "\n'
            '                    "all four evaluation-root artifacts. Missing literal markers: "',
            '"PsyDefDetect framework-owned delivery is incomplete in generated code; "\n'
            '                    "the executable program must write predictions.jsonl, "\n'
            '                    "experiment_trace.json, and final_report.md without a local "\n'
            '                    "scorer. Missing literal markers: "',
        ),
        (
            '"generated run_psydefdetect_local_score.py shadows the mounted official scorer"',
            '"generated local scorer script is forbidden; the host computes the official score"',
        ),
        (
            '"[main.py] PsyDefDetect framework-owned delivery must call the mounted official "\n'
            '                    "scorer with complete CLI arguments and use its JSON output without fallback or "\n'
            '                    "a generated scorer substitute. Forbidden patterns: "',
            '"[main.py] PsyDefDetect framework-owned delivery must not fall back to or "\n'
            '                    "substitute host scoring. Forbidden patterns: "',
        ),
        (
            '"[main.py] PsyDefDetect official scorer must run through subprocess.run; "\n'
            '                        "runpy/in-process execution is forbidden"',
            '"[main.py] runpy/in-process execution is forbidden in PsyDefDetect generated code"',
        ),
        (
            '"[main.py] Scorer failure must abort the experiment; placeholder/fallback "\n'
            '                        "score paths are forbidden"',
            '"[main.py] Placeholder/fallback score paths are forbidden; the host computes "\n'
            '                        "the official score"',
        ),
        (
            'score_literal = literal_items.get("psydefdetect_score")',
            'metric_literal = literal_items.get("internal_validation_score")',
        ),
        (
            "if isinstance(score_literal, ast.Constant) and score_literal.value is None:",
            "if isinstance(metric_literal, ast.Constant) and metric_literal.value is None:",
        ),
        (
            '"[main.py] psydefdetect_score may not be assigned a None/null placeholder"',
            '"[main.py] internal_validation_score may not be assigned a None/null placeholder"',
        ),
        (
            'required_trace_keys = {\n                    "experiments",',
            'required_trace_keys = {\n'
            '                    "idea_artifact",\n'
            '                    "idea_locked_before_experiments",\n'
            '                    "experiments",',
        ),
    )
    for old, new in replacements:
        if text.count(old) != 1:
            raise LegacyPatchError(f"code-agent boundary anchor not unique: {old!r}")
        text = text.replace(old, new, 1)

    old_patterns = (
        '            forbidden_delivery_patterns = (\n'
        '                "fallback_summary",\n'
        '                "run_official_or_fallback",\n'
        '            )'
    )
    if text.count(old_patterns) != 1:
        raise LegacyPatchError("code-agent forbidden-pattern block is not unique")
    text = text.replace(old_patterns, "            forbidden_delivery_patterns = ()", 1)
    fallback_check = (
        '                if any(\n'
        '                    "placeholder" in value or "fallback" in value\n'
        '                    for value in string_constants\n'
        '                ):\n'
        '                    critical.append(\n'
        '                        "[main.py] Placeholder/fallback score paths are forbidden; the host computes "\n'
        '                        "the official score"\n'
        '                    )\n'
    )
    if text.count(fallback_check) != 1:
        raise LegacyPatchError("code-agent literal fallback check is not unique")
    text = text.replace(fallback_check, "", 1)
    if text.count("                none_score_literals = []\n") != 1:
        raise LegacyPatchError("code-agent metric placeholder flag is not unique")
    text = text.replace("                none_score_literals = []\n", "", 1)
    metric_block = (
        '                    metric_literal = literal_items.get("internal_validation_score")\n'
        '                    if isinstance(metric_literal, ast.Constant) and metric_literal.value is None:\n'
        '                        none_score_literals.append(dict_node)\n'
    )
    if text.count(metric_block) != 1:
        raise LegacyPatchError("code-agent metric placeholder check is not unique")
    text = text.replace(metric_block, "", 1)
    none_block = (
        '                if none_score_literals:\n'
        '                    critical.append(\n'
        '                        "[main.py] internal_validation_score may not be assigned a None/null placeholder"\n'
        '                    )\n'
    )
    if text.count(none_block) != 1:
        raise LegacyPatchError("code-agent metric placeholder error is not unique")
    text = text.replace(none_block, "", 1)
    code_agent.write_text(text, encoding="utf-8")

    # 3) Replace the runtime score validator with host ownership checks.
    text = execution.read_text(encoding="utf-8")
    score_start = text.find("score_payload: dict[str, Any] | None = None")
    trace_start = text.find("trace_payload: dict", score_start)
    if score_start < 0 or trace_start < 0:
        raise LegacyPatchError("runtime score validator block not found")
    host_check = (
        'if (workspace_root / "score.json").exists():\n'
        '            handoff_errors.append(\n'
        '                "root score.json is host-owned and must not be written by the framework"\n'
        '            )\n\n        '
    )
    text = text[:score_start] + host_check + text[trace_start:]

    metric_start = text.find('metric_value = item.get("psydefdetect_score")')
    selected_start = text.find("if isinstance(score_value, (int, float))", metric_start)
    if metric_start < 0 or selected_start < 0:
        raise LegacyPatchError("runtime per-experiment score block not found")
    new_metric = (
        'metric_value = item.get("internal_validation_score")\n'
        '                    if not isinstance(metric_value, (int, float)) or isinstance(metric_value, bool):\n'
        '                        handoff_errors.append(\n'
        '                            f"experiment {item.get(\'experiment_id\')!r} lacks numeric internal_validation_score"\n'
        '                        )\n                '
    )
    text = text[:metric_start] + new_metric + text[selected_start:]
    while True:
        selected_start = text.find("if isinstance(score_value, (int, float))", metric_start)
        if selected_start < 0:
            break
        selected_end = text.find(
            '(stage_dir / "psydefdetect_handoff_validation.json")', selected_start
        )
        if selected_end < 0:
            raise LegacyPatchError("runtime selected-score block end not found")
        text = text[:selected_start] + text[selected_end:]
    if "score_value" in text:
        raise LegacyPatchError("runtime score_value reference remains after host-scoring rewrite")
    old_values = (
        'required_values = {\n'
        '                "framework_native_execution": True,'
    )
    new_values = (
        'required_values = {\n'
        '                "idea_artifact": "research_idea.json",\n'
        '                "idea_locked_before_experiments": True,\n'
        '                "framework_native_execution": True,'
    )
    if text.count(old_values) != 1:
        raise LegacyPatchError("runtime required-values block is not unique")
    text = text.replace(old_values, new_values, 1)
    execution.write_text(text, encoding="utf-8")