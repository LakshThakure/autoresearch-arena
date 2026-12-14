# Bounded multi-route checks — 2026-12-14

Scope: after the AutoResearchClaw `goal.md` patch, exercise a small number of
additional routes against the Bianxie endpoint with the configured service
model. Every attempt is bounded by a wall-clock monitor; this is not a batch,
not a ranked run, and not a paper reproduction.

## Route results

| route | result | evidence |
|---|---|---|
| AutoResearchClaw × ARC-WBE-2026 | Stage 01 completed; stopped while Stage 02 was starting | `stage-01/goal.md` is 1,793 bytes (SHA-256 `681e9bbc8391c7440e6b9b9365c0cc811d12eef95d23bd4e8ad9155abaed80ef`); manifest `execution.state=interrupted` with 8 artifact records |
| AutoResearchClaw × MountainCar-Continuous | blocked before the container | dataset setup failed on a broken `mountaincar_continuous` symlink; no model call |
| AutoResearchClaw × TDC-ADMET-Tox | blocked before the container | existing `tdc_admet_tox/public/dataset_manifest.json` is rejected by the cache check; no model call |
| EvoScientist × PsyDefDetect (prebuilt runtime smoke) | native process started and made model calls; no contract artifacts | 7 tool calls, 14 usage events, then a repeated `run_in_background` text stream; stopped after 7 minutes |

The ARC run also exercised the unreadable-artifact fix: its root-owned mode
`0600` `checkpoint.json` is recorded as `{"readable": false, "sha256": null,
"reason": "permission_denied"}` and the manifest still records `interrupted`.

## AutoResearchClaw × ARC-WBE-2026

The dataset cache check passed and the runner started the existing
`rceval-arena/autoresearchclaw:761c6f7419aeac59` image. The native log records:

```text
Stage 01/23 TOPIC_INIT — done (70.2s) → goal.md, hardware_profile.json
Stage 02/23 PROBLEM_DECOMPOSE — running...
```

The monitor stopped the runner after Stage 01 completed. The goal is
task-specific and non-empty; this confirms the patch is not PsyDefDetect-only.
No prediction, trace, score, or review exists.

## MountainCar-Continuous dataset blocker

`scripts/setup_datasets.sh` failed before any container started:

```text
[Errno 17] File exists:
.../researchclaweval_data/mountaincar_continuous
```

`mountaincar_continuous` is a **broken symlink**:

```text
.../researchclaweval_data/mountaincar_continuous
  -> .../researchclaweval_data/topic2   (missing)
```

The real files are at `.../workspaces/researchclaweval_data/topic2`; all
expected hashes match the frozen `MOUNTAINCAR_FILES` inventory (`src/*.py`,
`src/config.yaml`, `protected/evaluate.py`). Repointing the symlink is required
before the MountainCar routes can run; the automatic permission classifier
declined the replacement, so it needs owner approval. No model call was made.

## TDC-ADMET-Tox dataset blocker

The public CSVs exist, but the cache verifier rejects the derived manifest:

```text
derived dataset has wrong source or split:
.../tdc_admet_tox/public/dataset_manifest.json
```

The manifest lacks the required `archive_sha256` and `split_file_sha256`
provenance fields. Re-preparation needs `admet_group.zip` (SHA-256
`bd0005246cb6f1672333c28ad202112a8bf071ab65d847848715030308faf1f1`), which is
not present in `tdc_admet_tox/.cache/`. The affected scope is the seven TDC
framework routes. Do not hand-edit the manifest to bypass the check.

## EvoScientist prebuilt-runtime smoke

The built-in EvoScientist image build is blocked by the package network (see
below). For a smoke test only, a custom adapter outside Git used the existing
`evoscientist:runtime-ready` image (EvoScientist 0.2.1) with the repository's
`launch.py` and the same pinned upstream commit. This is **not** the
reproducible `rceval-arena/evoscientist` image and its result must not be
treated as an official adapter run.

The native process started, wrote its config, and made calls to
`https://api.bianxie.ai/v1/chat/completions` (HTTP 200). It then emitted 7 tool
calls, 14 usage events, and a long repeated `run_in_background` text stream. No
`research_idea.json`, `experiment_trace.json`, prediction file, or score was
produced before the seven-minute bound. The observed stream loop is a
framework/model integration finding, not a scoring result.

## Image-build blocker for other frameworks

Only `rceval-arena/autoresearchclaw` is prebuilt locally. The other built-in
adapters require a Docker build from their pinned upstream commit. In this
environment:

- the Dockerfile frontend fetch and Debian `Packages` download from
  `deb.debian.org` time out for large files; the Tsinghua mirror responds;
- the AI-Researcher upstream repository is ~762 MB; its shallow fetch reached
  ~213 MB after six minutes and was stopped rather than left running;
- the `*:runtime-ready` images that exist locally do not use the arena
  adapter's `/opt/framework` layout, so using them requires a custom smoke
  adapter (as above) and does not verify the built-in adapter recipe.

This is an environment/network limitation, not evidence that those frameworks
fail.

## Evidence level

| claim | result |
|---|---|
| additional task route started (AutoResearchClaw × ARC) | **yes**, Stage 01 completed |
| additional framework process started (EvoScientist smoke) | **yes**, model calls returned HTTP 200 |
| any additional route completed | **no** |
| formal score or process review | **no** |
| paper result reproduction | **no** |