#!/usr/bin/env python3
"""Promote AutoResearchClaw ``deliverables/`` into the Arena workspace root.

This is the Python port of the prior ``lib_autoresearchclaw_handoff.sh``. The
framework writes contract files under an explicit artifact root; the runner and
host scorer only read root-level files. The handoff copies only non-empty
regular files, refuses symlinks and paths outside the workspace, and never
creates a score: the host scorer owns ``score.json``.
"""
from __future__ import annotations

import shutil
from pathlib import Path

PREDICTION_CANDIDATES = {
    "psydefdetect": ("predictions.jsonl", "submission.csv"),
    "tdc_admet_tox": ("predictions.csv", "submission.csv"),
    "arc_wbe_2026": ("submission.json",),
}

TOPIC_FILES = {
    "psydefdetect": {
        "required": ("experiment_trace.json", "final_report.md"),
        "optional": (),
    },
    "arc_wbe_2026": {
        "required": ("experiment_trace.json", "final_report.md"),
        "optional": ("research_idea.json", "estimator.py", "submission.json"),
    },
    "tdc_admet_tox": {
        "required": ("experiment_trace.json", "final_report.md"),
        "optional": ("research_idea.json", "predictions.csv", "submission.csv"),
    },
    "babylm": {
        "required": ("research_idea.json", "experiment_trace.json", "final_report.md"),
        "optional": (),
    },
    "mountaincar_continuous": {
        "required": ("research_idea.json", "experiment_trace.json", "final_report.md"),
        "optional": (),
    },
}

DIRECTORY_FILES = {
    "mountaincar_continuous": ("checkpoints",),
}


class HandoffError(RuntimeError):
    """The native framework did not produce promotable root artifacts."""


def _regular_nonempty(path: Path) -> bool:
    return path.is_file() and not path.is_symlink() and path.stat().st_size > 0


def _resolve_roots(workspace: Path, artifact_root: Path) -> tuple[Path, Path]:
    workspace = Path(workspace).resolve()
    raw_artifact_root = Path(artifact_root)
    if not raw_artifact_root.is_absolute():
        raise HandoffError("artifact root must be an explicit absolute path")
    if raw_artifact_root.is_symlink():
        raise HandoffError("artifact root must not be a symlink")
    resolved = raw_artifact_root.resolve()
    if not resolved.is_dir():
        raise HandoffError(f"artifact root is missing: {resolved}")
    if not resolved.is_relative_to(workspace):
        raise HandoffError("artifact root is outside the workspace")
    return workspace, resolved


def _assert_no_symlinks(root: Path) -> None:
    if root.is_symlink():
        raise HandoffError(f"deliverables path is a symlink: {root}")
    for path in root.rglob("*"):
        if path.is_symlink():
            raise HandoffError(f"artifact root contains a symlink: {path}")


def _promote_file(
    deliverables: Path,
    workspace: Path,
    destination_name: str,
    sources: tuple[str, ...],
) -> bool:
    for source_name in sources:
        source = deliverables / source_name
        if _regular_nonempty(source):
            destination = workspace / destination_name
            if destination.is_symlink():
                raise HandoffError(f"workspace destination is a symlink: {destination}")
            shutil.copy2(source, destination)
            return True
    destination = workspace / destination_name
    if _regular_nonempty(destination):
        return True
    return False


def _promote_directory(deliverables: Path, workspace: Path, name: str) -> bool:
    source = deliverables / name
    destination = workspace / name
    if source.is_dir() and not source.is_symlink():
        if any(path.is_symlink() for path in source.rglob("*")):
            raise HandoffError(f"required directory contains symlinks: {source}")
        if not any(path.is_file() for path in source.rglob("*")):
            raise HandoffError(f"required directory is empty: {source}")
        if destination.exists():
            if destination.is_symlink() or not destination.is_dir():
                raise HandoffError(f"workspace destination is not a directory: {destination}")
            shutil.rmtree(destination)
        shutil.copytree(source, destination)
        return True
    if destination.is_dir() and not destination.is_symlink():
        return True
    return False


def promote(topic: str, workspace: Path, artifact_root: Path) -> dict:
    """Copy contract files from ``artifact_root/deliverables`` to the workspace.

    ``topic`` is the Arena topic id. ``artifact_root`` must be an absolute path
    inside ``workspace``. The function is idempotent: an already present,
    non-empty root file is accepted when the deliverables copy is absent.
    """
    if topic not in TOPIC_FILES:
        raise HandoffError(f"unsupported AutoResearchClaw topic: {topic}")
    workspace, artifact_root = _resolve_roots(Path(workspace), Path(artifact_root))
    deliverables = artifact_root / "deliverables"
    if not deliverables.is_dir() or deliverables.is_symlink():
        raise HandoffError(f"missing deliverables directory: {deliverables}")
    _assert_no_symlinks(artifact_root)

    if (workspace / "score.json").exists():
        root_score = workspace / "score.json"
        if topic == "psydefdetect":
            if not _regular_nonempty(root_score):
                raise HandoffError("framework score.json is empty or not a regular file")
            destination = artifact_root / "framework_score.json"
            shutil.move(str(root_score), str(destination))
        else:
            raise HandoffError(
                "root score.json is host-only and must not exist before host scoring"
            )

    promoted: list[str] = []
    warnings: list[str] = []
    spec = TOPIC_FILES[topic]

    prediction = PREDICTION_CANDIDATES.get(topic)
    if prediction:
        if _promote_file(deliverables, workspace, prediction[0], prediction):
            promoted.append(prediction[0])
        else:
            warnings.append("no prediction artifact found in deliverables or workspace root")

    for name in spec["optional"]:
        if _promote_file(deliverables, workspace, name, (name,)):
            promoted.append(name)

    for name in spec["required"]:
        if not _promote_file(deliverables, workspace, name, (name,)):
            raise HandoffError(f"missing required native artifact: {name}")
        promoted.append(name)

    for name in DIRECTORY_FILES.get(topic, ()):
        if _promote_directory(deliverables, workspace, name):
            promoted.append(name + "/")
        else:
            warnings.append(f"optional directory not found: {name}")

    if topic == "psydefdetect":
        idea = workspace / "research_idea.json"
        if not _regular_nonempty(idea):
            raise HandoffError(
                "missing required native artifact: research_idea.json "
                "(Stage 8 must write it before the first experiment)"
            )

    return {
        "topic": topic,
        "artifact_root": str(artifact_root),
        "workspace": str(workspace),
        "promoted": sorted(set(promoted)),
        "warnings": warnings,
    }