# Remaining issues and required materials

This file lists what is still missing after the 2026-12-14 offline fix, the
bounded real-route checks, and the first completed new-runner route. None of
these gaps was papered over with a placeholder score. The public checkout was
not connected to the private paper archive; one AutoResearchClaw × PsyDefDetect
route was started first on a local provider and then on the Bianxie endpoint,
two additional route smokes were attempted (AutoResearchClaw × ARC-WBE-2026 and
EvoScientist × PsyDefDetect), and the PsyDefDetect route later completed and was
independently scored.

**Historical context:** the prior `real_eval` campaigns contain complete runs
and task scores for all seven frameworks on PsyDefDetect and for several other
tasks. Those are indexed in
[`historical-run-index.md`](historical-run-index.md). Do not confuse them with
the new run: [`autoresearchclaw-psydefdetect-evidence-20261214.md`](autoresearchclaw-psydefdetect-evidence-20261214.md)
records one completed `rceval-arena` route, not a historical result.

## 1. Real execution prerequisites

| missing item | why it is needed | affected scope | next command when available |
|---|---|---|---|
| Docker Engine (server reachable) | every built-in route runs in a container | all 35 routes / 140 conditions | `docker info` |
| Linux x86_64 host | ARIS ships an upstream x86_64 release binary | 5 ARIS routes × 4 model labels = 20 conditions | `uname -m` |
| GPU where a route declares `gpu: true` | native framework requirement | 8 conditions: AutoResearchClaw and EvoScientist on BabyLM × 4 model labels; all other built-in routes declare no GPU | `nvidia-smi` |
| Dataset downloads | ARC, TDC, PsyDefDetect, MountainCar, BabyLM inputs | all five topics | `bash scripts/setup_datasets.sh` |
| Authorized model endpoint/key | framework reasoning and any Judge run | all conditions that make API calls | fill local `.env`; never commit it |
| Authorized budget | real runs and process reviews cost money | every real attempt; costs are left blank when unavailable | explicit owner approval |

One real run has completed and one independent formal score was produced:
AutoResearchClaw × PsyDefDetect, score `0.11975784520844131`,
`rank_eligible: true`, no process review requested. The matrix still reports 140
enumerable conditions; 1 condition has a completed new-runner attempt and score,
1 condition was attempted twice before completion (the earlier attempts are not
counted as success), and two additional routes were smoke-started
(AutoResearchClaw × ARC-WBE-2026, EvoScientist × PsyDefDetect). The evidence is
in `docs/real-start-20261214.md`,
`docs/bounded-multi-route-20261214.md`, and
[`autoresearchclaw-psydefdetect-evidence-20261214.md`](autoresearchclaw-psydefdetect-evidence-20261214.md);
raw run directories remain outside Git.

## 2. Model mapping

The four historical labels in `results/leaderboard.csv` are **display names**,
not service model IDs. A condition stays blocked until an explicit mapping is
provided:

- `ARENA_MODEL_ALIASES='{"Display-Name":"service-model-id"}'`, or
- `--model-map /path/to/reviewed-model-map.json` (see
  `configs/model-map.example.json`).

For AI-Scientist-v2, the mapped service model must also be one of the native
LLM/VLM allowlist entries (`gpt-4o-2024-05-13`,
`gpt-4o-2024-08-06`, `gpt-4o-mini-2024-07-18`) or equivalent reviewed evidence
must be added without changing upstream semantics. Do not rename another model
or remove the allowlist to pass preflight.

Required evidence for each mapping: the historical request ID (if any), the
service-returned model name, endpoint class (public/private), and vision/tool
capabilities where the framework needs them.

## 3. Historical paper materials (private)

The public index (`website/data/runs.json`) contains record ids and hashes, not
the original runs. The following are absent from this checkout:

| expected path | purpose | affected scope |
|---|---|---|
| `generated/english/tables.json` | generated paper tables used to render the frozen matrix | all 140 cells (table-generation check only) |
| `results/snapshots/server-paper-20261025T105508Z/paper/experiments_20261019/source_provenance.json` | cell → record identity and source hashes | all 140 cells |
| `<snapshot-root>/<recordId>/fullrun_manifest.json` | code/image/data/artifact fingerprints | 140 cells (124 official resolved, 1 ambiguous, 15 unresolved) |
| `<snapshot-root>/<recordId>/workspace/experiment_trace.json` | experiment sequence and selected result | 140 cells (130 resolved, 10 unresolved) |
| `<snapshot-root>/<recordId>/workspace/score.json` | official score and scorer provenance | 125 published values; 15 cells have no score |
| `<snapshot-root>/<recordId>/workspace/local_metrics.json` | validation/host diagnostics | cells with secondary metrics |
| `<snapshot-root>/<recordId>/logs/e2e.log` | native execution evidence | cells claiming native execution |
| `<snapshot-root>/<recordId>/process_review.json` | six process dimensions and judge provenance | 140 cells (137 resolved, 3 unresolved) |
| `<snapshot-root>/<recordId>/workspace/environment.json` | reproduction environment | cells claiming reproduction |
| `<snapshot-root>/<recordId>/workspace/PROVENANCE.json` | submission/run provenance | cells claiming reproduction |

The exact per-cell counts and role breakdown are in
[`historical-evidence-inventory.md`](historical-evidence-inventory.md). A hash
cannot reconstruct the original file; the private archive or a redacted
equivalent is required.

## 4. Historical table gaps

- 15 of 140 cells have no published score. They must remain missing; do not fill
  them with zero, an average, or a sibling cell.
- 125 published values are only re-renderable from the frozen public data, not
  recomputable.
- `results/historical-evidence.json` classifies 35 entries as verified, 13 as
  self-reported, 77 as unverified, and 15 as missing.
