#!/usr/bin/env python3
"""Tests for the AutoResearchClaw root-level artifact handoff."""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "adapters" / "autoresearchclaw"))
import arena  # noqa: E402
import handoff  # noqa: E402


def make_workspace(tmp: Path) -> tuple[Path, Path]:
    workspace = tmp / "workspace"
    workspace.mkdir()
    artifact_root = workspace / "artifacts" / "psydefdetect-bench"
    (artifact_root / "deliverables").mkdir(parents=True)
    return workspace, artifact_root


def write(path: Path, content: str = "x") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def valid_trace(prediction: str = "predictions.jsonl") -> dict:
    return {
        "framework_native_execution": True,
        "consumed_topic_input": True,
        "selected_experiment_id": "exp1",
        "experiments": [{"experiment_id": "exp1"}, {"experiment_id": "exp2"}],
        "prediction_artifact": prediction,
        "framework_internal_model": "test-model",
        "framework_internal_api_base_url": "https://example.test/v1",
    }


def write_root_idea(workspace: Path) -> None:
    write(workspace / "research_idea.json", "{}")


class HandoffTests(unittest.TestCase):
    def test_psydef_promotes_prediction_trace_and_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace, artifact_root = make_workspace(Path(tmp))
            deliverables = artifact_root / "deliverables"
            write(deliverables / "predictions.jsonl", '{"id":"x","predicted_label":1}\n')
            write(deliverables / "experiment_trace.json", json.dumps(valid_trace()))
            write(deliverables / "final_report.md", "# Report\n")
            write(deliverables / "score.json", '{"psydefdetect_score": 0.5}\n')
            write_root_idea(workspace)

            result = handoff.promote("psydefdetect", workspace, artifact_root)

            self.assertEqual((workspace / "predictions.jsonl").read_text(), '{"id":"x","predicted_label":1}\n')
            self.assertEqual((workspace / "final_report.md").read_text(), "# Report\n")
            self.assertTrue((workspace / "experiment_trace.json").is_file())
            self.assertFalse((workspace / "score.json").exists())
            self.assertIn("predictions.jsonl", result["promoted"])

    def test_psydef_prefers_predictions_over_submission(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace, artifact_root = make_workspace(Path(tmp))
            deliverables = artifact_root / "deliverables"
            write(deliverables / "predictions.jsonl", "p\n")
            write(deliverables / "submission.csv", "id,label\n")
            write(deliverables / "experiment_trace.json", json.dumps(valid_trace()))
            write(deliverables / "final_report.md", "# Report\n")
            write_root_idea(workspace)

            handoff.promote("psydefdetect", workspace, artifact_root)

            self.assertTrue((workspace / "predictions.jsonl").is_file())
            self.assertFalse((workspace / "submission.csv").exists())

    def test_missing_required_trace_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace, artifact_root = make_workspace(Path(tmp))
            deliverables = artifact_root / "deliverables"
            write(deliverables / "predictions.jsonl", "p\n")
            write(deliverables / "final_report.md", "# Report\n")
            write_root_idea(workspace)

            with self.assertRaises(handoff.HandoffError) as raised:
                handoff.promote("psydefdetect", workspace, artifact_root)
            self.assertIn("experiment_trace.json", str(raised.exception))

    def test_artifact_root_outside_workspace_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp) / "workspace"
            workspace.mkdir()
            outside = Path(tmp) / "outside"
            (outside / "deliverables").mkdir(parents=True)
            with self.assertRaises(handoff.HandoffError):
                handoff.promote("psydefdetect", workspace, outside.resolve())

    def test_symlink_in_deliverables_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace, artifact_root = make_workspace(Path(tmp))
            deliverables = artifact_root / "deliverables"
            write(deliverables / "real.json", "x")
            (deliverables / "experiment_trace.json").symlink_to(deliverables / "real.json")
            write(deliverables / "final_report.md", "# Report\n")
            with self.assertRaises(handoff.HandoffError):
                handoff.promote("psydefdetect", workspace, artifact_root)

    def test_existing_root_artifact_is_accepted(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace, artifact_root = make_workspace(Path(tmp))
            write(workspace / "experiment_trace.json", json.dumps(valid_trace()))
            write(workspace / "final_report.md", "# Root report\n")
            deliverables = artifact_root / "deliverables"
            write(deliverables / "predictions.jsonl", "p\n")
            write_root_idea(workspace)

            handoff.promote("psydefdetect", workspace, artifact_root)

            self.assertEqual((workspace / "final_report.md").read_text(), "# Root report\n")

    def test_psydef_moves_framework_score_out_of_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace, artifact_root = make_workspace(Path(tmp))
            deliverables = artifact_root / "deliverables"
            write(deliverables / "predictions.jsonl", "p\n")
            write(deliverables / "experiment_trace.json", json.dumps(valid_trace()))
            write(deliverables / "final_report.md", "# Report\n")
            write(workspace / "score.json", '{"psydefdetect_score": 0.5}\n')
            write_root_idea(workspace)

            handoff.promote("psydefdetect", workspace, artifact_root)

            self.assertFalse((workspace / "score.json").exists())
            moved = artifact_root / "framework_score.json"
            self.assertTrue(moved.is_file())
            self.assertIn("psydefdetect_score", moved.read_text())

    def test_psydef_requires_root_idea(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace, artifact_root = make_workspace(Path(tmp))
            deliverables = artifact_root / "deliverables"
            write(deliverables / "predictions.jsonl", "p\n")
            write(deliverables / "experiment_trace.json", json.dumps(valid_trace()))
            write(deliverables / "final_report.md", "# Report\n")
            write(deliverables / "research_idea.json", "{}")
            with self.assertRaises(handoff.HandoffError) as raised:
                handoff.promote("psydefdetect", workspace, artifact_root)
            self.assertIn("research_idea.json", str(raised.exception))

    def test_arc_rejects_preexisting_root_score(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace, artifact_root = make_workspace(Path(tmp))
            write(workspace / "score.json", "{}\n")
            deliverables = artifact_root / "deliverables"
            write(deliverables / "experiment_trace.json", json.dumps(valid_trace("submission.json")))
            write(deliverables / "final_report.md", "# Report\n")
            with self.assertRaises(handoff.HandoffError):
                handoff.promote("arc_wbe_2026", workspace, artifact_root)

    def test_mountaincar_promotes_checkpoints_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace, artifact_root = make_workspace(Path(tmp))
            deliverables = artifact_root / "deliverables"
            write(deliverables / "research_idea.json", "{}")
            write(deliverables / "experiment_trace.json", json.dumps(valid_trace()))
            write(deliverables / "final_report.md", "# Report\n")
            for i in range(5):
                write(deliverables / "checkpoints" / f"config{i}.pkl", f"ckpt{i}")
            handoff.promote("mountaincar_continuous", workspace, artifact_root)
            files = sorted((workspace / "checkpoints").glob("config*.pkl"))
            self.assertEqual(len(files), 5)

    def test_promoted_workspace_passes_runner_contract(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace, artifact_root = make_workspace(Path(tmp))
            deliverables = artifact_root / "deliverables"
            write(deliverables / "predictions.jsonl", '{"id":"x","predicted_label":1}\n')
            write(deliverables / "experiment_trace.json", json.dumps(valid_trace()))
            write(deliverables / "final_report.md", "# Report\n")
            write(workspace / "research_idea.json", "{}")

            handoff.promote("psydefdetect", workspace, artifact_root)
            trace = arena.require_artifacts(arena.TOPICS["psydefdetect"], workspace)
            self.assertEqual(trace["selected_experiment_id"], "exp1")
            self.assertEqual(
                arena.select_prediction_artifact(arena.TOPICS["psydefdetect"], workspace),
                "predictions.jsonl",
            )

    def test_no_symlink_escape_via_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace, artifact_root = make_workspace(Path(tmp))
            deliverables = artifact_root / "deliverables"
            outside = Path(tmp) / "outside"
            outside.mkdir()
            write(outside / "final_report.md", "# Outside\n")
            (deliverables / "final_report.md").symlink_to(outside / "final_report.md")
            write(deliverables / "experiment_trace.json", json.dumps(valid_trace()))
            with self.assertRaises(handoff.HandoffError):
                handoff.promote("psydefdetect", workspace, artifact_root)


if __name__ == "__main__":
    unittest.main()