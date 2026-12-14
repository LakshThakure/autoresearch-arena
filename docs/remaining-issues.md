# Remaining issues and required materials

This file lists what is still missing after the 2026-12-14 offline fix and the
one bounded real-start attempt. None of these gaps was papered over with a
placeholder score. The public checkout was not connected to the private paper
archive; one AutoResearchClaw × PsyDefDetect route was started on the available
Docker/GPU host with the locally configured service model and failed at Stage 01.
No completed run, formal score, or process review exists.

## 1. Real execution prerequisites

| missing item | why it is needed | affected scope | next command when available |
|---|---|---|---|
| Docker Engine (server reachable) | every built-in route runs in a container | all 35 routes / 140 conditions | `docker info` |
| Linux x86_64 host | ARIS ships an upstream x86_64 release binary | 5 ARIS routes × 4 model labels = 20 conditions | `uname -m` |
| GPU where a route declares `gpu: true` | native framework requirement | 8 conditions: AutoResearchClaw and EvoScientist on BabyLM × 4 model labels; all other built-in routes declare no GPU | `nvidia-smi` |
| Dataset downloads | ARC, TDC, PsyDefDetect, MountainCar, BabyLM inputs | all five topics | `bash scripts/setup_datasets.sh` |
| Authorized model endpoint/key | framework reasoning and any Judge run | all conditions that make API calls | fill local `.env`; never commit it |
| Authorized budget | real runs and process reviews cost money | every real attempt; costs are left blank when unavailable | explicit owner approval |

No real run completed and no formal score or process review was produced. The
matrix reports 140 enumerable conditions; 1 condition was attempted (0 completed,
0 scored). The real-start evidence is in `docs/real-start-20261214.md`; raw run
directories remain outside Git.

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

One bounded startup attempt was made on AutoResearchClaw × PsyDefDetect:

- The native process started and the framework's own model preflight reported
  the configured service model as responding.
- Stage 01/23 failed after 29.9s with `Missing or empty output: goal.md`; the
  `goal.md` file is zero bytes and `pipeline_summary.json` records
  `stages_failed=1`. The adapter now retries an empty `topic_init` response with
  a larger token budget and fails concretely instead of writing a zero-byte
  file (`tests/test_autoresearchclaw_patch.py`, 4 tests). This is not yet
  verified by a new paid run.
- AutoResearchClaw writes under `workspace/native-artifacts/`, while the arena
  contract expects root-level artifacts. This is the
  `output_subdirectory_risk` flagged by preflight and is **not** fixed by the
  empty-goal patch.
- The runner recorded `execution.state=failed` and `scoring.state=not_run`; no
  score, trace, predictions, or review exists.

Next action requires an authorized follow-up run to verify the topic-init patch,
and a framework-native root-level finalizer (or an adapter handoff) for the
subdirectory output. Do not patch an empty file or copy subdirectory artifacts
into root to force a pass.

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