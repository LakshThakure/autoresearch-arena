#!/usr/bin/env python3
"""Build a deterministic release candidate from Git-tracked files.

The archive is not published. It is extracted to a temporary directory without
Git metadata and must pass `arena.py list`, the 35-route dry-run, and schema
validation before the manifest is written.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
import os
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXCLUDED_PREFIXES = (".git/", "dist/", "data/", "runs/", ".superpowers/", ".claude/", "__pycache__/")
REQUIRED = (
    "scripts/arena.py",
    "scripts/run_matrix.py",
    "scripts/preflight.py",
    "scripts/run_record.py",
    "scoring/run_psydefdetect_local_score.py",
    "scoring/run_tdc_admet_tox_host_score.py",
    "judge/orchestrator.py",
    "judge/prompts/judge_pq.md",
    "contracts/psydefdetect_contract.md",
    "splits/psydefdetect_split.canonical.json",
    "splits/tdc_admet_tox_split.canonical.json",
    "README.md",
    "README.zh-CN.md",
)


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def tracked_files(source: Path) -> list[str]:
    try:
        raw = subprocess.check_output(
            ["git", "-C", str(source), "ls-files", "-z"], stderr=subprocess.DEVNULL
        )
        names = [name for name in raw.decode("utf-8").split("\0") if name]
    except (OSError, subprocess.CalledProcessError):
        allowlist = source / "scripts" / "allowlist.txt"
        names = [line.strip() for line in allowlist.read_text(encoding="utf-8").splitlines()
                 if line.strip() and not line.startswith("#")]
    result = []
    for name in sorted(set(names)):
        if any(name.startswith(prefix) for prefix in EXCLUDED_PREFIXES):
            continue
        path = source / name
        if path.is_symlink() or not path.is_file():
            continue
        result.append(name)
    return result


def add_zip(archive: zipfile.ZipFile, source: Path, names: list[str], prefix: str) -> None:
    for name in names:
        info = zipfile.ZipInfo(f"{prefix}/{name}", date_time=(1980, 1, 1, 0, 0, 0))
        info.external_attr = 0o644 << 16
        info.compress_type = zipfile.ZIP_DEFLATED
        archive.writestr(info, (source / name).read_bytes())


def add_tar(archive: tarfile.TarFile, source: Path, names: list[str], prefix: str) -> None:
    for name in names:
        payload = (source / name).read_bytes()
        info = tarfile.TarInfo(f"{prefix}/{name}")
        info.size = len(payload)
        info.mtime = 0
        info.uid = info.gid = 0
        info.uname = info.gname = "root"
        info.mode = 0o644
        archive.addfile(info, io.BytesIO(payload))


def write_tar_gz(path: Path, source: Path, names: list[str], prefix: str) -> None:
    with path.open("wb") as raw:
        with gzip.GzipFile(fileobj=raw, mode="wb", mtime=0, filename="") as compressed:
            with tarfile.open(fileobj=compressed, mode="w") as archive:
                add_tar(archive, source, names, prefix)


def verify(extracted: Path) -> dict:
    python = sys.executable
    def run(*argv: str) -> subprocess.CompletedProcess:
        return subprocess.run([python, *argv], cwd=extracted, capture_output=True, text=True)
    listing = run("scripts/arena.py", "list")
    if listing.returncode != 0:
        raise SystemExit(f"release verification failed: arena.py list\n{listing.stderr}")
    dry = run("scripts/arena.py", "run", "--topic", "all", "--framework", "all", "--dry-run")
    if dry.returncode != 0:
        raise SystemExit(f"release verification failed: dry-run\n{dry.stderr}")
    routes = json.loads(dry.stdout)
    schemas = run("scripts/validate_schemas.py", "--all-repo")
    if schemas.returncode != 0:
        raise SystemExit(f"release verification failed: schemas\n{schemas.stdout}{schemas.stderr}")
    adapters = len(list((extracted / "adapters").glob("*/adapter.json")))
    contracts = len(list((extracted / "contracts").glob("*_contract.md")))
    prompts = len(list((extracted / "judge" / "prompts").glob("*.md")))
    return {
        "list": True,
        "dry_run_routes": len(routes),
        "schemas": True,
        "adapters": adapters,
        "contracts": contracts,
        "judge_prompts": prompts,
        "has_runner": (extracted / "scripts" / "arena.py").is_file(),
        "has_matrix": (extracted / "scripts" / "run_matrix.py").is_file(),
        "has_judge_prompts": prompts > 0,
        "has_bilingual_docs": (extracted / "README.zh-CN.md").is_file(),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, default=ROOT / "dist")
    parser.add_argument("--version", default="0.3.0-rc1")
    parser.add_argument("--source", type=Path, default=ROOT)
    args = parser.parse_args(argv)
    if not all(ch.isalnum() or ch in "._-" for ch in args.version):
        parser.error("version may only contain letters, digits, '.', '_' and '-'")
    source = args.source.resolve()
    missing = [name for name in REQUIRED if not (source / name).is_file()]
    if missing:
        raise SystemExit("release source is missing required files: " + ", ".join(missing))
    names = tracked_files(source)
    if not names:
        raise SystemExit("no tracked files found for the release")
    prefix = f"autoresearch-arena-{args.version}"
    out_dir = args.out_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    zip_path = out_dir / f"{prefix}.zip"
    tar_path = out_dir / f"{prefix}.tar.gz"
    with zipfile.ZipFile(zip_path, "w") as archive:
        add_zip(archive, source, names, prefix)
    write_tar_gz(tar_path, source, names, prefix)
    with tempfile.TemporaryDirectory(prefix="arena-release-verify-") as tmp:
        zip_root = Path(tmp) / "zip"
        tar_root = Path(tmp) / "tar"
        zip_root.mkdir()
        tar_root.mkdir()
        with zipfile.ZipFile(zip_path) as archive:
            archive.extractall(zip_root)
        with tarfile.open(tar_path, "r:gz") as archive:
            archive.extractall(tar_root)
        zip_verification = verify(zip_root / prefix)
        tar_verification = verify(tar_root / prefix)
    verification = {
        **zip_verification,
        "tar_dry_run_routes": tar_verification["dry_run_routes"],
        "tar_schemas": tar_verification["schemas"],
    }
    sums = [f"{sha256_file(path)}  {path.name}" for path in (zip_path, tar_path)]
    (out_dir / "SHA256SUMS").write_text("\n".join(sums) + "\n", encoding="utf-8")
    try:
        commit = subprocess.check_output(
            ["git", "-C", str(source), "rev-parse", "HEAD"], text=True, stderr=subprocess.DEVNULL
        ).strip()
    except (OSError, subprocess.CalledProcessError):
        commit = None
    manifest = {
        "version": args.version,
        "source_commit": commit,
        "built_at": now_iso(),
        "published": False,
        "file_count": len(names),
        "archives": {path.name: sha256_file(path) for path in (zip_path, tar_path)},
        "contents": verification,
        "verification": verification,
        "scope": "offline_candidate",
        "limitations": [
            "built and verified offline; no Docker image, dataset or model API was used",
            "a successful extraction dry-run is not an end-to-end research run",
            "publication and any paid validation require the project owner's authorization",
        ],
    }
    (out_dir / "release-manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())