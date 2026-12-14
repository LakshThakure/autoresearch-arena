#!/usr/bin/env python3
"""Adapter schema, built-in manifest and preflight compatibility tests.

Run directly: python3 tests/test_adapter_compat.py
These tests are offline: they inspect source files and environment shapes and
never launch Docker, download data or call a model API.
"""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VALIDATOR = ROOT / "scripts" / "validate_schemas.py"
EXAMPLE = ROOT / "templates" / "example-adapter" / "adapter.json"
BUILTIN_DIRS = sorted(p.parent for p in (ROOT / "adapters").glob("*/adapter.json"))


def run_validator(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(VALIDATOR), *args],
        capture_output=True,
        text=True,
        cwd=ROOT,
    )


def load_preflight():
    path = ROOT / "scripts" / "preflight.py"
    spec = importlib.util.spec_from_file_location("arena_preflight", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules["arena_preflight"] = module
    spec.loader.exec_module(module)
    return module


def load_arena():
    path = ROOT / "scripts" / "arena.py"
    spec = importlib.util.spec_from_file_location("arena_for_compat", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules["arena_for_compat"] = module
    spec.loader.exec_module(module)
    return module


class SchemaTests(unittest.TestCase):
    def test_all_repo_validates_every_builtin_manifest(self):
        result = run_validator("--all-repo")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["status"], "passed")
        for directory in BUILTIN_DIRS:
            self.assertIn(f"manifest/{directory.name}", payload["checks"])

    def test_builtin_manifest_with_bad_commit_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            payload = json.loads((BUILTIN_DIRS[0] / "adapter.json").read_text())
            payload["upstream_commit"] = "abc123"
            path = Path(tmp) / "adapter.json"
            path.write_text(json.dumps(payload), encoding="utf-8")
            result = run_validator("--manifest", str(path))
            self.assertNotEqual(result.returncode, 0, result.stdout)
            self.assertIn("upstream_commit", result.stdout)

    def test_manifest_with_empty_license_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            payload = json.loads((BUILTIN_DIRS[0] / "adapter.json").read_text())
            payload["license_spdx"] = ""
            path = Path(tmp) / "adapter.json"
            path.write_text(json.dumps(payload), encoding="utf-8")
            result = run_validator("--manifest", str(path))
            self.assertNotEqual(result.returncode, 0, result.stdout)
            self.assertIn("license_spdx", result.stdout)

    def test_route_missing_image_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            payload = json.loads((BUILTIN_DIRS[0] / "adapter.json").read_text())
            route = payload["topics"]["psydefdetect"]
            route.pop("image")
            path = Path(tmp) / "adapter.json"
            path.write_text(json.dumps(payload), encoding="utf-8")
            result = run_validator("--manifest", str(path))
            self.assertNotEqual(result.returncode, 0, result.stdout)
            self.assertIn("image", result.stdout)

    def test_route_with_unknown_field_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            payload = json.loads((BUILTIN_DIRS[0] / "adapter.json").read_text())
            payload["topics"]["psydefdetect"]["unexpected"] = True
            path = Path(tmp) / "adapter.json"
            path.write_text(json.dumps(payload), encoding="utf-8")
            result = run_validator("--manifest", str(path))
            self.assertNotEqual(result.returncode, 0, result.stdout)
            self.assertIn("unexpected", result.stdout)

    def test_custom_example_without_upstream_metadata_passes(self):
        result = run_validator("--manifest", str(EXAMPLE))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_builtin_loader_requires_entry_and_evidence(self):
        arena = load_arena()
        with tempfile.TemporaryDirectory() as tmp:
            payload = json.loads((BUILTIN_DIRS[0] / "adapter.json").read_text())
            directory = Path(tmp) / payload["id"]
            directory.mkdir()
            payload.pop("native_docs")
            (directory / "adapter.json").write_text(json.dumps(payload), encoding="utf-8")
            (directory / "launch.py").write_text("", encoding="utf-8")
            (directory / "Dockerfile").write_text("", encoding="utf-8")
            with self.assertRaisesRegex(arena.ArenaError, "native_docs"):
                arena.load_adapter(directory, builtin=True)

    def test_builtin_loader_rejects_missing_entry_file(self):
        arena = load_arena()
        with tempfile.TemporaryDirectory() as tmp:
            payload = json.loads((BUILTIN_DIRS[0] / "adapter.json").read_text())
            directory = Path(tmp) / payload["id"]
            directory.mkdir()
            (directory / "adapter.json").write_text(json.dumps(payload), encoding="utf-8")
            (directory / "Dockerfile").write_text("", encoding="utf-8")
            with self.assertRaisesRegex(arena.ArenaError, "entry file"):
                arena.load_adapter(directory, builtin=True)


class PreflightTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.preflight = load_preflight()
        cls.arena = load_arena()
        cls.adapters = {}
        for directory in BUILTIN_DIRS:
            cls.adapters[directory.name] = cls.arena.load_adapter(directory, builtin=True)

    def call(self, framework: str, topic: str, model: str, **kwargs):
        return self.preflight.preflight(
            topic,
            self.adapters[framework],
            model=model,
            provider={},
            check_runtime=False,
            **kwargs,
        )

    def test_all_historical_labels_are_blocked_with_a_concrete_reason(self):
        labels = self.preflight.historical_model_labels()
        self.assertEqual(len(labels), 4)
        topics = ["arc_wbe_2026", "babylm", "mountaincar_continuous", "psydefdetect", "tdc_admet_tox"]
        for label in labels:
            for topic in topics:
                with self.subTest(model=label, topic=topic):
                    result = self.call("ai-scientist-v2", topic, label)
                    self.assertEqual(result["status"], "blocked", result)
                    codes = {reason["code"] for reason in result["reasons"]}
                    self.assertIn("historical_model_label_unmapped", codes)

    def test_upstream_vision_model_is_not_blocked_by_model_identity(self):
        result = self.call("ai-scientist-v2", "psydefdetect", "gpt-4o-2024-05-13")
        codes = {reason["code"] for reason in result["reasons"]}
        self.assertNotIn("historical_model_label_unmapped", codes)
        self.assertNotIn("model_not_in_native_allowlist", codes)

    def test_missing_credentials_are_detected_before_launch(self):
        result = self.call("autoresearchclaw", "psydefdetect", "example-model")
        self.assertEqual(result["status"], "blocked", result)
        self.assertIn("missing_credentials", {reason["code"] for reason in result["reasons"]})

    def test_unknown_route_is_unsupported(self):
        adapter = dict(self.adapters["autoresearchclaw"])
        adapter["topics"] = dict(adapter["topics"])
        adapter["topics"].pop("psydefdetect")
        result = self.preflight.preflight(
            "psydefdetect", adapter, model="example-model", provider={}, check_runtime=False
        )
        self.assertEqual(result["status"], "unsupported", result)

    def test_aris_requires_linux_x86_64(self):
        result = self.call(
            "aris",
            "psydefdetect",
            "example-model",
            system={"machine": "aarch64", "platform": "Linux"},
        )
        self.assertEqual(result["status"], "blocked", result)
        self.assertIn("unsupported_architecture", {reason["code"] for reason in result["reasons"]})

    def test_output_subdirectory_risk_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp) / "custom"
            directory.mkdir()
            manifest = json.loads((BUILTIN_DIRS[0] / "adapter.json").read_text())
            manifest["id"] = "custom"
            manifest["topics"] = {
                "psydefdetect": {
                    "image": "example/custom:latest",
                    "command": ["python", "/arena-adapter/launch.py"],
                    "native_marker": "done",
                    "status": "experimental",
                }
            }
            (directory / "adapter.json").write_text(json.dumps(manifest), encoding="utf-8")
            (directory / "launch.py").write_text(
                "out = '/workspace/native-artifacts'\n", encoding="utf-8"
            )
            adapter = self.arena.load_adapter(directory, builtin=False)
            result = self.preflight.preflight(
                "psydefdetect", adapter, model="example-model", provider={}, check_runtime=False
            )
            self.assertIn(
                "output_subdirectory_risk", {reason["code"] for reason in result["reasons"]}
            )


if __name__ == "__main__":
    unittest.main()