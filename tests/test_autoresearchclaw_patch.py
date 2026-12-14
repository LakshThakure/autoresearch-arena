#!/usr/bin/env python3
"""Tests for the AutoResearchClaw topic_init empty-goal compatibility patch."""
from __future__ import annotations

import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PATCHER = ROOT / "adapters" / "autoresearchclaw" / "topic_init_patch.py"

ORIGINAL = '''    if llm is not None:
        _pm = prompts or PromptManager()
        _overlay = _get_evolution_overlay(run_dir, "topic_init")
        sp = _pm.for_stage(
            "topic_init",
            evolution_overlay=_overlay,
            topic=topic,
            domains=domains,
            project_name=config.project.name,
            quality_threshold=config.research.quality_threshold,
        )
        resp = llm.chat(
            [{"role": "user", "content": sp.user}],
            system=sp.system,
        )
        goal_md = resp.content
    else:
'''


def load_patcher():
    spec = importlib.util.spec_from_file_location("autoresearchclaw_topic_patch", PATCHER)
    module = importlib.util.module_from_spec(spec)
    sys.modules["autoresearchclaw_topic_patch"] = module
    spec.loader.exec_module(module)
    return module


class TopicInitPatchTests(unittest.TestCase):
    def test_patch_adds_bounded_retry_and_refuses_empty_goal(self):
        patcher = load_patcher()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "_topic.py"
            path.write_text(ORIGINAL, encoding="utf-8")
            self.assertTrue(patcher.patch_topic_init(path))
            text = path.read_text(encoding="utf-8")
            self.assertIn("max_tokens=_topic_max_tokens", text)
            self.assertIn("max_tokens=32768", text)
            self.assertIn("if not goal_md.strip()", text)
            self.assertIn("topic_init returned an empty goal after retry", text)
            self.assertNotIn("goal_md = resp.content\n    else:", text)

    def test_patch_is_idempotent(self):
        patcher = load_patcher()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "_topic.py"
            path.write_text(ORIGINAL, encoding="utf-8")
            self.assertTrue(patcher.patch_topic_init(path))
            first = path.read_text(encoding="utf-8")
            self.assertFalse(patcher.patch_topic_init(path))
            self.assertEqual(path.read_text(encoding="utf-8"), first)

    def test_patch_fails_loudly_when_upstream_changes(self):
        patcher = load_patcher()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "_topic.py"
            path.write_text("def different():\n    pass\n", encoding="utf-8")
            with self.assertRaisesRegex(SystemExit, "patch target"):
                patcher.patch_topic_init(path)

    def test_launch_applies_patch_before_native_run(self):
        launch = (ROOT / "adapters" / "autoresearchclaw" / "launch.py").read_text(encoding="utf-8")
        self.assertIn("from topic_init_patch import patch_topic_init", launch)
        self.assertIn("patch_topic_init()", launch)
        self.assertLess(launch.index("patch_topic_init()"), launch.index("completed = subprocess.run"))


if __name__ == "__main__":
    unittest.main()