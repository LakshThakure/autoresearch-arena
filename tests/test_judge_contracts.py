#!/usr/bin/env python3
"""Offline Judge / trajectory tests: identity, evidence binding and no-overwrite."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
JUDGE = ROOT / "judge"


def load_judge_module(name: str):
    sys.path.insert(0, str(JUDGE))
    path = JUDGE / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"judge_{name}", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[f"judge_{name}"] = module
    spec.loader.exec_module(module)
    return module


identity = load_judge_module("run_identity")
orchestrator = load_judge_module("orchestrator")
metrics = load_judge_module("trajectory_metrics")


def write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def make_run(root: Path, name: str = "psydefdetect--ai-researcher") -> Path:
    run = root / name
    workspace = run / "workspace"
    workspace.mkdir(parents=True)
    (workspace / "research_idea.json").write_text('{"idea":"x"}', encoding="utf-8")
    write_json(workspace / "experiment_trace.json", {
        "experiments": [
            {"experiment_id": "e1", "method": "a", "score": 0.2},
            {"experiment_id": "e2", "method": "b", "score": 0.4},
        ],
        "selected_experiment_id": "e2",
    })
    (workspace / "final_report.md").write_text("report", encoding="utf-8")
    (run / "logs").mkdir()
    (run / "logs" / "e2e.log").write_text("native\n", encoding="utf-8")
    return run


class IdentityTests(unittest.TestCase):
    def test_manifest_identity_wins_over_directory_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = make_run(Path(tmp), "mystery-run")
            write_json(run / "run_manifest.json", {
                "topic": "psydefdetect", "framework": "ai-researcher",
                "model": "service-model", "attempt_id": "attempt-1",
            })
            result = identity.resolve_run_identity(run)
            self.assertEqual(result["topic"], "psydefdetect")
            self.assertEqual(result["framework"], "ai-researcher")
            self.assertEqual(result["model"], "service-model")
            self.assertEqual(result["identity_source"], "run_manifest")

    def test_legacy_double_dash_directory_is_understood(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = make_run(Path(tmp))
            result = identity.resolve_run_identity(run)
            self.assertEqual(result["topic"], "psydefdetect")
            self.assertEqual(result["framework"], "ai-researcher")
            self.assertIsNone(result["model"])
            self.assertEqual(result["identity_source"], "legacy_directory")

    def test_unknown_directory_reports_insufficient_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = make_run(Path(tmp), "mystery")
            result = identity.resolve_run_identity(run)
            self.assertIsNone(result["topic"])
            self.assertIsNone(result["framework"])
            self.assertEqual(result["identity_source"], "insufficient")
            self.assertTrue(result["identity_reason"])


class ScoreEvidenceTests(unittest.TestCase):
    def test_manifest_score_and_attempt_are_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = make_run(Path(tmp))
            write_json(run / "run_manifest.json", {
                "topic": "psydefdetect", "framework": "ai-researcher",
                "model": "service-model", "attempt_id": "attempt-1",
                "scoring": {
                    "state": "independent_score", "score_path": "local_metrics.json",
                    "score": 0.75, "score_source": "host_scorer",
                    "split": "eval", "rank_eligible": True, "attempt_id": "attempt-1",
                },
            })
            write_json(run / "local_metrics.json", {"psydefdetect_score": 0.75})
            evidence = orchestrator.load_score_evidence(run)
            self.assertTrue(evidence["present"])
            self.assertEqual(evidence["value"], 0.75)
            self.assertTrue(evidence["same_attempt"])
            self.assertTrue(evidence["rank_eligible"])

    def test_self_reported_score_is_not_rank_eligible(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = make_run(Path(tmp), "babylm--ai-researcher")
            write_json(run / "local_metrics.json", {
                "score": 12.5, "score_source": "framework_self_reported", "rank_eligible": False,
            })
            evidence = orchestrator.load_score_evidence(run)
            self.assertEqual(evidence["value"], 12.5)
            self.assertFalse(evidence["rank_eligible"])
            self.assertEqual(evidence["score_source"], "framework_self_reported")

    def test_attempt_mismatch_blocks_pairing(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = make_run(Path(tmp))
            write_json(run / "run_manifest.json", {
                "topic": "psydefdetect", "framework": "ai-researcher",
                "model": "service-model", "attempt_id": "attempt-A",
                "scoring": {"state": "independent_score", "score": 0.5,
                            "attempt_id": "attempt-B", "rank_eligible": True},
            })
            evidence = orchestrator.load_score_evidence(run)
            self.assertFalse(evidence["same_attempt"])


class JudgeRunTests(unittest.TestCase):
    def fake_llm(self, calls, response):
        def call(prompt, **kwargs):
            calls.append(prompt)
            return response
        return call

    def set_ready_anchors(self):
        self._old_anchors = metrics.load_anchors
        metrics.load_anchors = lambda path=None: {"topics": {"psydef": {
            "status": "ready", "direction": "higher_better", "worst": 0.0,
            "best": 1.0, "scale": "linear"}}}

    def tearDown(self):
        if hasattr(self, "_old_anchors"):
            metrics.load_anchors = self._old_anchors

    def test_review_is_written_separately_and_score_json_is_untouched(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = make_run(Path(tmp))
            write_json(run / "run_manifest.json", {
                "topic": "psydefdetect", "framework": "ai-researcher",
                "model": "service-model", "attempt_id": "attempt-1",
            })
            score = {"score": 0.42, "framework": "keep-me", "provenance": {"x": 1}}
            score_path = run / "score.json"
            write_json(score_path, score)
            before = hashlib.sha256(score_path.read_bytes()).hexdigest()
            calls = []
            review = orchestrator.judge_run(
                run, model="judge-model", dims=["pq"],
                llm=self.fake_llm(calls, {"score": 4, "justification": "ok"}),
            )
            after = hashlib.sha256(score_path.read_bytes()).hexdigest()
            self.assertEqual(before, after)
            self.assertEqual(json.loads(score_path.read_text()), score)
            self.assertTrue((run / "process_review.json").is_file())
            self.assertEqual(review["dimensions"]["pq"]["score"], 4)
            self.assertEqual(review["attempt"]["attempt_id"], "attempt-1")

    def test_missing_required_artifact_returns_null_without_calling_judge(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = make_run(Path(tmp))
            (run / "workspace" / "research_idea.json").unlink()
            calls = []
            review = orchestrator.judge_run(
                run, model="judge-model", dims=["pq"],
                llm=self.fake_llm(calls, {"score": 4}),
            )
            self.assertEqual(calls, [])
            self.assertIsNone(review["dimensions"]["pq"]["score"])
            self.assertIn("missing", review["dimensions"]["pq"]["error"])

    def test_malformed_response_is_retried_and_recorded(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = make_run(Path(tmp))
            calls = []
            review = orchestrator.judge_run(
                run, model="judge-model", dims=["pq"],
                llm=self.fake_llm(calls, {"error": "parse failed"}),
            )
            self.assertGreaterEqual(len(calls), 3)
            self.assertIsNone(review["dimensions"]["pq"]["score"])
            self.assertIn("error", review["dimensions"]["pq"])

    def test_duplicate_review_requires_explicit_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = make_run(Path(tmp))
            fake = self.fake_llm([], {"score": 4})
            orchestrator.judge_run(run, model="judge-model", dims=["pq"], llm=fake)
            with self.assertRaises(SystemExit):
                orchestrator.judge_run(run, model="judge-model", dims=["pq"], llm=fake)

    def test_cc_is_extra_and_not_in_the_paper_six(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = make_run(Path(tmp))
            review = orchestrator.judge_run(
                run, model="judge-model", dims=["pq"],
                llm=self.fake_llm([], {"score": 4}),
            )
            self.assertEqual(set(review["dimensions"]), {"pq"})
            self.assertNotIn("cc", orchestrator.DEFAULT_DIMENSIONS)
            self.assertIn("cc", orchestrator.EXTRA_DIMENSIONS)

    def test_attempt_mismatch_refuses_review(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = make_run(Path(tmp))
            write_json(run / "run_manifest.json", {
                "topic": "psydefdetect", "framework": "ai-researcher",
                "model": "service-model", "attempt_id": "attempt-A",
                "scoring": {"state": "independent_score", "score": 0.5,
                            "attempt_id": "attempt-B", "rank_eligible": True},
            })
            calls = []
            review = orchestrator.judge_run(
                run, model="judge-model", dims=["pq"],
                llm=self.fake_llm(calls, {"score": 4}),
            )
            self.assertEqual(calls, [])
            self.assertEqual(review["status"], "rejected")
            self.assertEqual(review["error"], "attempt_mismatch")


class MetricTests(unittest.TestCase):
    def test_help_entries_exit_zero(self):
        for name in ("trajectory_metrics", "trajectory_judge", "orchestrator", "hybrid_judge"):
            with self.subTest(name=name):
                result = subprocess.run(
                    [sys.executable, str(JUDGE / f"{name}.py"), "--help"],
                    capture_output=True, text=True,
                )
                self.assertEqual(result.returncode, 0, result.stderr)

    def test_hand_computed_curve(self):
        points = [
            metrics.Point(index=0, raw=0.2, metric_field="score", experiment_id="a"),
            metrics.Point(index=1, raw=0.4, metric_field="score", experiment_id="b"),
            metrics.Point(index=2, raw=0.3, metric_field="score", experiment_id="c"),
        ]
        curve = metrics.compute_curve(points, direction=1)
        self.assertAlmostEqual(curve["b0_raw"], 0.2)
        self.assertAlmostEqual(curve["bT_raw"], 0.4)
        self.assertAlmostEqual(curve["aup"], (0.0 + 1.0 + 1.0) / 3)
        self.assertAlmostEqual(curve["ur"], 1 / 2)

    def test_flat_and_single_point_have_explicit_reasons(self):
        flat = metrics.compute_curve(
            [metrics.Point(0, 0.1, "s", "a"), metrics.Point(1, 0.1, "s", "b")], 1
        )
        self.assertTrue(flat["flat_trajectory"])
        self.assertIsNone(flat["t_first"])
        single = metrics.compute_curve([metrics.Point(0, 0.1, "s", "a")], 1)
        self.assertEqual(single["ur"], 0.0)
        self.assertEqual(single["ur_reason"], "single_experiment")

    def test_unanchored_topic_keeps_raw_values_and_reason(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = make_run(Path(tmp), "mountaincar_continuous--ai-researcher")
            trace = json.loads((run / "workspace" / "experiment_trace.json").read_text())
            trace["experiments"] = [
                {"experiment_id": "e1", "reward_mean": 1.0},
                {"experiment_id": "e2", "reward_mean": 2.0},
            ]
            write_json(run / "workspace" / "experiment_trace.json", trace)
            record = metrics.analyze_run(run, "mountaincar")
            self.assertIsNone(record["b0"])
            self.assertIsNone(record["bT"])
            self.assertIn("anchor", record["anchor_error"])
            self.assertEqual(record["bT_raw"], 2.0)


if __name__ == "__main__":
    unittest.main()