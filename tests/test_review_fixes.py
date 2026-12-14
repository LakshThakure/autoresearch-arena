#!/usr/bin/env python3
"""Regression tests for the independent review's Critical/Important findings."""
from __future__ import annotations

import gzip
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "judge"))
import arena  # noqa: E402
import run_matrix  # noqa: E402
import run_record  # noqa: E402
import preflight as preflight_module  # noqa: E402
import orchestrator  # noqa: E402
import trajectory_metrics  # noqa: E402


def write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def fake_condition(index: int = 0, **overrides) -> dict:
    condition = {
        "condition_id": f"cond-{index}",
        "topic": "psydefdetect",
        "framework": "ai-researcher",
        "model": "M1",
        "display_model": "M1",
        "framework_display": "AI-Researcher",
        "adapter_commit": "a" * 40,
    }
    condition.update(overrides)
    return condition


class MatrixPreflightModelTests(unittest.TestCase):
    def test_real_preflight_uses_the_condition_model_not_the_env_model(self):
        conditions = [c for c in run_matrix.load_conditions()[:1]]
        label = conditions[0]["display_model"]
        provider = {
            "OPENAI_BASE_URL": "https://example.test/v1",
            "OPENAI_API_KEY": "demo",
            "OPENAI_MODEL": "environment-model",
        }
        report = run_matrix.preflight_conditions(
            conditions, provider=provider, model_map={label: "service-model-x"},
        )
        codes = {reason["code"] for reason in report["conditions"][0]["reasons"]}
        self.assertNotIn("model_mismatch", codes, report["conditions"][0])

    def test_scheduler_preflight_uses_the_mapped_model(self):
        condition = fake_condition(actual_model="service-model-x")
        scheduler = run_matrix.Scheduler(
            [condition], state_path=Path(tempfile.mkdtemp()) / "state.json",
            executor=lambda *_: {}, preflight_fn=lambda _: {"status": "ready"},
            matrix_version="v1",
            provider={"OPENAI_BASE_URL": "https://example.test/v1",
                      "OPENAI_API_KEY": "demo", "OPENAI_MODEL": "environment-model"},
            model_map={"M1": "service-model-x"},
        )
        result = scheduler._preflight(condition)
        self.assertNotEqual(result["status"], "blocked", result)
        self.assertNotIn("model_mismatch", {r["code"] for r in result["reasons"]})

    def test_shared_preflight_blocks_unmapped_historical_label_for_all_frameworks(self):
        label = preflight_module.historical_model_labels()[0]
        adapter = arena.load_adapter(ROOT / "adapters" / "autoresearchclaw", builtin=True)
        result = preflight_module.preflight(
            "psydefdetect", adapter, model=label,
            provider={"OPENAI_BASE_URL": "https://example.test/v1",
                      "OPENAI_API_KEY": "demo", "OPENAI_MODEL": label},
            check_runtime=False,
        )
        self.assertEqual(result["status"], "blocked", result)
        self.assertIn("historical_model_label_unmapped", {r["code"] for r in result["reasons"]})


class TDCTraceContractTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.workspace = Path(self.tmp.name) / "workspace"
        self.workspace.mkdir()
        (self.workspace / "research_idea.json").write_text("{}", encoding="utf-8")
        (self.workspace / "final_report.md").write_text("report", encoding="utf-8")
        (self.workspace / "predictions.csv").write_text(
            "sample_id,endpoint,probability\n", encoding="utf-8"
        )
        write_json(self.workspace / "experiment_trace.json", {
            "framework_native_execution": True,
            "consumed_topic_input": True,
            "selected_experiment_id": "e2",
            "final_prediction_file": "predictions.csv",
            "experiments": [{"experiment_id": "e1"}, {"experiment_id": "e2"}],
            "framework_internal_model": "service-model",
            "framework_internal_api_base_url": "https://example.test/v1",
        })

    def tearDown(self):
        self.tmp.cleanup()

    def test_contract_compliant_tdc_trace_is_accepted(self):
        trace = arena.require_artifacts(arena.TOPICS["tdc_admet_tox"], self.workspace)
        self.assertEqual(trace["final_prediction_file"], "predictions.csv")

    def test_tdc_contract_documents_runner_enforced_fields(self):
        text = (ROOT / "contracts" / "tdc_admet_tox_contract.md").read_text(encoding="utf-8")
        for token in ("final_prediction_file", "framework_internal_model",
                      "framework_internal_api_base_url", "framework_native_execution",
                      "consumed_topic_input", "selected_experiment_id", "resource_budget"):
            self.assertIn(token, text)


