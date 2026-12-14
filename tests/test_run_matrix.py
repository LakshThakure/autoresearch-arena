#!/usr/bin/env python3
"""Offline matrix scheduler tests: 140 conditions, mapping, resume and retries."""
from __future__ import annotations

import csv
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import run_matrix  # noqa: E402

LEADERBOARD = ROOT / "results" / "leaderboard.csv"


def fake_condition(index: int, *, topic: str | None = None) -> dict:
    return {
        "condition_id": f"cond-{index}",
        "topic": topic or f"topic-{index}",
        "framework": f"framework-{index}",
        "model": f"model-{index}",
        "display_model": f"Model-{index}",
        "framework_display": f"Framework-{index}",
        "adapter_commit": "a" * 40,
        "historical_score_present": False,
    }


class PlanTests(unittest.TestCase):
    def test_leaderboard_enumerates_exactly_140_unique_conditions(self):
        conditions = run_matrix.load_conditions()
        self.assertEqual(len(conditions), 140)
        triples = {(c["topic"], c["framework"], c["model"]) for c in conditions}
        self.assertEqual(len(triples), 140)
        self.assertEqual({c["topic"] for c in conditions}, {
            "arc_wbe_2026", "babylm", "mountaincar_continuous", "psydefdetect", "tdc_admet_tox",
        })
        self.assertEqual(len({c["framework"] for c in conditions}), 7)
        self.assertEqual(len({c["model"] for c in conditions}), 4)
        ids = [c["condition_id"] for c in conditions]
        self.assertEqual(len(ids), len(set(ids)))

    def test_display_names_map_to_builtin_ids(self):
        mapping = run_matrix.framework_id_map()
        self.assertEqual(mapping["Dr. Claw"], "dr-claw")
        self.assertEqual(mapping["AI-Researcher"], "ai-researcher")
        self.assertEqual(mapping["AI-Scientist-v2"], "ai-scientist-v2")
        self.assertEqual(mapping["AutoResearchClaw"], "autoresearchclaw")

    def test_plan_contains_no_historical_scores(self):
        plan = run_matrix.build_plan(run_matrix.load_conditions())
        serialized = json.dumps(plan)
        self.assertNotIn('"value":', serialized)
        self.assertNotIn("paper_best", serialized)
        self.assertEqual(plan["summary"]["conditions"], 140)

    def test_cli_dry_run_writes_plan_without_docker_or_api(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "plan.json"
            result = subprocess.run(
                [sys.executable, str(ROOT / "scripts" / "run_matrix.py"),
                 "--dry-run", "--out", str(out)],
                capture_output=True, text=True, cwd=ROOT,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            payload = json.loads(out.read_text())
            self.assertEqual(payload["summary"]["conditions"], 140)
            self.assertEqual(len(payload["conditions"]), 140)

    def test_cli_preflight_classifies_all_conditions_offline(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "preflight.json"
            env = {key: value for key, value in __import__("os").environ.items()
                   if key not in {"OPENAI_BASE_URL", "OPENAI_API_KEY", "OPENAI_MODEL"}}
            result = subprocess.run(
                [sys.executable, str(ROOT / "scripts" / "run_matrix.py"),
                 "--preflight", "--out", str(out)],
                capture_output=True, text=True, cwd=ROOT, env=env,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            payload = json.loads(out.read_text())
            self.assertEqual(payload["summary"]["conditions"], 140)
            self.assertEqual(payload["summary"]["fresh_runs_started"], 0)
            self.assertFalse(payload["summary"]["account_verified"])
            self.assertTrue(all(item["status"] in {"blocked", "unsupported", "needs_verification"}
                                for item in payload["conditions"]))


class MatrixSchedulerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.state = self.root / "state.json"
        self.conditions = [fake_condition(i) for i in range(7)]
        self.calls: list[str] = []
        self.executor = self.success_executor

    def tearDown(self):
        self.tmp.cleanup()

    def success_executor(self, condition, attempt_dir):
        self.calls.append(condition["condition_id"])
        attempt_dir.mkdir(parents=True, exist_ok=True)
        (attempt_dir / "result.json").write_text('{"ok":true}', encoding="utf-8")
        return {
            "status": "completed", "run_dir": str(attempt_dir),
            "scoring_state": "independent_score", "rank_eligible": True,
            "score": 0.5, "review_state": "not_requested", "reason": None,
        }

    def preflight(self, condition):
        index = int(condition["condition_id"].split("-")[1])
        if index == 3:
            return {"status": "blocked", "reasons": [{"code": "missing_credentials",
                                                     "message": "missing key", "blocking": True}]}
        if index == 4:
            return {"status": "unsupported", "reasons": [{"code": "unsupported_route",
                                                          "message": "no route", "blocking": True}]}
        return {"status": "ready", "reasons": []}

    def scheduler(self, executor=None, matrix_version="v1"):
        return run_matrix.Scheduler(
            self.conditions, state_path=self.state,
            executor=executor or self.executor,
            preflight_fn=self.preflight,
            matrix_version=matrix_version,
        )

    def run_first_round(self):
        def executor(condition, attempt_dir):
            index = int(condition["condition_id"].split("-")[1])
            self.calls.append(condition["condition_id"])
            attempt_dir.mkdir(parents=True, exist_ok=True)
            if index == 1:
                return {"status": "failed", "reason": "simulated failure",
                        "run_dir": str(attempt_dir)}
            if index == 5:
                return {"status": "score_failed", "reason": "scorer failed",
                        "run_dir": str(attempt_dir)}
            if index == 6:
                return {"status": "interrupted", "reason": "process interrupted",
                        "run_dir": str(attempt_dir)}
            if index == 2:
                return {"status": "completed", "scoring_state": "framework_self_reported",
                        "rank_eligible": False, "score": 12.0, "run_dir": str(attempt_dir)}
            return {"status": "completed", "scoring_state": "independent_score",
                    "rank_eligible": True, "score": 0.5, "run_dir": str(attempt_dir)}

        return self.scheduler(executor).run()

    def test_simulation_classifies_every_scenario_and_resume_is_idempotent(self):
        leaderboard_hash = hashlib.sha256(LEADERBOARD.read_bytes()).hexdigest()
        self.run_first_round()
        state = json.loads(self.state.read_text())
        statuses = {cid: row["status"] for cid, row in state["conditions"].items()}
        self.assertEqual(statuses["cond-0"], "succeeded")
        self.assertEqual(statuses["cond-1"], "failed")
        self.assertEqual(statuses["cond-2"], "self_reported")
        self.assertEqual(statuses["cond-3"], "blocked")
        self.assertEqual(statuses["cond-4"], "unsupported")
        self.assertEqual(statuses["cond-5"], "score_failed")
        self.assertEqual(statuses["cond-6"], "interrupted")
        self.assertEqual(self.calls.count("cond-3"), 0)
        self.assertEqual(self.calls.count("cond-4"), 0)
        first_attempts = {cid: [a["attempt_id"] for a in row["attempts"]]
                          for cid, row in state["conditions"].items()}

        self.calls.clear()
        self.scheduler(self.success_executor).run()
        self.assertEqual(self.calls, [], "terminal and failed conditions must not rerun by default")

        self.calls.clear()
        self.scheduler(self.success_executor).run(retry_failed=True)
        self.assertNotIn("cond-0", self.calls)
        self.assertNotIn("cond-2", self.calls)
        self.assertIn("cond-1", self.calls)
        self.assertIn("cond-5", self.calls)
        self.assertIn("cond-6", self.calls)
        self.assertNotIn("cond-3", self.calls)
        state = json.loads(self.state.read_text())
        for cid in ("cond-1", "cond-5", "cond-6"):
            attempts = state["conditions"][cid]["attempts"]
            self.assertEqual(len(attempts), 2)
            self.assertNotEqual(attempts[0]["attempt_id"], attempts[1]["attempt_id"])
            self.assertNotEqual(attempts[0]["run_dir"], attempts[1]["run_dir"])
        self.assertEqual(hashlib.sha256(LEADERBOARD.read_bytes()).hexdigest(), leaderboard_hash)

    def test_stale_running_attempt_becomes_interrupted(self):
        state = self.scheduler()._load_state()
        row = state["conditions"]["cond-0"]
        row["status"] = "running"
        row["attempts"] = [{
            "attempt_id": "old", "status": "running", "fingerprint": run_matrix.condition_fingerprint(
                self.conditions[0], "v1"),
            "run_dir": str(self.root / "old"), "started_at": "2026-01-01T00:00:00Z",
        }]
        self.scheduler()._save_state(state)
        one = run_matrix.Scheduler(
            [self.conditions[0]], state_path=self.state, executor=self.success_executor,
            preflight_fn=self.preflight, matrix_version="v1",
        )
        one._load_state()
        self.calls.clear()
        one.run()
        state = json.loads(self.state.read_text())
        self.assertEqual(state["conditions"]["cond-0"]["status"], "interrupted")
        self.assertEqual(self.calls, [])

    def test_version_change_invalidates_previous_success(self):
        self.scheduler(self.success_executor).run()
        self.calls.clear()
        self.scheduler(self.success_executor, matrix_version="v2").run()
        self.assertIn("cond-0", self.calls)

    def test_summary_and_csv_keep_conditions_and_attempts_separate(self):
        self.run_first_round()
        summary = self.scheduler().summary()
        self.assertEqual(summary["conditions"], 7)
        self.assertGreaterEqual(summary["attempts"], 5)
        self.assertIn("by_condition_status", summary)
        self.assertIn("by_attempt_status", summary)
        with tempfile.TemporaryDirectory() as tmp:
            csv_path = Path(tmp) / "matrix.csv"
            run_matrix.export_csv(self.scheduler(), csv_path)
            with csv_path.open(newline="", encoding="utf-8") as handle:
                rows = list(csv.DictReader(handle))
            self.assertEqual(len(rows), 7)
            self.assertIn("condition_id", rows[0])
            self.assertNotIn("total_score", rows[0])

    def test_second_scheduler_refuses_an_active_lock(self):
        first = self.scheduler()
        lock = first._acquire_lock(first.state_path)
        try:
            second = self.scheduler()
            with self.assertRaisesRegex(SystemExit, "another"):
                second.run()
        finally:
            run_matrix.Scheduler._release_lock(lock)


if __name__ == "__main__":
    unittest.main()