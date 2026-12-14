#!/usr/bin/env python3
"""Tests for the ported AutoResearchClaw Stage 8 idea-lock patch."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "adapters" / "autoresearchclaw"))
import autoresearchclaw_legacy as legacy  # noqa: E402

SYNTH = '''import json


def _execute_hypothesis_gen(state, config, stage_dir):
    (stage_dir / "hypotheses.md").write_text(hypotheses_md, encoding="utf-8")


def _execute_something_else():
    pass
'''


class LegacyWorkspaceTests(unittest.TestCase):
    def test_render_config_substitutes_placeholders(self):
        text = legacy.render_config(
            'model: "__OPENAI_MODEL__"\nbase: "__OPENAI_BASE_URL__"\nout: "__ARTIFACT_ROOT__"\npython: "__PYTHON_PATH__"\n',
            model="test-model",
            base_url="https://example.test/v1",
            artifact_root="/workspace/artifacts/run",
            python_path="/usr/local/bin/python3",
        )
        self.assertIn('model: "test-model"', text)
        self.assertIn('base: "https://example.test/v1"', text)
        self.assertIn('out: "/workspace/artifacts/run"', text)
        self.assertIn('python: "/usr/local/bin/python3"', text)
        self.assertNotIn("__", text)

    def test_prepare_workspace_copies_templates_and_links_dataset(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            workspace = root / "workspace"
            workspace.mkdir()
            framework = root / "framework"
            (framework / "researchclaw").mkdir(parents=True)
            (framework / "researchclaw" / "marker.txt").write_text("fw", encoding="utf-8")
            (framework / ".git").mkdir()
            (framework / ".git" / "HEAD").write_text("ref: main\n", encoding="utf-8")
            scoring = root / "scoring"
            scoring.mkdir()
            (scoring / "run_psydefdetect_local_score.py").write_text("# scorer\n", encoding="utf-8")
            inputs = root / "input"
            inputs.mkdir()
            (inputs / "psydefdetect_split.canonical.json").write_text("{}", encoding="utf-8")
            dataset = root / "dataset"
            dataset.mkdir()
            data_link = root / "data" / "psydefdetect"

            legacy.prepare_workspace(
                workspace=workspace,
                framework_root=framework,
                topic="psydefdetect",
                artifact_root=workspace / "artifacts" / "run",
                model="test-model",
                base_url="https://example.test/v1",
                scoring_dir=scoring,
                input_dir=inputs,
                data_link=data_link,
                dataset_target=dataset,
                apply_patches=False,
            )

            self.assertTrue((workspace / "researchclaw" / "marker.txt").is_file())
            self.assertFalse((workspace / ".git").exists())
            self.assertTrue((workspace / "config.psydefdetect.yaml").is_file())
            self.assertTrue((workspace / "evaluation_prompts" / "psydefdetect_code_generation.md").is_file())
            self.assertTrue((workspace / "automation" / "scripts" / "run_psydefdetect_local_score.py").is_file())
            self.assertTrue((workspace / "automation" / "psydefdetect_split.json").is_file())
            self.assertTrue(data_link.is_symlink())
            self.assertEqual(data_link.resolve(), dataset.resolve())
            config = (workspace / "config.psydefdetect.yaml").read_text()
            self.assertIn('primary_model: "test-model"', config)
            self.assertIn('base_url: "https://example.test/v1"', config)
            self.assertIn(str(workspace / "artifacts" / "run"), config)
            self.assertIn(f'python_path: "{sys.executable}"', config)
            self.assertNotIn("__OPENAI", config)

    def test_prepare_workspace_rejects_unported_topic(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(legacy.LegacyPatchError):
                legacy.prepare_workspace(
                    workspace=Path(tmp) / "workspace",
                    framework_root=Path(tmp) / "framework",
                    topic="arc_wbe_2026",
                    artifact_root=Path(tmp) / "artifact",
                    model="m",
                    base_url="https://example.test/v1",
                    apply_patches=False,
                )


class Stage8IdeaLockTests(unittest.TestCase):
    def _synthesis(self, tmp: str) -> Path:
        path = Path(tmp) / "researchclaw" / "pipeline" / "stage_impls" / "_synthesis.py"
        path.parent.mkdir(parents=True)
        path.write_text(SYNTH, encoding="utf-8")
        return path

    def test_patch_inserts_adapter_and_lock_and_is_idempotent(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self._synthesis(tmp)
            self.assertTrue(legacy.apply_stage8_idea_lock(Path(tmp)))
            text = path.read_text()
            self.assertIn("def _framework_stage8_idea_fields(", text)
            self.assertIn("research_idea_locked", text)
            self.assertIn("import hashlib", text)
            self.assertEqual(text.count("def _framework_stage8_idea_fields("), 1)
            self.assertFalse(legacy.apply_stage8_idea_lock(Path(tmp)))
            self.assertEqual(path.read_text().count("def _framework_stage8_idea_fields("), 1)

    def test_patch_refuses_missing_hypotheses_marker(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "researchclaw" / "pipeline" / "stage_impls" / "_synthesis.py"
            path.parent.mkdir(parents=True)
            path.write_text("import json\n\ndef _execute_hypothesis_gen():\n    pass\n", encoding="utf-8")
            with self.assertRaises(legacy.LegacyPatchError):
                legacy.apply_stage8_idea_lock(Path(tmp))


class IdeaLockVerificationTests(unittest.TestCase):
    def _valid(self, tmp: str) -> Path:
        import hashlib
        import json
        workspace = Path(tmp) / "workspace"
        workspace.mkdir()
        idea = {
            "framework": "AutoResearchClaw",
            "idea_locked_before_experiments": True,
            "source_artifact": "stage-08/hypotheses.md",
            "hypothesis": "h",
            "method_rationale": "m",
            "expected_failure_modes": "f",
            "comparison_logic": "c",
            "lock_event_id": "event-1",
            "locked_at": "2026-12-14T00:00:00+00:00",
        }
        idea_path = workspace / "research_idea.json"
        idea_path.write_text(json.dumps(idea), encoding="utf-8")
        event = {
            "event": "research_idea_locked",
            "owner": "framework",
            "writer": "AutoResearchClaw",
            "artifact": "research_idea.json",
            "event_id": "event-1",
            "timestamp": "2026-12-14T00:00:00+00:00",
            "artifact_sha256": hashlib.sha256(idea_path.read_bytes()).hexdigest(),
        }
        (workspace / "research_idea_lock_event.json").write_text(json.dumps(event), encoding="utf-8")
        trace = {
            "idea_artifact": "research_idea.json",
            "idea_locked_before_experiments": True,
            "first_experiment_started_at": "2026-12-14T00:00:01+00:00",
        }
        (workspace / "experiment_trace.json").write_text(json.dumps(trace), encoding="utf-8")
        return workspace

    def test_accepts_valid_lock(self):
        with tempfile.TemporaryDirectory() as tmp:
            legacy.verify_idea(Path(self._valid(tmp)))

    def test_rejects_hash_mismatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace = self._valid(tmp)
            idea = workspace / "research_idea.json"
            idea.write_text(idea.read_text() + " ", encoding="utf-8")
            with self.assertRaises(legacy.LegacyPatchError):
                legacy.verify_idea(workspace)


if __name__ == "__main__":
    unittest.main()