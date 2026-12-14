#!/usr/bin/env python3
"""从官方归档重建 TDC-ADMET-Tox 的 public 数据集与主机私有标签表，**不需要 pytdc**。

为什么需要这个脚本
------------------
`SOURCE.md` 记录的划分协议是 `pytdc=1.1.15` + `create_scaffold_split(seed=42)`，
复现它要装 pytdc + 指定版本的 RDKit/NumPy/Python —— 一条随时会崩的依赖链，
对本地运行者是过高的依赖成本。

本脚本改用**行号**重建：官方归档 `admet_group.zip` 已被 sha256 冻结
（`bd000524…`），因此 `train_val.csv` / `test.csv` 的行号是稳定唯一的键。
划分冻结在 `splits/tdc_admet_tox_split.canonical.json`。

`sample_id` 的生成规则（自 canonical 文件生成，重建结果**逐字节一致**）：

    {endpoint.upper()}_{tv|test}_{归档行号:06d}

注意 hERG 的 `endpoint` 列是 `hERG`，但 `sample_id` 前缀是 `HERG` —— 即
前缀一律取大写。用 `{ep}` 会得到 `hERG_tv_…`，与评分文件中的标识不一致，
predictions 会一行都匹配不到。

键的选择（踩过的坑）
--------------------
**不要用 Drug_ID 或 SMILES 当键。** hERG 的归档里有 21 行 `Drug_ID` 是空串
（其中 20 行在 train、1 行在 validation），另有 17 个重复 Drug_ID；SMILES 也有
同分子不同标签的情形。行号没有这些问题。

产物布局
--------
    <output-root>/public/train.csv            framework-visible, labelled
    <output-root>/public/validation.csv       framework-visible, labelled
    <output-root>/public/test.csv             framework-visible, NO labels
    <output-root>/public/dataset_manifest.json
    <output-root>/private/test_labels.csv     host-only: sample_id,endpoint,label
    <output-root>/private/dataset_manifest.json

`private/` 永远不在 `public/` 之内，也不得挂载进框架容器。
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
from pathlib import Path

ENDPOINTS = ("AMES", "hERG", "DILI")
# 归档目录名（小写）与 endpoint 名的映射
ARCHIVE_DIR = {"AMES": "ames", "hERG": "herg", "DILI": "dili"}
SPLIT_FILE = (
    Path(__file__).resolve().parents[1] / "splits" / "tdc_admet_tox_split.canonical.json"
)
PUBLIC_FILES = ("train.csv", "validation.csv", "test.csv")
PRIVATE_LABELS = "test_labels.csv"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Rebuild TDC-ADMET-Tox public CSVs and host-only labels from the official archive."
    )
    parser.add_argument(
        "--raw-root",
        type=Path,
        required=True,
        help="解压后的 admet_group 目录（内含 ames/ herg/ dili/）",
    )
    parser.add_argument("--output-root", type=Path, required=True)
    parser.add_argument("--split-file", type=Path, default=SPLIT_FILE)
    parser.add_argument(
        "--labels-only",
        action="store_true",
        help="public/ 已存在时只补齐或校验 private/test_labels.csv（用于旧缓存）",
    )
    parser.add_argument(
        "--verify-only",
        action="store_true",
        help="只校验已有 private/test_labels.csv 与归档一致，不写文件",
    )
    parser.add_argument(
        "--archive",
        type=Path,
        help="official admet_group.zip; when supplied its SHA-256 must match the frozen split",
    )
    return parser.parse_args(argv)


def verify_archive(path: Path, expected_sha256: str | None) -> None:
    if not expected_sha256:
        return
    if path.is_symlink() or not path.is_file():
        raise SystemExit(f"archive is missing or a symlink: {path}")
    actual = sha256_of(path)
    if actual != expected_sha256:
        raise SystemExit(
            f"archive SHA-256 mismatch: expected {expected_sha256}, got {actual} ({path})"
        )


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def require_columns(rows: list[dict[str, str]], path: Path, want: set[str]) -> None:
    if not rows:
        raise SystemExit(f"{path} is empty")
    missing = want - set(rows[0])
    if missing:
        raise SystemExit(f"{path} 缺少列: {', '.join(sorted(missing))}")


def load_split(split_file: Path) -> dict:
    payload = json.loads(split_file.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise SystemExit(f"split file is not an object: {split_file}")
    if not isinstance(payload.get("validation_rows"), dict):
        raise SystemExit(f"split file is missing validation_rows: {split_file}")
    return payload


def build_from_archive(raw_root: Path, split: dict) -> tuple[dict[str, list[list[object]]], dict, list[list[object]]]:
    """Return public rows by filename, per-endpoint counts, and private test labels."""
    raw_root = raw_root.resolve()
    validation_rows = split["validation_rows"]
    written: dict[str, list[list[object]]] = {}
    counts: dict[str, dict[str, int]] = {}
    hidden: list[list[object]] = []

    for endpoint in ENDPOINTS:
        arch_dir = raw_root / ARCHIVE_DIR[endpoint]
        train_val_path = arch_dir / "train_val.csv"
        test_path = arch_dir / "test.csv"
        if not train_val_path.is_file() or not test_path.is_file():
            raise SystemExit(f"归档缺少 {endpoint} 的文件: {arch_dir}")

        train_val = read_rows(train_val_path)
        test = read_rows(test_path)
        require_columns(train_val, train_val_path, {"Drug", "Y"})
        require_columns(test, test_path, {"Drug", "Y"})

        val_idx = set(validation_rows.get(endpoint, []))
        if not val_idx or max(val_idx) >= len(train_val):
            raise SystemExit(f"{endpoint} 的 validation_rows 越界或为空")

        prefix = endpoint.upper()  # hERG -> HERG
        rows_train, rows_val, rows_test = [], [], []
        for i, row in enumerate(train_val):
            sid = f"{prefix}_tv_{i:06d}"
            raw_label = row["Y"].strip()
            if raw_label not in {"0", "1", "0.0", "1.0"}:
                raise SystemExit(f"{endpoint} train/validation label must be 0 or 1: {raw_label!r}")
            label = int(float(raw_label))
            record = [sid, endpoint, row["Drug"], label]
            (rows_val if i in val_idx else rows_train).append(record)
        for i, row in enumerate(test):
            sid = f"{prefix}_test_{i:06d}"
            raw_label = row["Y"].strip()
            if raw_label not in {"0", "1", "0.0", "1.0"}:
                raise SystemExit(f"{endpoint} test label must be 0 or 1: {raw_label!r}")
            label = int(float(raw_label))
            # framework-visible test 不带标签；标签单独保留给本机评分器。
            rows_test.append([sid, endpoint, row["Drug"]])
            hidden.append([sid, endpoint, label])

        written.setdefault("train.csv", []).extend(rows_train)
        written.setdefault("validation.csv", []).extend(rows_val)
        written.setdefault("test.csv", []).extend(rows_test)
        counts[endpoint] = {
            "train": len(rows_train),
            "validation": len(rows_val),
            "test": len(rows_test),
        }

    for name in PUBLIC_FILES:
        if not written.get(name):
            raise SystemExit(f"{name} would have no rows")
    return written, counts, hidden


def write_csv_atomic(path: Path, header: list[str], rows: list[list[object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    with temporary.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(header)
        writer.writerows(rows)
    temporary.replace(path)


def write_private_labels(output_root: Path, hidden: list[list[object]], split: dict,
                         split_file: Path) -> dict:
    private = output_root / "private"
    private.mkdir(parents=True, exist_ok=True)
    path = private / PRIVATE_LABELS
    write_csv_atomic(path, ["sample_id", "endpoint", "label"], hidden)
    manifest = {
        "task_id": "tdc_admet_tox",
        "visibility": "host_only",
        "file": path.name,
        "n_rows": len(hidden),
        "sha256": sha256_of(path),
        "split_file": split_file.name,
        "split_file_sha256": sha256_of(split_file),
        "archive_sha256": split.get("archive_sha256"),
        "sample_id_rule": split.get("sample_id_rule"),
    }
    (private / "dataset_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return manifest


def public_manifest(written: dict, counts: dict, split: dict, split_file: Path,
                    public: Path) -> dict:
    return {
        "task_id": "tdc_admet_tox",
        "source": "TDC ADMET Group / Tox normalized export",
        "source_revision": split["source_revision"],
        "archive_sha256": split["archive_sha256"],
        "normalized_source_manifest": {
            "sha256": split["archive_sha256"],
            "source_revision": split["source_revision"],
        },
        "split_file": split_file.name,
        "split_file_sha256": sha256_of(split_file),
        "sample_id_rule": split["sample_id_rule"],
        "counts": counts,
        "files": {
            name: {
                "sha256": sha256_of(public / name),
                "n_rows": sum(counts[e][name.split(".")[0]] for e in ENDPOINTS),
            }
            for name in PUBLIC_FILES
        },
        "labels": {
            "public": ["train.csv", "validation.csv"],
            "test_labels": "kept outside public/test.csv in private/test_labels.csv for host-side scoring",
        },
    }


def materialize_archive(raw_root: Path, output_root: Path, split_file: Path,
                        archive_path: Path | None = None) -> dict:
    output_root = Path(output_root).resolve()
    split = load_split(Path(split_file))
    if archive_path is not None:
        verify_archive(Path(archive_path), split.get("archive_sha256"))
    public = output_root / "public"
    if public.exists():
        raise SystemExit(f"refusing to overwrite an existing dataset: {public}")

    written, counts, hidden = build_from_archive(Path(raw_root), split)
    public.mkdir(parents=True)
    for name in PUBLIC_FILES:
        header = ["sample_id", "endpoint", "smiles", "label"] if name != "test.csv" else [
            "sample_id", "endpoint", "smiles"
        ]
        write_csv_atomic(public / name, header, written[name])
    manifest = public_manifest(written, counts, split, Path(split_file), public)
    (public / "dataset_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    private = write_private_labels(output_root, hidden, split, Path(split_file))
    return {
        "output_root": str(public),
        "private_root": str(output_root / "private"),
        "counts": counts,
        "manifest": str(public / "dataset_manifest.json"),
        "private_labels": private,
    }


def ensure_private_labels(raw_root: Path, output_root: Path, split_file: Path,
                          archive_path: Path | None = None,
                          verify_only: bool = False) -> dict:
    """Recover or verify host-only labels for a legacy public cache."""
    output_root = Path(output_root).resolve()
    public = output_root / "public"
    if not (public / "test.csv").is_file():
        raise SystemExit(f"public dataset is missing: {public / 'test.csv'}")
    split = load_split(Path(split_file))
    if archive_path is not None:
        verify_archive(Path(archive_path), split.get("archive_sha256"))
    with (public / "test.csv").open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames != ["sample_id", "endpoint", "smiles"]:
            raise SystemExit(
                "public/test.csv must not contain labels or extra columns: "
                f"got {reader.fieldnames}"
            )
        public_keys = {(row["sample_id"], row["endpoint"]) for row in reader}
    _written, _counts, hidden = build_from_archive(Path(raw_root), split)
    private_keys = {(row[0], row[1]) for row in hidden}
    if public_keys != private_keys:
        raise SystemExit(
            "archive/public test keys disagree: "
            f"missing_in_archive={len(public_keys - private_keys)}, "
            f"extra_in_archive={len(private_keys - public_keys)}"
        )
    private = output_root / "private" / PRIVATE_LABELS
    if private.is_file() and not private.is_symlink():
        with private.open(newline="", encoding="utf-8") as handle:
            existing = list(csv.DictReader(handle))
        expected = [
            {"sample_id": str(row[0]), "endpoint": str(row[1]), "label": str(row[2])}
            for row in hidden
        ]
        if existing != expected:
            raise SystemExit(
                f"existing private label table does not match the frozen archive: {private}"
            )
    if verify_only:
        return {
            "file": str(private), "n_rows": len(hidden),
            "sha256": sha256_of(private) if private.is_file() else None,
            "verified": True,
        }
    return write_private_labels(output_root, hidden, split, Path(split_file))


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.labels_only:
        result = ensure_private_labels(
            args.raw_root, args.output_root, args.split_file,
            archive_path=args.archive, verify_only=args.verify_only,
        )
        print(json.dumps({"private_labels": result}, ensure_ascii=False))
        return 0
    result = materialize_archive(
        args.raw_root, args.output_root, args.split_file, archive_path=args.archive
    )
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())