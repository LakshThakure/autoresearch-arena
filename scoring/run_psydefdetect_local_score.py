#!/usr/bin/env python3
from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_dataset(path: Path) -> list[dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise SystemExit(f"dataset is not a list: {path}")
    rows: list[dict] = []
    for item in data:
        if not isinstance(item, dict):
            continue
        if not isinstance(item.get("id"), str) or not isinstance(item.get("dialogue_id"), str):
            continue
        if not isinstance(item.get("label"), int):
            continue
        rows.append(item)
    if not rows:
        raise SystemExit(f"dataset has no usable rows: {path}")
    return rows


def load_split_manifest(path: Path) -> dict:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise SystemExit(f"split manifest is not an object: {path}")
    return payload


def _validate_label(value: object, *, where: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 8:
        raise SystemExit(f"invalid predicted label at {where}: expected an integer 0-8, got {value!r}")
    return value


def load_predictions(path: Path) -> dict[str, int]:
    if path.suffix.lower() == ".jsonl":
        predictions: dict[str, int] = {}
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip():
                continue
            try:
                payload = json.loads(line)
            except json.JSONDecodeError as exc:
                raise SystemExit(f"invalid JSONL prediction at line {number}: {exc}") from exc
            if not isinstance(payload, dict):
                raise SystemExit(f"prediction at line {number} is not an object")
            item_id = payload.get("id")
            label = _validate_label(
                payload.get("predicted_label", payload.get("label")), where=f"line {number}"
            )
            if not isinstance(item_id, str) or not item_id.strip():
                raise SystemExit(f"prediction at line {number} has no string id")
            if item_id in predictions:
                raise SystemExit(f"duplicate prediction id in {path}: {item_id}")
            predictions[item_id] = label
        if not predictions:
            raise SystemExit(f"prediction artifact has no usable rows: {path}")
        return predictions

    if path.suffix.lower() == ".csv":
        predictions = {}
        with path.open("r", encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            fields = set(reader.fieldnames or ())
            if "id" not in fields or not fields.intersection({"predicted_label", "label"}):
                raise SystemExit(
                    f"invalid CSV prediction header for {path}: need id and predicted_label"
                )
            for number, row in enumerate(reader, 2):
                item_id = row.get("id")
                raw = row.get("predicted_label") or row.get("label")
                if not isinstance(item_id, str) or not item_id.strip():
                    raise SystemExit(f"prediction at {path} row {number} has no string id")
                try:
                    label = int(str(raw))
                except (TypeError, ValueError) as exc:
                    raise SystemExit(
                        f"invalid predicted label at {path} row {number}: {raw!r}"
                    ) from exc
                _validate_label(label, where=f"{path} row {number}")
                if item_id in predictions:
                    raise SystemExit(f"duplicate prediction id in {path}: {item_id}")
                predictions[item_id] = label
        if not predictions:
            raise SystemExit(f"prediction artifact has no usable rows: {path}")
        return predictions

    raise SystemExit(f"unsupported prediction artifact: {path}")


def macro_f1(gold: list[int], pred: list[int], labels: list[int]) -> float:
    f1_values: list[float] = []
    for label in labels:
        tp = sum(1 for g, p in zip(gold, pred) if g == label and p == label)
        fp = sum(1 for g, p in zip(gold, pred) if g != label and p == label)
        fn = sum(1 for g, p in zip(gold, pred) if g == label and p != label)
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / (tp + fn) if tp + fn else 0.0
        if precision + recall == 0:
            f1_values.append(0.0)
        else:
            f1_values.append(2 * precision * recall / (precision + recall))
    return sum(f1_values) / len(f1_values)


def accuracy(gold: list[int], pred: list[int]) -> float:
    return sum(1 for g, p in zip(gold, pred) if g == p) / len(gold)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Score PsyDefDetect predictions with the standardized split.")
    parser.add_argument("--dataset-root", required=True)
    parser.add_argument("--split-manifest",
                        default=str(Path(__file__).resolve().parents[1] / "splits" / "psydefdetect_split.canonical.json"),
                        help="canonical split file (defaults to the repository copy; "
                             "sha256 published in docs/rules.md §3.3)")
    parser.add_argument("--predictions", required=True)
    parser.add_argument("--output-score", required=True)
    args = parser.parse_args(argv)

    dataset_root = Path(args.dataset_root).resolve()
    split_manifest = Path(args.split_manifest).resolve()
    prediction_path = Path(args.predictions).resolve()
    output_score = Path(args.output_score).resolve()

    rows = load_dataset(dataset_root / "PsyDefConv.json")
    split = load_split_manifest(split_manifest)
    eval_ids = split.get("eval_record_ids")
    if not isinstance(eval_ids, list) or not all(isinstance(item, str) for item in eval_ids):
        raise SystemExit("split manifest missing eval_record_ids")
    eval_id_set = set(eval_ids)

    predictions = load_predictions(prediction_path)
    gold_rows = [row for row in rows if row["id"] in eval_id_set]
    if len(gold_rows) != len(eval_id_set):
        raise SystemExit("dataset/split mismatch: some eval ids are missing from dataset")

    missing = sorted(eval_id_set - set(predictions))
    if missing:
        raise SystemExit(f"prediction artifact is missing {len(missing)} eval ids")
    extra = sorted(set(predictions) - eval_id_set)
    if extra:
        raise SystemExit(f"prediction artifact has {len(extra)} ids outside the eval split")

    gold = [row["label"] for row in gold_rows]
    pred = [predictions[row["id"]] for row in gold_rows]
    macro_f1_all = macro_f1(gold, pred, list(range(9)))
    macro_f1_positive = macro_f1(gold, pred, list(range(1, 9)))

    payload = {
        "psydefdetect_score": macro_f1_positive,
        "score_key": "psydefdetect_score",
        "official_metric_implemented": "macro-F1 over labels 1-8, excluding label 0",
        "macro_f1_positive_1_8": macro_f1_positive,
        "macro_f1_all_0_8": macro_f1_all,
        "accuracy": accuracy(gold, pred),
        "eval_record_count": len(gold_rows),
        "prediction_artifact": str(prediction_path),
        "split_manifest": str(split_manifest),
        "artifacts": {
            "dataset_sha256": sha256_file(dataset_root / "PsyDefConv.json"),
            "split_sha256": sha256_file(split_manifest),
            "predictions_sha256": sha256_file(prediction_path),
        },
    }
    output_score.parent.mkdir(parents=True, exist_ok=True)
    output_score.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
