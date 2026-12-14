#!/usr/bin/env python3
"""Tests for the host-scoring rewrite of the ported AutoResearchClaw patch."""
from __future__ import annotations

import py_compile
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "adapters" / "autoresearchclaw"))
import autoresearchclaw_legacy as legacy  # noqa: E402


CODE_GENERATION = '''import ast


def validate(config, stage_dir, files):
    found_forbidden_delivery = []
    if "psydefdetect" in config.research.topic.lower():
        pkg_hint = (
            "\\nPSYDEFDETECT PACKAGE CONTRACT: old local-scorer instructions\\n"
        )

    # --- Compute budget hint ---
    combined_code = "\\n".join(files.values())
    required_delivery_markers = (
        "/workspace/predictions.jsonl",
        "/workspace/score.json",
        "psydefdetect_score",
    )
    missing_delivery_markers = [
        marker for marker in required_delivery_markers if marker not in combined_code
    ]
    if "run_psydefdetect_local_score.py" in files:
        found_forbidden_delivery.append(
            "generated run_psydefdetect_local_score.py shadows the mounted official scorer"
        )
    if True:
        if found_forbidden_delivery:
            message = (
                "PsyDefDetect generated code still substitutes or falls back from the mounted "
                "official scorer: " + ", ".join(found_forbidden_delivery)
            )
    if True:
        forbidden_delivery_patterns = (
            "fallback_summary",
            "run_official_or_fallback",
            "placeholder",
            "runpy",
        )
    main_code = files.get("main.py", "")
    try:
        main_tree = ast.parse(main_code)
    except SyntaxError:
        main_tree = None
    if main_tree is not None:
        if True:
            subprocess_runs = [
                node for node in ast.walk(main_tree)
                if isinstance(node, ast.Call)
            ]
            checked_runs = [
                call for call in subprocess_runs
                if any(keyword.arg == "check" for keyword in call.keywords)
            ]
            if not checked_runs:
                found_forbidden_delivery.append(
                    "missing subprocess.run(..., check=True) scorer call"
                )
            required_trace_keys = {
                "experiments",
                "selected_experiment_id",
            }
            none_score_found = False
            for dict_node in ast.walk(main_tree):
                literal_items = {}
                score_literal = literal_items.get("psydefdetect_score")
                if isinstance(score_literal, ast.Constant) and score_literal.value is None:
                    none_score_found = True
            if none_score_found:
                delivery_semantic_errors.append(
                    "psydefdetect_score has a None/null placeholder"
                )
    return found_forbidden_delivery
'''


CODE_AGENT = '''def validate(files, fname):
    critical = []
    combined_code = "\\n".join(files.values())
    required_delivery_markers = (
        "/workspace/predictions.jsonl",
        "psydefdetect_score",
    )
    missing_delivery_markers = [
        marker for marker in required_delivery_markers if marker not in combined_code
    ]
    if True:
        if True:
            forbidden_delivery_patterns = (
                "fallback_summary",
                "run_official_or_fallback",
            )
    if True:
        if True:
            if True:
                if True:
                    critical.append(
                        f"[{fname}] PsyDefDetect official scorer must run through "
                        "subprocess.run(..., check=True); importing runpy in any generated "
                        "file is forbidden"
                    )
    if True:
        if True:
            if True:
                critical.append(
                    "PsyDefDetect framework-owned delivery is incomplete in generated code; "
                    "the executable program itself must invoke the official scorer and write "
                    "all four evaluation-root artifacts. Missing literal markers: "
                    + ", ".join(files)
                )
    found_forbidden_delivery = []
    if "run_psydefdetect_local_score.py" in files:
        found_forbidden_delivery.append(
            "generated run_psydefdetect_local_score.py shadows the mounted official scorer"
        )
    if found_forbidden_delivery:
        if True:
            if True:
                critical.append(
                    "[main.py] PsyDefDetect framework-owned delivery must call the mounted official "
                    "scorer with complete CLI arguments and use its JSON output without fallback or "
                    "a generated scorer substitute. Forbidden patterns: "
                    + ", ".join(found_forbidden_delivery)
                )
    if True:
        if True:
            if True:
                if True:
                    critical.append(
                        "[main.py] PsyDefDetect official scorer must run through subprocess.run; "
                        "runpy/in-process execution is forbidden"
                    )
                if any(
                    "placeholder" in value or "fallback" in value
                    for value in string_constants
                ):
                    critical.append(
                        "[main.py] Scorer failure must abort the experiment; placeholder/fallback "
                        "score paths are forbidden"
                    )
                subprocess_runs = []
                checked_runs = [
                    call for call in subprocess_runs
                    if any(keyword.arg == "check" for keyword in call.keywords)
                ]
                if not checked_runs:
                    critical.append(
                        "[main.py] Missing subprocess.run(..., check=True) official scorer call"
                    )
                required_trace_keys = {
                    "experiments",
                }
                none_score_literals = []
                if True:
                    literal_items = {}
                    score_literal = literal_items.get("psydefdetect_score")
                    if isinstance(score_literal, ast.Constant) and score_literal.value is None:
                        none_score_literals.append(dict_node)
                if none_score_literals:
                    critical.append(
                        "[main.py] psydefdetect_score may not be assigned a None/null placeholder"
                    )
    return critical
'''


