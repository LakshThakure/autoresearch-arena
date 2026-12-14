#!/usr/bin/env python3
"""Verify the host-only TDC label table against the public test key set."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from pathlib import Path

ENDPOINTS = {"AMES", "hERG", "DILI"}
LABEL_FIELDS = ["sample_id", "endpoint", "label"]


def fail(message: str) -> None:
    raise SystemExit(message)


def read_csv(path: Path, fields: list[str]) -> list[dict[str, str]]:
    if path.is_symlink() or not path.is_file():
        fail(f"CSV file is missing or a symlink: {path}")
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames != fields:
            fail(f"invalid CSV header for {path}: expected {fields}, got {reader.fieldnames}")
        rows = list(reader)
    if not rows:
        fail(f"CSV file has no rows: {path}")
    return rows


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--public-test", required=True, type=Path)
    parser.add_argument("--labels", required=True, type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)

    public = args.public_test.resolve()
    labels_path = args.labels.resolve()
    if public == labels_path:
        fail("public test file and hidden labels must be separate files")
    if labels_path.is_relative_to(public.parent):
        fail("hidden labels must not live under the public dataset root")

    public_rows = read_csv(public, ["sample_id", "endpoint", "smiles"])
    public_keys: set[tuple[str, str]] = set()
    for number, row in enumerate(public_rows, 2):
        key = (row["sample_id"].strip(), row["endpoint"].strip())
        if not key[0] or key[1] not in ENDPOINTS:
            fail(f"invalid public test key at row {number}")
        if key in public_keys:
            fail(f"duplicate public test key at row {number}: {key}")
        public_keys.add(key)

    label_rows = read_csv(labels_path, LABEL_FIELDS)
    labels: dict[tuple[str, str], int] = {}
    for number, row in enumerate(label_rows, 2):
        key = (row["sample_id"].strip(), row["endpoint"].strip())
        if not key[0] or key[1] not in ENDPOINTS:
            fail(f"invalid hidden label key at row {number}")
        if key in labels:
            fail(f"duplicate hidden label key at row {number}: {key}")
        if row["label"] not in {"0", "1"}:
            fail(f"hidden label must be 0 or 1 at row {number}")
        labels[key] = int(row["label"])

    missing = public_keys - set(labels)
    extra = set(labels) - public_keys
    if missing or extra:
        fail(f"hidden labels do not match public keys: missing={len(missing)}, extra={len(extra)}")

    payload = {
        "status": "passed",
        "public_test": {"path": str(public), "sha256": sha256_file(public), "n_rows": len(public_keys)},
        "labels": {"path": str(labels_path), "sha256": sha256_file(labels_path), "n_rows": len(labels)},
        "endpoints": sorted(ENDPOINTS),
    }
    text = json.dumps(payload, ensure_ascii=True, indent=2) + "\n"
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8")
    print(text, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())