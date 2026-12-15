#!/usr/bin/env python3
"""Release bundle test: build from tracked files, extract, and run offline checks."""
from __future__ import annotations

import json
import subprocess
import sys
import tarfile
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUILDER = ROOT / "scripts" / "build_release.py"


class ReleaseBundleTests(unittest.TestCase):
    def test_bundle_contains_the_public_surface_and_runs_without_git(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "dist"
            result = subprocess.run(
                [sys.executable, str(BUILDER), "--out-dir", str(out), "--version", "test-0"],
                capture_output=True, text=True, cwd=ROOT,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            manifest = json.loads((out / "release-manifest.json").read_text())
            self.assertFalse(manifest["published"])
            self.assertEqual(manifest["verification"]["dry_run_routes"], 40)
            self.assertEqual(manifest["contents"]["adapters"], 8)
            self.assertEqual(manifest["contents"]["contracts"], 5)
            self.assertTrue(manifest["contents"]["has_runner"])
            self.assertTrue(manifest["contents"]["has_matrix"])
            self.assertTrue(manifest["contents"]["has_judge_prompts"])
            sums = (out / "SHA256SUMS").read_text().splitlines()
            self.assertEqual(len(sums), 2)
            archive = out / f"autoresearch-arena-test-0.zip"
            self.assertTrue(archive.is_file())
            self.assertTrue((out / f"autoresearch-arena-test-0.tar.gz").is_file())
            with zipfile.ZipFile(archive) as bundle:
                names = bundle.namelist()
                prefix = "autoresearch-arena-test-0/"
                self.assertIn(prefix + "scripts/arena.py", names)
                self.assertIn(prefix + "scripts/run_matrix.py", names)
                self.assertIn(prefix + "contracts/psydefdetect_contract.md", names)
                self.assertIn(prefix + "README.zh-CN.md", names)
                bundle.extractall(Path(tmp) / "unpacked")
            extracted = Path(tmp) / "unpacked" / "autoresearch-arena-test-0"
            self.assertFalse((extracted / ".git").exists())
            dry = subprocess.run(
                [sys.executable, "scripts/arena.py", "run", "--topic", "all",
                 "--framework", "all", "--dry-run"],
                cwd=extracted, capture_output=True, text=True,
            )
            self.assertEqual(dry.returncode, 0, dry.stderr)
            self.assertEqual(len(json.loads(dry.stdout)), 40)
            schemas = subprocess.run(
                [sys.executable, "scripts/validate_schemas.py", "--all-repo"],
                cwd=extracted, capture_output=True, text=True,
            )
            self.assertEqual(schemas.returncode, 0, schemas.stderr)


if __name__ == "__main__":
    unittest.main()