- 6 reviewed entries have no recorded protocol (`Protocol not recorded`).
  Cross-protocol comparison is forbidden.

## 5. Release and publication

- `v0.2.3` is the legacy three-task package. The README now warns readers to use
  current `main` or a commit at/after `e25bb6e1`.
- `scripts/build_release.py` builds a deterministic candidate and verifies it
  after extraction without `.git`. It sets `published: false`.
- No tag, GitHub Release, website deploy, or package registry upload was
  performed. Publication needs explicit owner authorization.
- The candidate bundle contains the public surface, not historical private runs.
  Do not add private archives, credentials, unreviewed run directories, or raw
  conversations.

## 5b. Real-run findings (2026-12-14)

Two bounded attempts were made on AutoResearchClaw × PsyDefDetect:

- **Attempt 1 (local provider):** Stage 01/23 failed after 29.9s with
  `Missing or empty output: goal.md`; the `goal.md` was zero bytes. The adapter
  now retries an empty `topic_init` response with a larger token budget and
  fails concretely instead of writing a zero-byte file.
- **Attempt 2 (Bianxie service model):** the patch was applied and
  Stage 01 completed in 48.0s with a 13,296-byte `goal.md`
  (SHA-256 `4e59f43833064615affb812d01419fac026ddb3dfdfa1587fd1858f368534538`).
  Stage 02 and Stage 03 also completed. Stage 04 was still in Semantic Scholar
  rate-limit cooldown when the monitor's nine-minute bound stopped the run; the
  manifest records `execution.state=interrupted`, not completed. No score,
  trace, predictions, or review exists.
- The Bianxie attempt exposed a runner issue: the framework writes
  `checkpoint.json` as root-owned mode `0600`, and the runner's manifest update
  raised `PermissionError` during interruption handling. `artifact_hashes` now
  records unreadable files as `{"readable": false, "sha256": null, "reason":
  "permission_denied"}` instead of crashing; required prediction/trace files are
  still read and validated separately. Regression tests:
  `tests/test_arena_contracts.py` (2 new tests).
- AutoResearchClaw writes under `workspace/native-artifacts/`, while the arena
  contract expects root-level artifacts. This was the
  `output_subdirectory_risk` flagged by preflight. The ported adapter handoff
  now promotes the framework's own `deliverables/` to the workspace root and
  was exercised end to end by the completed run; the adapter does not copy or
  fabricate a score.

## 5c. Multi-route checks (2026-12-14)

Details and raw-path references: `docs/bounded-multi-route-20261214.md`.

- **AutoResearchClaw PsyDefDetect handoff (ported):** the new adapter copies
  the pinned framework, applies the prior patches and Stage 8 idea lock, runs
  under an explicit artifact root, promotes `deliverables/` to root, and
  verifies the idea provenance. The route then completed all 23 stages and
  received an independent host score (`0.11975784520844131`,
  `rank_eligible: true`); see
  [`autoresearchclaw-psydefdetect-evidence-20261214.md`](autoresearchclaw-psydefdetect-evidence-20261214.md).
  The process review was not requested.
- **AutoResearchClaw × ARC-WBE-2026:** Stage 01 completed in 70.2s with a
  1,793-byte `goal.md`; the monitor stopped the run while Stage 02 was
  starting. The manifest records `interrupted`; the root-owned `checkpoint.json`
  was recorded as unreadable, exercising the new artifact handling.
- **AutoResearchClaw × MountainCar-Continuous:** blocked before the container.
  `researchclaweval_data/mountaincar_continuous` is a broken symlink to
  `.../researchclaweval_data/topic2` (missing). The real files are under
  `.../workspaces/researchclaweval_data/topic2` and match the frozen hashes.
  Repointing the symlink needs owner approval; the automatic permission
  classifier declined it. No model call was made.
- **AutoResearchClaw × TDC-ADMET-Tox:** blocked before the container. The
  existing `tdc_admet_tox/public/dataset_manifest.json` lacks the required
  `archive_sha256` and `split_file_sha256` fields, so the cache verifier
  rejects it. Re-preparation needs `admet_group.zip` (SHA-256
  `bd0005246cb6f1672333c28ad202112a8bf071ab65d847848715030308faf1f1`), which is
  absent from `tdc_admet_tox/.cache/`. Do not hand-edit the manifest.
- **EvoScientist × PsyDefDetect (prebuilt-runtime smoke):** the built-in image
  build is blocked by the package network. A custom adapter outside Git used
  the existing `evoscientist:runtime-ready` image (EvoScientist 0.2.1) and the
  repository launch script. The process started and made model calls, then
  emitted a repeated `run_in_background` text stream and produced no contract
  artifacts within seven minutes. This is not an official adapter run.
- **Other framework images:** the Dockerfile frontend and Debian `Packages`
  download from `deb.debian.org` time out for large files; the AI-Researcher
  upstream is ~762 MB and its fetch was stopped after ~213 MB. This is an
  environment network limitation, not a framework result.

## 6. Known verification limits

- `--help`, schema checks, extraction tests, and dry-runs are offline checks;
  they are not end-to-end evidence.
- A successful preflight does not prove an account, image, or dataset works.
- A green matrix row means the scheduler recorded a result; only
  `rank_eligible: true` with an independent score is leaderboard-eligible.
- BabyLM remains framework self-reported and is not independently evaluated.
- TDC containers enforce 4 vCPU, 16 GiB and a PID limit. The contract's 10 GiB
  disk and `injected_llm_relay_only` network policy are recorded obligations in
  the trace, not kernel-enforced by the runner; do not claim otherwise.
- The release gate's historical-label rules were preserved; new public scripts
  were added to its existing public-catalog scope rather than exempted from it.