EXECUTION = '''from typing import Any


def validate(topic, workspace_root, stage_dir, experiments):
    if "psydefdetect" in topic:
        handoff_errors = []
        score_payload: dict[str, Any] | None = None
        old_checks = _old_local_scorer_checks()
        trace_payload: dict[str, Any] | None = None
        experiments = trace_payload.get("experiments")
        if True:
            required_values = {
                "framework_native_execution": True,
            }
        if not isinstance(experiments, list):
            handoff_errors.append("experiments missing")
        else:
            if True:
                for item in experiments:
                    metric_value = item.get("psydefdetect_score")
                    if not isinstance(metric_value, (int, float)):
                        handoff_errors.append("metric missing")
                if isinstance(score_value, (int, float)):
                    handoff_errors.append("selected score missing")
                (stage_dir / "psydefdetect_handoff_validation.json").write_text("{}")
        return handoff_errors


def _old_local_scorer_checks():
    return None
'''


class HostScoringBoundaryTests(unittest.TestCase):
    def _prepare(self, root: Path) -> None:
        stage_impls = root / "researchclaw" / "pipeline" / "stage_impls"
        stage_impls.mkdir(parents=True)
        (stage_impls / "_code_generation.py").write_text(CODE_GENERATION, encoding="utf-8")
        (root / "researchclaw" / "pipeline" / "code_agent.py").write_text(
            CODE_AGENT, encoding="utf-8"
        )
        (stage_impls / "_execution.py").write_text(EXECUTION, encoding="utf-8")

    def test_rewrite_moves_validation_to_train_internal_metrics(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._prepare(root)
            legacy.apply_host_scoring_boundary(root)

            stage_impls = root / "researchclaw" / "pipeline" / "stage_impls"
            code_generation = (stage_impls / "_code_generation.py").read_text(encoding="utf-8")
            code_agent = (root / "researchclaw" / "pipeline" / "code_agent.py").read_text(
                encoding="utf-8"
            )
            execution = (stage_impls / "_execution.py").read_text(encoding="utf-8")

            self.assertIn("internal_validation_score", code_generation)
            self.assertIn("internal_validation_score", code_agent)
            self.assertIn("internal_validation_score", execution)
            for text in (code_generation, code_agent, execution):
                self.assertNotIn("psydefdetect_score", text)
                self.assertNotIn("score_value", text)
            self.assertNotIn("PSYDEFDETECT PACKAGE CONTRACT: old", code_generation)
            self.assertIn("evaluation rows do not", code_generation)
            self.assertIn("root score.json is host-owned", execution)
            self.assertNotIn("old_checks = _old_local_scorer_checks()", execution)
            self.assertNotIn("subprocess.run(..., check=True)", code_generation)
            self.assertNotIn("subprocess.run(..., check=True)", code_agent)
            for path in (
                stage_impls / "_code_generation.py",
                root / "researchclaw" / "pipeline" / "code_agent.py",
                stage_impls / "_execution.py",
            ):
                py_compile.compile(str(path), doraise=True)

    def test_missing_anchor_fails_loudly(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._prepare(root)
            path = root / "researchclaw" / "pipeline" / "stage_impls" / "_code_generation.py"
            path.write_text("def untouched():\n    return None\n", encoding="utf-8")
            with self.assertRaises(legacy.LegacyPatchError):
                legacy.apply_host_scoring_boundary(root)


if __name__ == "__main__":
    unittest.main()