class MatrixAttemptTests(unittest.TestCase):
    def test_runner_attempt_score_and_model_are_preserved(self):
        status, details = run_matrix.Scheduler._condition_result_status(
            None,
            {"status": "completed", "attempt_id": "runner-A", "score": 0.7,
             "model_actual": "service-model", "scoring_state": "independent_score",
             "rank_eligible": True},
        )
        self.assertEqual(status, "succeeded")
        self.assertEqual(details["runner_attempt_id"], "runner-A")
        self.assertEqual(details["score"], 0.7)
        self.assertEqual(details["model_actual"], "service-model")

    def test_deleted_run_directory_is_not_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            calls = []
            def executor(condition, attempt_dir):
                calls.append(condition["condition_id"])
                attempt_dir.mkdir(parents=True, exist_ok=True)
                (attempt_dir / "result.json").write_text("{}")
                return {"status": "completed", "scoring_state": "independent_score",
                        "rank_eligible": True, "score": 0.5, "run_dir": str(attempt_dir)}
            scheduler = run_matrix.Scheduler(
                [fake_condition()], state_path=root / "state.json", executor=executor,
                preflight_fn=lambda _: {"status": "ready"}, matrix_version="v1",
            )
            scheduler.run()
            import shutil
            shutil.rmtree(root / "attempts")
            scheduler.run()
            self.assertEqual(calls, ["cond-0", "cond-0"])

    def test_runtime_endpoint_change_invalidates_success(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            calls = []
            def executor(condition, attempt_dir):
                calls.append(condition["condition_id"])
                attempt_dir.mkdir(parents=True, exist_ok=True)
                return {"status": "completed", "scoring_state": "independent_score",
                        "rank_eligible": True, "score": 0.5, "run_dir": str(attempt_dir)}
            def scheduler(endpoint):
                return run_matrix.Scheduler(
                    [fake_condition()], state_path=root / "state.json", executor=executor,
                    preflight_fn=lambda _: {"status": "ready"}, matrix_version="v1",
                    provider={"OPENAI_BASE_URL": endpoint, "OPENAI_API_KEY": "k",
                              "OPENAI_MODEL": "m"},
                )
            scheduler("https://a.example/v1").run()
            scheduler("https://b.example/v1").run()
            self.assertEqual(calls, ["cond-0", "cond-0"])


class RetrySemanticsTests(unittest.TestCase):
    def test_retry_failed_skips_pending_and_respects_cap(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            calls = []
            conditions = [fake_condition(0), fake_condition(1, condition_id="cond-1")]
            def failing(condition, attempt_dir):
                calls.append(condition["condition_id"])
                attempt_dir.mkdir(parents=True, exist_ok=True)
                return {"status": "failed", "reason": "boom", "run_dir": str(attempt_dir)}
            scheduler = run_matrix.Scheduler(
                conditions, state_path=root / "state.json", executor=failing,
                preflight_fn=lambda _: {"status": "ready"}, matrix_version="v1",
                max_attempts=2,
            )
            scheduler.run(select=["cond-0"])
            calls.clear()
            scheduler.run(retry_failed=True)
            self.assertEqual(calls, ["cond-0"])
            calls.clear()
            scheduler.run(retry_failed=True)
            self.assertEqual(calls, [], "max_attempts must cap retries")


class MatrixPlumbingTests(unittest.TestCase):
    def test_executor_forwards_data_dir_and_judge(self):
        with tempfile.TemporaryDirectory() as tmp:
            captured = {}
            def fake_run(command, **kwargs):
                captured["command"] = command
                return type("Proc", (), {"returncode": 1, "stdout": "", "stderr": "x"})()
            scheduler = run_matrix.Scheduler(
                [fake_condition()], state_path=Path(tmp) / "state.json",
                executor=lambda *_: {}, preflight_fn=lambda _: {"status": "ready"},
                matrix_version="v1", data_dir=Path(tmp) / "data", judge=True,
            )
            with patch.object(run_matrix.subprocess, "run", side_effect=fake_run):
                scheduler._execute_with_arena(fake_condition(), Path(tmp) / "attempt")
            command = captured["command"]
            self.assertIn("--data-dir", command)
            self.assertIn(str(Path(tmp) / "data"), command)
            self.assertIn("--judge", command)


class JudgeEvidenceTests(unittest.TestCase):
    def make_run(self, root: Path, scoring: dict) -> Path:
        run = root / "psydefdetect--ai-researcher"
        workspace = run / "workspace"
        workspace.mkdir(parents=True)
        for name in ("research_idea.json", "experiment_trace.json", "final_report.md"):
            (workspace / name).write_text("{}", encoding="utf-8")
        (run / "logs").mkdir()
        (run / "logs" / "e2e.log").write_text("log", encoding="utf-8")
        write_json(run / "run_manifest.json", {
            "topic": "psydefdetect", "framework": "ai-researcher",
            "model": "requested-model", "model_actual": "actual-model",
            "attempt_id": "attempt-A", "scoring": scoring,
        })
        return run

    def test_score_failed_state_does_not_fall_back_to_leftover_metrics(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = self.make_run(Path(tmp), {"state": "score_failed", "attempt_id": "attempt-A",
                                            "reason": "scorer failed"})
            write_json(run / "local_metrics.json", {"score": 0.99})
            evidence = orchestrator.load_score_evidence(run)
            self.assertFalse(evidence["present"], evidence)

    def test_validation_only_state_is_found_and_not_rank_eligible(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = self.make_run(Path(tmp), {
                "state": "validation_only", "path": "validation_metrics.json",
                "score": 0.8, "score_source": "host_validation_labels",
                "split": "validation", "rank_eligible": False, "attempt_id": "attempt-A",
            })
            write_json(run / "validation_metrics.json", {"score": 0.8})
            evidence = orchestrator.load_score_evidence(run)
            self.assertTrue(evidence["present"])
            self.assertFalse(evidence["rank_eligible"])
            self.assertEqual(evidence["split"], "validation")

    def test_manifest_path_field_is_honored(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = self.make_run(Path(tmp), {
                "state": "independent_score", "path": "local_metrics.json",
                "score": 0.6, "score_source": "host_scorer", "split": "test",
                "rank_eligible": True, "attempt_id": "attempt-A",
            })
            write_json(run / "local_metrics.json", {"score": 0.6})
            evidence = orchestrator.load_score_evidence(run)
            self.assertTrue(evidence["present"])
            self.assertEqual(evidence["value"], 0.6)

    def test_trajectory_reads_local_metrics_and_rejects_validation_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = self.make_run(Path(tmp), {
                "state": "independent_score", "path": "local_metrics.json",
                "score": 0.4, "score_source": "host_scorer", "split": "test",
                "rank_eligible": True, "attempt_id": "attempt-A",
            })
            write_json(run / "local_metrics.json", {"psydefdetect_score": 0.4})
            value, source = trajectory_metrics.load_official_final(run, "psydef")
            self.assertEqual(value, 0.4)
            write_json(run / "run_manifest.json", {
                "topic": "psydefdetect", "attempt_id": "attempt-A",
                "scoring": {"state": "validation_only", "path": "local_metrics.json",
                            "score": 0.4, "split": "validation"},
            })
            value, _source = trajectory_metrics.load_official_final(run, "psydef")
            self.assertIsNone(value)


class HybridSafetyTests(unittest.TestCase):
    def load_hybrid(self):
        spec = importlib.util.spec_from_file_location(
            "judge_hybrid_review", ROOT / "judge" / "hybrid_judge.py"
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def make_run(self, root: Path, score_attempt: str = "attempt-A") -> Path:
        run = root / "psydefdetect--ai-researcher"
        workspace = run / "workspace"
        workspace.mkdir(parents=True)
        for name in ("research_idea.json", "experiment_trace.json", "final_report.md"):
            (workspace / name).write_text("{}", encoding="utf-8")
        (run / "logs").mkdir()
        (run / "logs" / "e2e.log").write_text("log", encoding="utf-8")
        write_json(run / "run_manifest.json", {
            "topic": "psydefdetect", "framework": "ai-researcher",
            "model": "M", "attempt_id": "attempt-A",
            "scoring": {"state": "independent_score", "score": 0.5,
                        "attempt_id": score_attempt, "rank_eligible": True},
        })
        return run

    def test_attempt_mismatch_writes_rejected_review_without_calls(self):
        hybrid = self.load_hybrid()
        with tempfile.TemporaryDirectory() as tmp:
            run = self.make_run(Path(tmp), score_attempt="attempt-B")
            calls = []
            with patch.object(hybrid.orch, "call_llm", side_effect=lambda *a, **k: calls.append(1)):
                code = hybrid.main(["--run", str(run), "--dims", "pq"])
            self.assertEqual(code, 0)
            self.assertEqual(calls, [])
            review = json.loads((run / "process_review.json").read_text())
            self.assertEqual(review["status"], "rejected")

    def test_duplicate_review_returns_before_any_call(self):
        hybrid = self.load_hybrid()
        with tempfile.TemporaryDirectory() as tmp:
            run = self.make_run(Path(tmp))
            write_json(run / "process_review.json", {"old": True})
            calls = []
            with patch.object(hybrid.orch, "call_llm", side_effect=lambda *a, **k: calls.append(1)):
                code = hybrid.main(["--run", str(run), "--dims", "pq"])
            self.assertEqual(code, 2)
            self.assertEqual(calls, [])


class ScoreOutputTests(unittest.TestCase):
    def test_missing_scorer_output_is_a_detected_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            workspace = root / "workspace"
            workspace.mkdir()
            (workspace / "predictions.jsonl").write_text("{}\n", encoding="utf-8")
            dataset = root / "dataset"
            dataset.mkdir()
            run = root / "run"
            run.mkdir()
            with patch.object(arena, "check_call", return_value=None):
                state = arena.score_local(
                    arena.TOPICS["psydefdetect"], workspace, dataset, run,
                    prediction="predictions.jsonl",
                )
            self.assertEqual(state["state"], "score_failed", state)
            self.assertIsNone(state["score"])
            self.assertIsNotNone(state["reason"])


class AdditionalCurveTests(unittest.TestCase):
    def test_lower_better_direction_is_oriented(self):
        points = [
            trajectory_metrics.Point(0, 0.5, "score", "a"),
            trajectory_metrics.Point(1, 0.4, "score", "b"),
        ]
        curve = trajectory_metrics.compute_curve(points, direction=-1)
        self.assertAlmostEqual(curve["b0_raw"], -0.5)
        self.assertAlmostEqual(curve["bT_raw"], -0.4)
        self.assertAlmostEqual(curve["ur"], 1.0)

    def test_duplicate_points_do_not_break_curve(self):
        points = [
            trajectory_metrics.Point(0, 0.2, "score", "a"),
            trajectory_metrics.Point(1, 0.2, "score", "b"),
            trajectory_metrics.Point(2, 0.3, "score", "c"),
        ]
        curve = trajectory_metrics.compute_curve(points, direction=1)
        self.assertEqual(curve["n_points"], 3)
        self.assertAlmostEqual(curve["ur"], 1 / 2)

    def test_judge_timeout_is_retried_and_recorded(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp) / "psydefdetect--ai-researcher"
            workspace = run / "workspace"
            workspace.mkdir(parents=True)
            for name in ("research_idea.json", "experiment_trace.json", "final_report.md"):
                (workspace / name).write_text("{}", encoding="utf-8")
            (run / "logs").mkdir()
            (run / "logs" / "e2e.log").write_text("log", encoding="utf-8")
            calls = []
            def timeout(*args, **kwargs):
                calls.append(1)
                raise TimeoutError("timed out")
            review = orchestrator.judge_run(
                run, model="judge-model", dims=["pq"], llm=timeout
            )
            self.assertEqual(len(calls), 3)
            self.assertIsNone(review["dimensions"]["pq"]["score"])
            self.assertIn("error", review["dimensions"]["pq"])


class TDCLabelProvenanceTests(unittest.TestCase):
    def load_prepare(self):
        spec = importlib.util.spec_from_file_location(
            "tdc_prepare_review", ROOT / "scoring" / "prepare_tdc_admet_tox_from_archive.py"
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def test_archive_hash_mismatch_is_rejected(self):
        prepare = self.load_prepare()
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / "archive.zip"
            archive.write_bytes(b"not the frozen archive")
            with self.assertRaises(SystemExit):
                prepare.verify_archive(archive, "0" * 64)

    def test_invalid_archive_label_is_rejected(self):
        prepare = self.load_prepare()
        with tempfile.TemporaryDirectory() as tmp:
            raw = Path(tmp) / "admet_group"
            for endpoint, folder in (("AMES", "ames"), ("hERG", "herg"), ("DILI", "dili")):
                directory = raw / folder
                directory.mkdir(parents=True)
                for name, rows in {
                    "train_val.csv": [("CCO", "1")],
                    "test.csv": [("CCO", "2")],
                }.items():
                    with (directory / name).open("w", newline="", encoding="utf-8") as handle:
                        import csv
                        writer = csv.writer(handle)
                        writer.writerow(["Drug", "Y"])
                        writer.writerows(rows)
            split = {"validation_rows": {"AMES": [0], "hERG": [0], "DILI": [0]},
                     "source_revision": "x", "archive_sha256": "0" * 64,
                     "sample_id_rule": "x"}
            with self.assertRaises(SystemExit):
                prepare.build_from_archive(raw, split)


class TDCRunnerValidationTests(unittest.TestCase):
    def test_contract_validation_failure_blocks_formal_score(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dataset = root / "tdc_admet_tox"
            (dataset / "public").mkdir(parents=True)
            (dataset / "private").mkdir()
            (dataset / "private" / "test_labels.csv").write_text(
                "sample_id,endpoint,label\n", encoding="utf-8"
            )
            adapter = {"id": "ai-researcher", "upstream_commit": "a" * 40,
                       "directory": ROOT / "adapters" / "ai-researcher"}
            route = {"command": ["python", "run.py"], "native_marker": "NATIVE",
                     "image": "example/framework:test", "status": "experimental"}
            calls = []
            def fake_launch(command, name, topic, run, provider, timeout):
                workspace = run / "workspace"
                (workspace / "research_idea.json").write_text("{}", encoding="utf-8")
                (workspace / "final_report.md").write_text("report", encoding="utf-8")
                (workspace / "predictions.csv").write_text(
                    "sample_id,endpoint,probability\n", encoding="utf-8"
                )
                write_json(workspace / "experiment_trace.json", {
                    "framework_native_execution": True, "consumed_topic_input": True,
                    "selected_experiment_id": "e2",
                    "final_prediction_file": "predictions.csv",
                    "experiments": [{"experiment_id": "e1"}, {"experiment_id": "e2"}],
                    "framework_internal_model": "service-model",
                    "framework_internal_api_base_url": "https://example.test/v1",
                })
                return "NATIVE\n"
            with patch.object(arena, "preflight", return_value={"status": "ready", "reasons": []}), \
                 patch.object(arena, "prepare_dataset", return_value=dataset), \
                 patch.object(arena, "project_visible_dataset", return_value=dataset / "public"), \
                 patch.object(arena, "prepare_image", return_value="example/framework:test"), \
                 patch.object(arena, "launch", side_effect=fake_launch), \
                 patch.object(arena, "validate_tdc_stage", return_value=(False, "missing environment.json")), \
                 patch.object(arena, "score_local", side_effect=lambda *a, **k: calls.append(1)):
                outcome = arena.run_pair(
                    arena.TOPICS["tdc_admet_tox"], adapter, route, root / "batch",
                    (root / "data", root / "cache", 60),
                    {"OPENAI_MODEL": "service-model",
                     "OPENAI_BASE_URL": "https://example.test/v1",
                     "OPENAI_API_KEY": "demo"},
                )
            self.assertEqual(outcome["status"], "score_failed", outcome)
            self.assertIn("framework-stage", outcome.get("reason", ""))
            self.assertEqual(calls, [], "host scorer must not run after contract validation fails")


class MatrixArtifactVerificationTests(unittest.TestCase):
    def test_deleted_artifact_under_a_valid_directory_forces_rerun(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            calls = []
            def executor(condition, attempt_dir):
                calls.append(condition["condition_id"])
                workspace = attempt_dir / "workspace"
                workspace.mkdir(parents=True)
                artifact = workspace / "result.json"
                artifact.write_text("{}", encoding="utf-8")
                write_json(attempt_dir / "run_manifest.json", {
                    "attempt_id": attempt_dir.name,
                    "execution": {"state": "completed"},
                    "scoring": {"state": "independent_score", "score": 0.5,
                                "rank_eligible": True},
                    "artifacts": {
                        "workspace/result.json": {
                            "sha256": run_record.sha256_file(artifact)
                        }
                    },
                })
                return {"status": "completed", "scoring_state": "independent_score",
                        "rank_eligible": True, "score": 0.5, "run_dir": str(attempt_dir)}
            scheduler = run_matrix.Scheduler(
                [fake_condition()], state_path=root / "state.json", executor=executor,
                preflight_fn=lambda _: {"status": "ready"}, matrix_version="v1",
            )
            scheduler.run()
            (root / "attempts" / "cond-0").rglob("result.json")
            for artifact in (root / "attempts").rglob("result.json"):
                artifact.unlink()
            scheduler.run()
            self.assertEqual(calls, ["cond-0", "cond-0"])

    def test_dataset_marker_change_invalidates_success(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data = root / "data"
            topic_dir = data / "psydefdetect"
            topic_dir.mkdir(parents=True)
            marker = topic_dir / "split_manifest.json"
            marker.write_text('{"v":1}', encoding="utf-8")
            calls = []
            def executor(condition, attempt_dir):
                calls.append(condition["condition_id"])
                attempt_dir.mkdir(parents=True, exist_ok=True)
                return {"status": "completed", "scoring_state": "independent_score",
                        "rank_eligible": True, "score": 0.5, "run_dir": str(attempt_dir)}
            def scheduler():
                return run_matrix.Scheduler(
                    [fake_condition()], state_path=root / "state.json", executor=executor,
                    preflight_fn=lambda _: {"status": "ready"}, matrix_version="v1",
                    data_dir=data,
                )
            scheduler().run()
            marker.write_text('{"v":2}', encoding="utf-8")
            scheduler().run()
            self.assertEqual(calls, ["cond-0", "cond-0"])


class ReleaseDeterminismTests(unittest.TestCase):
    def test_tar_gzip_mtime_is_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "dist"
            result = __import__("subprocess").run(
                [sys.executable, str(ROOT / "scripts" / "build_release.py"),
                 "--out-dir", str(out), "--version", "det-review"],
                capture_output=True, text=True, cwd=ROOT,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            with gzip.open(out / "autoresearch-arena-det-review.tar.gz", "rb") as handle:
                handle.read()
            raw = (out / "autoresearch-arena-det-review.tar.gz").read_bytes()[:10]
            # gzip header MTIME is bytes 4..8, little-endian.
            self.assertEqual(raw[4:8], b"\x00\x00\x00\x00")


if __name__ == "__main__":
    unittest.main()