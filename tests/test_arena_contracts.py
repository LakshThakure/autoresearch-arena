#!/usr/bin/env python3
"""Runner contract tests: attempt records, artifact selection and status split."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import arena  # noqa: E402
import run_record  # noqa: E402

PROVIDER = {
    "OPENAI_BASE_URL": "https://example.test/v1",
    "OPENAI_API_KEY": "test-key-not-secret",
    "OPENAI_MODEL": "test-model",
}


def write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def common_workspace(workspace: Path, model: str = "test-model") -> None:
    workspace.mkdir(parents=True, exist_ok=True)
    (workspace / "research_idea.json").write_text('{"idea":"x"}', encoding="utf-8")
    (workspace / "final_report.md").write_text("report", encoding="utf-8")
    write_json(workspace / "experiment_trace.json", {
        "framework_native_execution": True,
        "consumed_topic_input": True,
        "workspace_trace_root": str(workspace),
        "experiments": [
            {"experiment_id": "e1", "method": "a"},
            {"experiment_id": "e2", "method": "b"},
        ],
        "selected_experiment_id": "e2",
        "prediction_artifact": "predictions.jsonl",
        "framework_internal_model": model,
        "framework_internal_api_base_url": PROVIDER["OPENAI_BASE_URL"],
    })


class RunRecordTests(unittest.TestCase):
    def test_condition_id_is_stable_and_attempt_id_is_independent(self):
        first = run_record.condition_id("psydefdetect", "ai-researcher", "Test-Model")
        second = run_record.condition_id("psydefdetect", "ai-researcher", "Test-Model")
        self.assertEqual(first, second)
        one = run_record.new_attempt_id()
        two = run_record.new_attempt_id()
        self.assertNotEqual(one, two)
        self.assertNotIn("Test-Model", first)

    def test_manifest_hashes_artifacts_and_never_contains_keys(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp)
            workspace = run / "workspace"
            common_workspace(workspace)
            (workspace / "predictions.jsonl").write_text('{"id":"x","predicted_label":1}\n', encoding="utf-8")
            manifest = run_record.build_run_manifest(
                run, topic="psydefdetect", framework="ai-researcher",
                model=PROVIDER["OPENAI_MODEL"], provider=PROVIDER,
                attempt_id="attempt-1", condition_id="cond-1",
            )
            serialized = json.dumps(manifest)
            self.assertNotIn(PROVIDER["OPENAI_API_KEY"], serialized)
            self.assertNotIn(PROVIDER["OPENAI_BASE_URL"], serialized)
            key = "workspace/predictions.jsonl"
            self.assertEqual(
                manifest["artifacts"][key]["sha256"],
                hashlib.sha256((run / key).read_bytes()).hexdigest(),
            )
            self.assertEqual(manifest["attempt_id"], "attempt-1")
            self.assertEqual(manifest["topic"], "psydefdetect")

    def test_unreadable_artifact_is_recorded_not_fatal(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp)
            workspace = run / "workspace"
            workspace.mkdir()
            (workspace / "goal.md").write_text("goal", encoding="utf-8")
            checkpoint = workspace / "checkpoint.json"
            checkpoint.write_text("{}", encoding="utf-8")
            os.chmod(checkpoint, 0)
            try:
                rows = run_record.artifact_hashes(run)
            finally:
                os.chmod(checkpoint, 0o600)

            self.assertTrue(rows["workspace/goal.md"]["readable"])
            self.assertEqual(len(rows["workspace/goal.md"]["sha256"]), 64)
            row = rows["workspace/checkpoint.json"]
            self.assertFalse(row["readable"])
            self.assertIsNone(row["sha256"])
            self.assertEqual(row["size"], 2)
            self.assertEqual(row["reason"], "permission_denied")
            json.dumps(rows)

    def test_manifest_update_survives_unreadable_container_artifact(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp)
            workspace = run / "workspace"
            common_workspace(workspace)
            (workspace / "predictions.jsonl").write_text(
                '{"id":"x","predicted_label":1}\n', encoding="utf-8"
            )
            manifest = run_record.build_run_manifest(
                run, topic="psydefdetect", framework="ai-researcher",
                model=PROVIDER["OPENAI_MODEL"], provider=PROVIDER,
                attempt_id="attempt-1", condition_id="cond-1",
            )
            checkpoint = workspace / "checkpoint.json"
            checkpoint.write_text("{}", encoding="utf-8")
            os.chmod(checkpoint, 0)
            try:
                updated = run_record.update_manifest(
                    run, execution={"state": "completed", "reason": None}
                )
            finally:
                os.chmod(checkpoint, 0o600)

            self.assertEqual(updated["execution"]["state"], "completed")
            self.assertFalse(
                updated["artifacts"]["workspace/checkpoint.json"]["readable"]
            )
            self.assertEqual(
                updated["artifacts"]["workspace/predictions.jsonl"]["sha256"],
                hashlib.sha256(
                    (run / "workspace/predictions.jsonl").read_bytes()
                ).hexdigest(),
            )
            self.assertEqual(manifest["attempt_id"], "attempt-1")


class ArtifactSelectionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.workspace = Path(self.tmp.name) / "workspace"
        common_workspace(self.workspace)

    def tearDown(self):
        self.tmp.cleanup()

    def test_jsonl_selection(self):
        (self.workspace / "predictions.jsonl").write_text("{}\n", encoding="utf-8")
        trace = arena.require_artifacts(arena.TOPICS["psydefdetect"], self.workspace)
        self.assertEqual(arena.select_prediction_artifact(arena.TOPICS["psydefdetect"], self.workspace), "predictions.jsonl")
        self.assertEqual(trace["selected_experiment_id"], "e2")

    def test_csv_selection(self):
        trace_path = self.workspace / "experiment_trace.json"
        trace = json.loads(trace_path.read_text())
        trace["prediction_artifact"] = "submission.csv"
        write_json(trace_path, trace)
        (self.workspace / "submission.csv").write_text("id,predicted_label\nx,1\n", encoding="utf-8")
        self.assertEqual(arena.select_prediction_artifact(arena.TOPICS["psydefdetect"], self.workspace), "submission.csv")

    def test_two_prediction_files_are_ambiguous(self):
        (self.workspace / "predictions.jsonl").write_text("{}\n", encoding="utf-8")
        (self.workspace / "submission.csv").write_text("id,predicted_label\n", encoding="utf-8")
        with self.assertRaisesRegex(arena.ArenaError, "ambiguous"):
            arena.require_artifacts(arena.TOPICS["psydefdetect"], self.workspace)

    def test_no_prediction_file_fails(self):
        with self.assertRaisesRegex(arena.ArenaError, "missing"):
            arena.require_artifacts(arena.TOPICS["psydefdetect"], self.workspace)

    def test_selected_experiment_must_exist(self):
        trace_path = self.workspace / "experiment_trace.json"
        trace = json.loads(trace_path.read_text())
        trace["selected_experiment_id"] = "nope"
        write_json(trace_path, trace)
        (self.workspace / "predictions.jsonl").write_text("{}\n", encoding="utf-8")
        with self.assertRaisesRegex(arena.ArenaError, "selected_experiment_id"):
            arena.require_artifacts(arena.TOPICS["psydefdetect"], self.workspace)

    def test_prediction_artifact_must_match_selected_file(self):
        trace_path = self.workspace / "experiment_trace.json"
        trace = json.loads(trace_path.read_text())
        trace["prediction_artifact"] = "submission.csv"
        write_json(trace_path, trace)
        (self.workspace / "predictions.jsonl").write_text("{}\n", encoding="utf-8")
        with self.assertRaisesRegex(arena.ArenaError, "prediction_artifact"):
            arena.require_artifacts(arena.TOPICS["psydefdetect"], self.workspace)


class RunPairTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.batch = self.root / "batch"
        self.batch.mkdir()
        self.dataset = self.root / "data" / "psydefdetect"
        self.dataset.mkdir(parents=True)
        (self.dataset / "PsyDefConv.json").write_text("[]", encoding="utf-8")
        self.visible = self.root / "visible"
        self.visible.mkdir()
        self.adapter = {
            "id": "ai-researcher",
            "upstream_commit": "a" * 40,
            "directory": ROOT / "adapters" / "ai-researcher",
        }
        self.route = {
            "command": ["python", "run.py"],
            "native_marker": "NATIVE",
            "image": "example/framework:test",
            "status": "experimental",
        }
        self.topic = arena.TOPICS["psydefdetect"]

    def tearDown(self):
        self.tmp.cleanup()

    def run_pair(self, *, csv=False, both=False, trace_model="test-model",
                 selected="e2", score_state="independent_score"):
        def fake_launch(command, name, topic, run, provider, timeout):
            workspace = run / "workspace"
            common_workspace(workspace, trace_model)
            trace_path = workspace / "experiment_trace.json"
            trace = json.loads(trace_path.read_text())
            trace["selected_experiment_id"] = selected
            trace["prediction_artifact"] = "submission.csv" if csv else "predictions.jsonl"
            write_json(trace_path, trace)
            if csv or both:
                (workspace / "submission.csv").write_text("id,predicted_label\nx,1\n", encoding="utf-8")
            if not csv or both:
                (workspace / "predictions.jsonl").write_text("{}\n", encoding="utf-8")
            return "NATIVE\n"

        def fake_score(topic, workspace, dataset, run, prediction=None):
            write_json(run / "local_metrics.json", {"score": 0.5, "score_source": "test"})
            return {
                "state": score_state,
                "path": "local_metrics.json",
                "score": 0.5,
                "score_source": "test",
                "split": "eval",
                "rank_eligible": score_state == "independent_score",
                "prediction_path": prediction,
                "reason": None,
            }

        with patch.object(arena, "preflight", return_value={"status": "ready", "reasons": []}), \
             patch.object(arena, "prepare_dataset", return_value=self.dataset), \
             patch.object(arena, "project_visible_dataset", return_value=self.visible), \
             patch.object(arena, "prepare_image", return_value="example/framework:test"), \
             patch.object(arena, "launch", side_effect=fake_launch), \
             patch.object(arena, "score_local", side_effect=fake_score), \
             patch.object(arena, "run_process_review", return_value={"state": "not_requested"}):
            return arena.run_pair(
                self.topic, self.adapter, self.route, self.batch,
                (self.root / "data", self.root / "cache", 60), PROVIDER,
            )

    def test_jsonl_run_records_manifest_and_success(self):
        outcome = self.run_pair()
        self.assertEqual(outcome["status"], "completed", outcome)
        manifest = json.loads((Path(outcome["directory"]) / "run_manifest.json").read_text())
        self.assertEqual(manifest["execution"]["state"], "completed")
        self.assertEqual(manifest["scoring"]["state"], "independent_score")
        self.assertTrue(manifest["scoring"]["rank_eligible"])
        self.assertEqual(manifest["attempt_id"], outcome["attempt_id"])
        self.assertEqual(manifest["model"], "test-model")
        self.assertNotIn(PROVIDER["OPENAI_API_KEY"], json.dumps(manifest))
        self.assertEqual(len(manifest["scoring"]["sha256"]), 64)

    def test_csv_run_succeeds(self):
        outcome = self.run_pair(csv=True)
        self.assertEqual(outcome["status"], "completed", outcome)
        self.assertEqual(outcome["prediction_artifact"], "submission.csv")

    def test_ambiguous_files_fail_without_scoring(self):
        outcome = self.run_pair(both=True)
        self.assertEqual(outcome["status"], "failed", outcome)
        self.assertIn("ambiguous", outcome["reason"])
        self.assertFalse(outcome["scored"])

    def test_wrong_model_fails(self):
        outcome = self.run_pair(trace_model="other-model")
        self.assertEqual(outcome["status"], "failed")
        self.assertIn("model", outcome["reason"])

    def test_wrong_selected_experiment_fails(self):
        outcome = self.run_pair(selected="missing")
        self.assertEqual(outcome["status"], "failed")
        self.assertIn("selected_experiment_id", outcome["reason"])

    def test_scoring_failure_keeps_execution_completed(self):
        outcome = self.run_pair(score_state="score_failed")
        self.assertEqual(outcome["status"], "score_failed", outcome)
        manifest = json.loads((Path(outcome["directory"]) / "run_manifest.json").read_text())
        self.assertEqual(manifest["execution"]["state"], "completed")
        self.assertEqual(manifest["scoring"]["state"], "score_failed")
        self.assertTrue((Path(outcome["directory"]) / "workspace" / "predictions.jsonl").is_file())

    def test_score_missing_is_not_a_completed_success(self):
        outcome = self.run_pair(score_state="not_run")
        self.assertEqual(outcome["status"], "score_missing", outcome)
        self.assertFalse(outcome["scored"])

    def test_batch_path_with_spaces_runs(self):
        self.batch = self.root / "batch with spaces"
        self.batch.mkdir()
        outcome = self.run_pair()
        self.assertEqual(outcome["status"], "completed", outcome)

    def test_attempt_and_condition_ids_can_be_supplied_by_matrix(self):
        with patch.dict(arena.os.environ, {
            "ARENA_ATTEMPT_ID": "matrix-attempt",
            "ARENA_CONDITION_ID": "matrix-condition",
        }):
            outcome = self.run_pair()
        manifest = json.loads((Path(outcome["directory"]) / "run_manifest.json").read_text())
        self.assertEqual(manifest["attempt_id"], "matrix-attempt")
        self.assertEqual(manifest["condition_id"], "matrix-condition")
        self.assertEqual(outcome["attempt_id"], "matrix-attempt")
        self.assertEqual(outcome["condition_id"], "matrix-condition")


class ScoreLocalCommandTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.workspace = self.root / "workspace"
        self.workspace.mkdir()
        self.dataset = self.root / "dataset"
        self.dataset.mkdir()
        self.run = self.root / "run"
        self.run.mkdir()
        self.commands = []

    def tearDown(self):
        self.tmp.cleanup()

    def fake_check(self, command, label, **kwargs):
        self.commands.append(command)
        for flag in ("--output-score", "--output-metrics"):
            if flag in command:
                output = Path(command[command.index(flag) + 1])
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_text('{"score": 0.5, "psydefdetect_score": 0.5, '
                                  '"main_score": 0.5}', encoding="utf-8")

    def test_psydef_uses_the_selected_csv_or_jsonl(self):
        (self.workspace / "submission.csv").write_text("id,predicted_label\n", encoding="utf-8")
        with patch.object(arena, "check_call", side_effect=self.fake_check):
            state = arena.score_local(
                arena.TOPICS["psydefdetect"], self.workspace, self.dataset, self.run,
                prediction="submission.csv",
            )
        self.assertIn("submission.csv", " ".join(self.commands[0]))
        self.assertEqual(state["state"], "independent_score")

    def test_arc_official_scoring_reads_the_scoring_partition(self):
        (self.workspace / "estimator.py").write_text("", encoding="utf-8")
        (self.workspace / "submission.json").write_text("{}", encoding="utf-8")
        (self.dataset / "scoring").mkdir()
        write_json(self.dataset / "scoring" / "metadata.json", {"split": "scoring"})
        with patch.object(arena, "check_call", side_effect=self.fake_check):
            arena.score_local(arena.TOPICS["arc_wbe_2026"], self.workspace, self.dataset, self.run)
        command = " ".join(self.commands[0])
        self.assertIn(str(self.dataset / "scoring"), command)
        self.assertNotIn("visible-validation", command)

    def test_tdc_host_score_uses_private_labels(self):
        (self.workspace / "predictions.csv").write_text("sample_id,endpoint,probability\n", encoding="utf-8")
        (self.dataset / "public").mkdir()
        (self.dataset / "private").mkdir()
        (self.dataset / "private" / "test_labels.csv").write_text("sample_id,endpoint,label\n", encoding="utf-8")
        with patch.object(arena, "check_call", side_effect=self.fake_check):
            state = arena.score_local(
                arena.TOPICS["tdc_admet_tox"], self.workspace, self.dataset, self.run
            )
        command = " ".join(self.commands[0])
        self.assertIn("run_tdc_admet_tox_host_score.py", command)
        self.assertIn(str(self.dataset / "private" / "test_labels.csv"), command)
        self.assertEqual(state["state"], "independent_score")
        self.assertTrue((self.workspace / "score.json").is_file())

    def test_tdc_without_predictions_is_not_a_formal_score(self):
        with patch.object(arena, "check_call", side_effect=self.fake_check):
            state = arena.score_local(
                arena.TOPICS["tdc_admet_tox"], self.workspace, self.dataset, self.run
            )
        self.assertEqual(state["state"], "not_run")
        self.assertFalse(state["rank_eligible"])


if __name__ == "__main__":
    unittest.main()