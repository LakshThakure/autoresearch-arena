#!/usr/bin/env python3
"""Community preflight CLI tests: no provider calls, no secret leakage."""
from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import preflight  # noqa: E402

SECRET = "preflight-cli-dummy-key-not-a-secret"


class PreflightCliTests(unittest.TestCase):
    def _run(self, argv: list[str]) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = preflight.main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_all_routes_json_has_40_rows_and_no_secret(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = Path(tmp) / ".env"
            env.write_text(
                "OPENAI_BASE_URL=https://example.test/v1\n"
                f"OPENAI_API_KEY={SECRET}\n"
                "OPENAI_MODEL=test-model\n",
                encoding="utf-8",
            )
            data = Path(tmp) / "data"
            data.mkdir()
            code, out, err = self._run([
                "--topic", "all", "--framework", "all",
                "--env-file", str(env), "--data-dir", str(data), "--json",
            ])
            self.assertIn(code, {0, 1})
            rows = json.loads(out)
            self.assertEqual(len(rows), 40)
            self.assertNotIn(SECRET, out)
            self.assertNotIn(SECRET, err)
            self.assertTrue(all("status" in row for row in rows))

    def test_missing_credentials_is_reported_as_blocked(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch.dict(os.environ, {}, clear=True):
                code, out, err = self._run([
                    "--topic", "psydefdetect", "--framework", "autoresearchclaw",
                    "--data-dir", tmp, "--json",
                ])
            self.assertEqual(code, 1)
            rows = json.loads(out)
            self.assertEqual(rows[0]["status"], "blocked")
            codes = {reason["code"] for reason in rows[0]["reasons"]}
            self.assertIn("missing_credentials", codes)

    def test_unknown_framework_is_usage_error(self):
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as raised:
                preflight.main(["--framework", "not-a-framework"])
        self.assertEqual(raised.exception.code, 2)

    def test_missing_env_file_is_usage_error(self):
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as raised:
                preflight.main([
                    "--topic", "psydefdetect", "--framework", "autoresearchclaw",
                    "--env-file", "/nonexistent/arena.env",
                ])
        self.assertEqual(raised.exception.code, 2)


if __name__ == "__main__":
    unittest.main()