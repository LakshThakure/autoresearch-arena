#!/usr/bin/env python3
"""Tests for the AutoResearchClaw launch orchestration."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "adapters" / "autoresearchclaw"))
import launch  # noqa: E402


class LaunchTests(unittest.TestCase):
    def _env(self, workspace: Path, topic: str = "psydefdetect") -> dict:
        prompt = workspace / "prompt.txt"
        prompt.write_text("arena objective", encoding="utf-8")
        return {
            "WORKSPACE": str(workspace),
            "ARENA_TOPIC": topic,
            "ARENA_PROMPT": str(prompt),
            "OPENAI_BASE_URL": "https://example.test/v1",
            "OPENAI_API_KEY": "dummy-key-not-secret",
            "OPENAI_MODEL": "test-model",
            "ARENA_ATTEMPT_ID": "attempt-1",
        }

    def test_psydef_runs_verifies_and_promotes(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            (workspace / "automation").mkdir()
            (workspace / "automation" / "execution_contract.md").write_text(
                "contract", encoding="utf-8"
            )
            env = self._env(workspace)
            calls: list[str] = []
            with patch.dict(os.environ, env, clear=True):
                with patch.object(launch.legacy, "prepare_workspace") as prepare, \
                     patch.object(launch.subprocess, "run") as run, \
                     patch.object(launch.legacy, "verify_idea") as verify, \
                     patch.object(launch.handoff, "promote") as promote:
                    run.return_value = SimpleNamespace(returncode=0)
                    verify.side_effect = lambda *a, **k: calls.append("verify")
                    promote.side_effect = lambda *a, **k: calls.append("promote")
                    code = launch.main()

            self.assertEqual(code, 0)
            self.assertEqual(calls, ["promote", "verify"])
            prepare.assert_called_once()
            kwargs = prepare.call_args.kwargs
            self.assertEqual(kwargs["topic"], "psydefdetect")
            self.assertEqual(kwargs["framework_root"], Path("/opt/framework"))
            self.assertEqual(kwargs["artifact_root"], workspace / "artifacts" / "psydefdetect-attempt-1")
            command = run.call_args.args[0]
            self.assertEqual(command[:4], [sys.executable, "-m", "researchclaw.cli", "run"])
            self.assertIn("--output", command)
            self.assertIn(str(workspace / "artifacts" / "psydefdetect-attempt-1"), command)
            verify.assert_called_once_with(workspace)
            promote.assert_called_once()
            self.assertEqual(promote.call_args.args[0], "psydefdetect")

    def test_psydef_native_failure_skips_verification_and_handoff(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            (workspace / "automation").mkdir()
            (workspace / "automation" / "execution_contract.md").write_text(
                "contract", encoding="utf-8"
            )
            env = self._env(workspace)
            with patch.dict(os.environ, env, clear=True):
                with patch.object(launch.legacy, "prepare_workspace"), \
                     patch.object(launch.subprocess, "run") as run, \
                     patch.object(launch.legacy, "verify_idea") as verify, \
                     patch.object(launch.handoff, "promote") as promote:
                    run.return_value = SimpleNamespace(returncode=7)
                    code = launch.main()

            self.assertEqual(code, 7)
            verify.assert_not_called()
            promote.assert_not_called()

    def test_generic_topic_uses_generic_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            env = self._env(workspace, topic="arc_wbe_2026")
            with patch.dict(os.environ, env, clear=True):
                with patch.object(launch, "patch_topic_init") as topic_patch, \
                     patch.object(launch.subprocess, "run") as run, \
                     patch.object(launch.legacy, "prepare_workspace") as prepare, \
                     patch.object(launch.handoff, "promote") as promote:
                    run.return_value = SimpleNamespace(returncode=0)
                    code = launch.main()

            self.assertEqual(code, 0)
            topic_patch.assert_called_once()
            prepare.assert_not_called()
            promote.assert_not_called()
            self.assertEqual(run.call_args.args[0][0], "researchclaw")


if __name__ == "__main__":
    unittest.main()