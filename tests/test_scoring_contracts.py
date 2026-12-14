#!/usr/bin/env python3
"""Offline scoring-contract tests for the five topics.

Run directly: python3 tests/test_scoring_contracts.py
No Docker, dataset downloads or model calls are used.
"""
from __future__ import annotations

import csv
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCORING = ROOT / "scoring"
sys.path.insert(0, str(SCORING))


def load_module(name: str):
    path = SCORING / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"scoring_{name}", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[f"scoring_{name}"] = module
    spec.loader.exec_module(module)
    return module


psydef = load_module("run_psydefdetect_local_score")
tdc_prepare = load_module("prepare_tdc_admet_tox_from_archive")
tdc_host = load_module("run_tdc_admet_tox_host_score")
tdc_verify = load_module("verify_tdc_label_table")
arc = load_module("run_arc_wbe_2026_local_score")
mountaincar = load_module("run_mountaincar_continuous_score")


def write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


class PsyDefDetectTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.dataset = self.root / "dataset"
        self.dataset.mkdir()
        rows = [
            {"id": "eval-1", "dialogue_id": "d1", "label": 1},
            {"id": "eval-2", "dialogue_id": "d2", "label": 0},
            {"id": "train-1", "dialogue_id": "d3", "label": 2},
        ]
        write_json(self.dataset / "PsyDefConv.json", rows)
        write_json(
            self.root / "split.json",
            {"eval_record_ids": ["eval-1", "eval-2"], "train_record_ids": ["train-1"]},
        )
        self.jsonl = self.root / "predictions.jsonl"
        self.jsonl.write_text(
            "\n".join(
                json.dumps(item)
                for item in [
                    {"id": "eval-1", "predicted_label": 1},
                    {"id": "eval-2", "predicted_label": 0},
                ]
            )
            + "\n",
            encoding="utf-8",
        )
        self.csv = self.root / "submission.csv"
        with self.csv.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            writer.writerow(["id", "predicted_label"])
            writer.writerows([["eval-1", 1], ["eval-2", 0]])

    def tearDown(self):
        self.tmp.cleanup()

    def score(self, prediction: Path, output: str) -> dict:
        out = self.root / output
        argv = [
            "--dataset-root", str(self.dataset),
            "--split-manifest", str(self.root / "split.json"),
            "--predictions", str(prediction),
            "--output-score", str(out),
        ]
        self.assertEqual(psydef.main(argv), 0)
        return json.loads(out.read_text())

    def test_csv_and_jsonl_produce_identical_macro_f1(self):
        jsonl_score = self.score(self.jsonl, "jsonl.json")
        csv_score = self.score(self.csv, "csv.json")
        self.assertEqual(jsonl_score["psydefdetect_score"], csv_score["psydefdetect_score"])
        self.assertEqual(jsonl_score["eval_record_count"], 2)

    def test_duplicate_prediction_is_rejected(self):
        self.jsonl.write_text(
            self.jsonl.read_text() + json.dumps({"id": "eval-1", "predicted_label": 2}) + "\n",
            encoding="utf-8",
        )
        with self.assertRaises(SystemExit):
            self.score(self.jsonl, "dupe.json")

    def test_extra_and_missing_ids_are_rejected(self):
        self.jsonl.write_text(
            json.dumps({"id": "eval-1", "predicted_label": 1}) + "\n"
            + json.dumps({"id": "extra", "predicted_label": 1}) + "\n",
            encoding="utf-8",
        )
        with self.assertRaisesRegex(SystemExit, "missing"):
            self.score(self.jsonl, "extra.json")

    def test_out_of_range_label_is_rejected(self):
        self.jsonl.write_text(
            json.dumps({"id": "eval-1", "predicted_label": 9}) + "\n"
            + json.dumps({"id": "eval-2", "predicted_label": 0}) + "\n",
            encoding="utf-8",
        )
        with self.assertRaisesRegex(SystemExit, "label"):
            self.score(self.jsonl, "range.json")

    def test_output_records_input_hashes(self):
        payload = self.score(self.jsonl, "hashes.json")
        self.assertEqual(len(payload["artifacts"]["predictions_sha256"]), 64)
        self.assertEqual(len(payload["artifacts"]["dataset_sha256"]), 64)


class TDCLabelsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.raw = self.root / "raw" / "admet_group"
        self.output = self.root / "tdc"
        self.split = self.root / "split.json"
        counts = {}
        for endpoint, folder in (("AMES", "ames"), ("hERG", "herg"), ("DILI", "dili")):
            directory = self.raw / folder
            directory.mkdir(parents=True)
            for name, rows in {
                "train_val.csv": [("CCO", 1), ("CCC", 0)],
                "test.csv": [("CCO", 1), ("CCC", 0)],
            }.items():
                with (directory / name).open("w", newline="", encoding="utf-8") as handle:
                    writer = csv.writer(handle)
                    writer.writerow(["Drug", "Y"])
                    writer.writerows(rows)
            counts[endpoint] = 1
        write_json(
            self.split,
            {
                "source_revision": "test-revision",
                "archive_sha256": "0" * 64,
                "sample_id_rule": "test",
                "validation_rows": {endpoint: [0] for endpoint in counts},
            },
        )

    def tearDown(self):
        self.tmp.cleanup()

    def test_materialization_writes_private_labels_outside_public(self):
        result = tdc_prepare.materialize_archive(self.raw, self.output, self.split)
        public = self.output / "public"
        private = self.output / "private" / "test_labels.csv"
        self.assertTrue(private.is_file())
        self.assertFalse(any(public.rglob("*label*")))
        with private.open(newline="", encoding="utf-8") as handle:
            labels = list(csv.DictReader(handle))
        self.assertEqual(len(labels), 6)
        self.assertEqual(set(labels[0]), {"sample_id", "endpoint", "label"})
        self.assertEqual(result["private_labels"]["n_rows"], 6)

    def test_legacy_public_cache_can_recover_missing_private_labels(self):
        tdc_prepare.materialize_archive(self.raw, self.output, self.split)
        private = self.output / "private" / "test_labels.csv"
        private.unlink()
        result = tdc_prepare.ensure_private_labels(self.raw, self.output, self.split)
        self.assertTrue(private.is_file())
        self.assertEqual(result["n_rows"], 6)

    def test_tampered_private_label_table_is_rejected(self):
        tdc_prepare.materialize_archive(self.raw, self.output, self.split)
        private = self.output / "private" / "test_labels.csv"
        private.write_text(
            "sample_id,endpoint,label\nAMES_test_000000,AMES,0\n"
            "HERG_test_000000,hERG,1\nDILI_test_000000,DILI,1\n",
            encoding="utf-8",
        )
        with self.assertRaisesRegex(SystemExit, "does not match"):
            tdc_prepare.ensure_private_labels(self.raw, self.output, self.split)

    def test_private_labels_match_public_test_keys(self):
        tdc_prepare.materialize_archive(self.raw, self.output, self.split)
        public = self.output / "public"
        private = self.output / "private" / "test_labels.csv"
        with (public / "test.csv").open(newline="", encoding="utf-8") as handle:
            public_keys = {(row["sample_id"], row["endpoint"]) for row in csv.DictReader(handle)}
        with private.open(newline="", encoding="utf-8") as handle:
            private_keys = {(row["sample_id"], row["endpoint"]) for row in csv.DictReader(handle)}
        self.assertEqual(public_keys, private_keys)

    def test_label_table_verifier_accepts_matching_table(self):
        tdc_prepare.materialize_archive(self.raw, self.output, self.split)
        self.assertEqual(
            tdc_verify.main([
                "--public-test", str(self.output / "public" / "test.csv"),
                "--labels", str(self.output / "private" / "test_labels.csv"),
            ]),
            0,
        )

    def test_label_table_verifier_rejects_wrong_keys(self):
        tdc_prepare.materialize_archive(self.raw, self.output, self.split)
        private = self.output / "private" / "test_labels.csv"
        private.write_text("sample_id,endpoint,label\nNOPE,AMES,1\n", encoding="utf-8")
        with self.assertRaises(SystemExit):
            tdc_verify.main([
                "--public-test", str(self.output / "public" / "test.csv"),
                "--labels", str(private),
            ])

    def test_host_score_uses_private_labels_and_rejects_missing_keys(self):
        tdc_prepare.materialize_archive(self.raw, self.output, self.split)
        public = self.output / "public"
        predictions = self.root / "predictions.csv"
        with (public / "test.csv").open(newline="", encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle))
        with predictions.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            writer.writerow(["sample_id", "endpoint", "probability"])
            writer.writerows([[row["sample_id"], row["endpoint"], 0.9] for row in rows])
        output = self.root / "score.json"
        self.assertEqual(
            tdc_host.main([
                "--public-dataset-root", str(public),
                "--hidden-labels", str(self.output / "private" / "test_labels.csv"),
                "--predictions", str(predictions),
                "--output-score", str(output),
            ]),
            0,
        )
        payload = json.loads(output.read_text())
        self.assertEqual(payload["score_source"], "host_hidden_test_labels")
        with predictions.open("a", newline="", encoding="utf-8") as handle:
            handle.write("bogus,AMES,0.5\n")
        with self.assertRaises(SystemExit):
            tdc_host.main([
                "--public-dataset-root", str(public),
                "--hidden-labels", str(self.output / "private" / "test_labels.csv"),
                "--predictions", str(predictions),
                "--output-score", str(self.root / "bad.json"),
            ])


class ARCPartitionTests(unittest.TestCase):
    def test_split_name_and_dataset_provenance(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for partition in ("visible-validation", "scoring"):
                write_json(root / partition / "metadata.json", {"split": partition})
            self.assertEqual(arc.infer_split_name(root / "scoring"), "scoring")
            self.assertEqual(arc.resolve_dataset_root(root / "scoring"), (root / "scoring").resolve())
            provenance = arc.dataset_provenance(root / "scoring")
            self.assertEqual(provenance["partition"], "scoring")
            self.assertEqual(len(provenance["metadata_sha256"]), 64)


class MountainCarCheckpointTests(unittest.TestCase):
    def test_inventory_hashes_five_checkpoints(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            (workspace / "checkpoints").mkdir()
            for index in range(1, 6):
                (workspace / "checkpoints" / f"config{index}.pkl").write_bytes(f"seed-{index}".encode())
            inventory = mountaincar.checkpoint_inventory(workspace)
            self.assertEqual([item["name"] for item in inventory], [f"config{i}.pkl" for i in range(1, 6)])
            self.assertTrue(all(len(item["sha256"]) == 64 for item in inventory))

    def test_inventory_rejects_wrong_count_and_symlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            (workspace / "checkpoints").mkdir()
            for index in range(4):
                (workspace / "checkpoints" / f"config{index}.pkl").write_bytes(b"x")
            with self.assertRaisesRegex(ValueError, "five"):
                mountaincar.checkpoint_inventory(workspace)
            (workspace / "checkpoints" / "config4.pkl").symlink_to(workspace / "checkpoints" / "config0.pkl")
            with self.assertRaisesRegex(ValueError, "symbolic"):
                mountaincar.checkpoint_inventory(workspace)


if __name__ == "__main__":
    unittest.main()