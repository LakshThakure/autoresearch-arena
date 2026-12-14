# Community reproduction fix — report (2026-12-14)

Starting commit: `e25bb6e1c5b320e6bea94620bcd8dc9cbfae8bd1`.
Candidate commit: the commit containing this report (also recorded as
`source_commit` in `dist/release-manifest.json` when the bundle is built).
No historical result, tag, release attachment, frozen split, or paper snapshot
was modified.

## Baseline reproduction

The supplied independent checker was run against the baseline checkout before
any change:

```bash
python3 Arena_Handoff/offline_check.py <repo>
# 25 checks, 16 passed, 9 failed
# failed: manifest/{7 built-ins}, trajectory_metrics/help, trajectory_judge/help
```

After the fixes the same checker passes all 25 checks. The seven manifest
failures had one root cause (the adapter schema did not declare the provenance
fields that every built-in manifest already used); the two trajectory failures
had one root cause (a missing `import os`).

## Reproduced problems and their evidence

| problem | before | after | regression evidence |
|---|---|---|---|
| built-in manifests rejected by `--all-repo`/`--manifest` | `unexpected property 'upstream_url'` (and the other three provenance fields) on all seven | all seven + example validate | `tests/test_adapter_compat.py::test_all_repo_validates_every_builtin_manifest` |
| trajectory scripts cannot show help | `NameError: name 'os' is not defined` | all four Judge entry points exit 0 with `--help` | `tests/test_judge_contracts.py::test_help_entries_exit_zero` |
| PsyDefDetect accepts only JSONL | runner hard-codes `predictions.jsonl` | exactly one of JSONL/CSV drives the same host scorer; two files fail as ambiguous | `tests/test_arena_contracts.py::test_jsonl_run_records_manifest_and_success`, `test_csv_run_succeeds`, `test_two_prediction_files_are_ambiguous` |
| PsyDefDetect asks the container to compute the official score | contract required an in-container `score.json` | contract says host-only scoring; container has no labels; host scorer is the sole owner | `contracts/psydefdetect_contract.md`; `tests/test_scoring_contracts.py::test_csv_and_jsonl_produce_identical_macro_f1` |
| selected experiment / prediction file can disagree with the scored file | no binding check | trace `selected_experiment_id` and `prediction_artifact` must match the selected file | `tests/test_arena_contracts.py::test_selected_experiment_must_exist`, `test_prediction_artifact_must_match_selected_file` |
| ARC official score used `visible-validation` | scorer was passed the framework-visible partition | official scorer reads `scoring`; partition and metadata hash are recorded | `tests/test_arena_contracts.py::test_arc_official_scoring_reads_the_scoring_partition` |
| TDC had no host label table | setup kept only the archive; host scorer had no `sample_id,endpoint,label` file | `private/test_labels.csv` is generated outside `public/`; legacy caches can recover it; keys are verified | `tests/test_scoring_contracts.py::test_materialization_writes_private_labels_outside_public`, `test_legacy_public_cache_can_recover_missing_private_labels` |
| Judge identity from `psydefdetect--ai-researcher` | framework `psydefdetect`, empty topic, model `unknown` | manifest → summary → explicit legacy pattern; model remains unknown when not recorded | `tests/test_judge_contracts.py::test_legacy_double_dash_directory_is_understood`, `test_manifest_identity_wins_over_directory_name` |
| Judge overwrote `score.json` and lost non-review fields | direct orchestrator write replaced the file | review goes to `process_review.json`; `score.json` hash is unchanged | `tests/test_judge_contracts.py::test_review_is_written_separately_and_score_json_is_untouched` |
| no 140-condition scheduler | no `scripts/run_matrix.py` | offline dry-run/preflight, atomic resume state, per-condition status, retry directories | `tests/test_run_matrix.py` (10 tests) |
| four historical model labels silently reached the launcher | AI-Scientist-v2 rejected at start; other routes had no mapping check | preflight blocks unmapped labels before spend; AI-Scientist-v2 additionally enforces its native allowlist | `tests/test_adapter_compat.py::test_all_historical_labels_are_blocked_with_a_concrete_reason` |
| legacy `v0.2.3` advertised current commands | package lacks runner/adapters | bilingual README/quickstart warn and point to `main` | README/quickstart diff; release draft |
| new tests were not in CI | workflow listed files one by one | CI runs all new suites, manifest loop, Judge help, and matrix offline commands | `.github/workflows/release-gate.yml` |

## What changed

| module | delivered | primary tests |
|---|---|---|
| A — runner, contracts, records | `run_manifest.json` per attempt; stable condition id + fresh attempt id; artifact/dataset hashes; separate execution/scoring/trajectory/review states; PsyDefDetect JSONL/CSV selection with ambiguity failure; selected-experiment and prediction-file binding; ARC official score reads the `scoring` partition; TDC host score reads `private/test_labels.csv`; preflight before setup; optional `--judge` that cannot delete a task score; TDC container limits 4 vCPU / 16 GiB | `tests/test_arena_contracts.py` (21) |
| B — adapters and preflight | schema defines `upstream_url`, `upstream_commit`, `license_spdx`, `native_docs` and route shapes; `--all-repo` validates the seven real manifests; built-in loader requires provenance and entry files; shared `scripts/preflight.py` classifies missing credentials, unmapped historical labels, non-x86_64 ARIS, Docker/image/GPU state and output-subdirectory risk | `tests/test_adapter_compat.py` (14) |
| C — data and scoring | strict PsyDefDetect id/duplicate/extra/range checks and identical CSV/JSONL macro-F1; TDC private label table generation, legacy-cache recovery and label/public key verification; ARC partition metadata/fingerprint checks; MountainCar five-checkpoint inventory with hashes; BabyLM remains `framework_self_reported` / `rank_eligible=false` | `tests/test_scoring_contracts.py` (15) |
| D — trajectory, judge, evidence | `import os` restored; structured identity from manifest → batch summary → explicit legacy pattern; score evidence from manifest/local_metrics/legacy layouts; cross-attempt pairing rejected; review written to `process_review.json` with input hashes and prompt versions; six paper dimensions, CC separate; unanchored tasks keep raw values with null b0/bT and a reason | `tests/test_judge_contracts.py` (16) |
| E — 140-condition matrix | `scripts/run_matrix.py` enumerates 140 stable conditions from the frozen leaderboard, maps display names to adapter ids, supports offline dry-run/preflight, selection, limits, atomic state, resume, retry-failed, new attempt directories, stale-running detection, JSON/CSV export; blocked conditions never call the framework | `tests/test_run_matrix.py` (10) |
| F — integration, docs, CI, release | bilingual version warning against the legacy `v0.2.3` package; CI runs the new tests/manifest loop/judge help/matrix checks; deterministic candidate bundle builder with extraction verification; historical evidence inventory; compatibility matrix; release draft | `tests/test_release_bundle.py` (1) + existing suites |

## Independent review fix pass

A fresh-context reviewer audited `e25bb6e1..c780910` and returned two Critical
and eleven Important findings. All were fixed in one pass, each with a
regression test in `tests/test_review_fixes.py` (26 tests):

| finding | fix |
|---|---|
| matrix preflight rejected mapped per-condition models because it compared the environment model | preflight now receives a per-condition provider with `OPENAI_MODEL=actual_model`; real-preflight regression test |
| TDC's contract used `final_prediction_file` while the runner required `prediction_artifact` | runner accepts either; TDC/MountainCar/BabyLM contracts document the shared trace fields; TDC contract-compliant trace test |
| matrix records lost the runner attempt id, numeric score and actual model | arena emits them; matrix preserves `runner_attempt_id`, `score`, `model_actual`; matrix passes `ARENA_ATTEMPT_ID`/`ARENA_CONDITION_ID` |
| resume trusted a fingerprint without data/image/endpoint/code/budget or on-disk artifacts | fingerprint covers runtime provenance; resumption verifies artifact hashes and adopts genuinely completed manifests |
| `--retry-failed` also ran pending conditions and bypassed the attempt cap | retry mode selects only failed states; `max_attempts` always applies |
| `--data-dir`/`--judge`/`.env` were parsed but not wired | forwarded to the arena command; `.env` is the default; the unused `--resume` flag was removed |
| Judge ignored the manifest's `path`, state and split, and could surface a leftover or framework-authored score | one score-evidence contract; `score_failed`/`not_run` return no score; validation-only stays non-eligible; formal split/source required |
| trajectory metrics never read `local_metrics.json` and could compare validation scores | reads the manifest/local metrics; rejects validation and self-reported scores |
| hybrid Judge spent calls before checking attempt pairing or duplicate output | both checks run before any model/container call; mismatches write a rejected review |
| TDC stage validator was not wired and score path differed | framework validation runs before host scoring; host score is copied to `workspace/score.json`; final validation runs after |
| a zero-exit scorer with no numeric output was called a formal success | missing/unparseable output now yields `score_failed` with a reason |
| tar.gz was not deterministic and only the ZIP was extracted in verification | gzip mtime is zero; both archives are extracted and verified |
| TDC private labels were asserted, not verified against the archive | archive SHA, binary labels, public-test header and existing-table equality are checked; setup verifies legacy caches |

The reviewer's Minor items are listed in the final response as deferred; none
was silently dropped.

Shared files: `docs/run-record.md` (record schema), `scripts/allowlist.txt`,
`scripts/check-release.sh` (public scripts added to the existing scan scope; no
protection was removed).

## Test evidence

All commands below were run from the candidate checkout using Python 3.10. No
Docker daemon, dataset download, model API, or GPU was used.

| command | result |
|---|---|
| `python3 Arena_Handoff/offline_check.py <repo>` | **25/25 pass** (baseline 16/25) |
| `python3 tests/test_arena.py` | 6 pass |
| `python3 tests/test_arena_contracts.py` | 21 pass |
| `python3 tests/test_adapter_compat.py` | 14 pass |
| `python3 tests/test_builtin_adapters.py` | 3 pass |
| `python3 tests/test_judge_contracts.py` | 16 pass |
| `python3 tests/test_native_marker.py` | 4 pass |
| `python3 tests/test_public_topic_packages.py` | 8 pass |
| `python3 tests/test_release_bundle.py` | 1 pass |
| `python3 tests/test_review_fixes.py` | 26 pass |
| `python3 tests/test_release_safety.py` | 9 pass |
| `python3 tests/test_render_leaderboard.py` | 5 pass |
| `python3 tests/test_run_matrix.py` | 10 pass |
| `python3 tests/test_runner_smoke.py` | 2 pass |
| `python3 tests/test_scoring_contracts.py` | 15 pass |
| `python3 tests/test_validate_golden.py` | 4 pass |
| `python3 tests/test_validate_schemas.py` | 8 pass |
| **total** | **152 pass, 0 fail** |

Acceptance commands:

```bash
set -euo pipefail
git rev-parse HEAD
python3 scripts/arena.py list
python3 scripts/arena.py run --topic all --framework all --dry-run   # 35 routes
python3 scripts/validate_schemas.py --all-repo                      # 8 manifests incl. example
for f in adapters/*/adapter.json; do python3 scripts/validate_schemas.py --manifest "$f"; done
for m in trajectory_metrics trajectory_judge orchestrator hybrid_judge; do python3 judge/$m.py --help >/dev/null; done
for f in tests/test_*.py; do env -u TDC_ADMET_TOX_DATASET_ROOT python3 "$f"; done
env -u TDC_ADMET_TOX_DATASET_ROOT bash scripts/selfcheck_tdc.sh
python3 scripts/render_leaderboard.py --check
bash scripts/check-release.sh
git diff --check
```

Matrix acceptance:

```bash
export TMPDIR="$(mktemp -d)"
python3 scripts/run_matrix.py --dry-run --out "$TMPDIR/arena-plan.json"       # 140 conditions
python3 scripts/run_matrix.py --preflight --out "$TMPDIR/arena-preflight.json"
```

Release candidate:

```bash
python3 scripts/build_release.py --out-dir dist --version 0.3.0-rc1
# verifies extraction without .git: list, 35-route dry-run, schema validation
# writes dist/SHA256SUMS and dist/release-manifest.json (published: false)
```

## Evidence levels — do not merge these claims

| level | achieved here | evidence |
|---|---|---|
| **Historical prior campaigns** | **yes** | complete `real_eval` runs and task scores exist for all seven frameworks on PsyDefDetect and for several other tasks; see [`historical-run-index.md`](historical-run-index.md). These are not new arena runs. |
| **Dry-run success** | yes | 35 routes enumerate; 140 logical conditions enumerate; all are `experimental`/planned |
| **Real framework start** | **yes, four route starts** | AutoResearchClaw × PsyDefDetect (first attempt failed on an empty `goal.md`; Bianxie follow-up passed Stage 01–03; a later attempt completed all 23 stages), AutoResearchClaw × ARC-WBE-2026 (Stage 01 passed), and an EvoScientist prebuilt-runtime smoke (started, no contract artifacts). See `docs/real-start-20261214.md`, `docs/bounded-multi-route-20261214.md`, and [`full-run-20261214-autoresearchclaw-psydefdetect.md`](full-run-20261214-autoresearchclaw-psydefdetect.md). |
| **Real run success** | **yes, one route completed** | AutoResearchClaw × PsyDefDetect finished 23/23 stages, promoted the root contract artifacts through the handoff, and passed idea verification. One route is not a matrix: the other 34 routes remain untested in the new runner. Token/cost is not recorded. |
| **Formal scoring success** | **yes, one independent score** | the completed route has `scoring.state = independent_score`, `score_source = host_scorer`, `split = eval`, `rank_eligible = true`, score `0.11975784520844131`; independently recomputed from the prediction file. Process review is `not_requested`. |
| **Paper result reproduction** | **no** | the new-run score is not a paper value; only table rendering is reproducible, and 125 historical values cannot be recomputed from the public index |
| **Paper result reproduction** | **no** | only table rendering is reproducible; 125 historical values cannot be recomputed from the public index |

`tests/test_release_bundle.py`, `offline_check.py`, `--help`, schema checks, and
dry-runs are **not** end-to-end evidence. A green bundle test means the package
contains the public surface and runs offline; it does not mean an agent ran.

## Remaining work

See [`remaining-issues.md`](remaining-issues.md) and
[`historical-evidence-inventory.md`](historical-evidence-inventory.md). In
short:

- The prior `real_eval` harness has complete runs and task scores for all seven
  frameworks on PsyDefDetect (see
  [`historical-run-index.md`](historical-run-index.md)). The new
  `rceval-arena` adapter lost the prior root-level handoff; that handoff is now
  ported and exercised by one completed real run. The remaining gap is breadth:
  one route, not the 35-route matrix.
- One new-runner route is now complete: AutoResearchClaw × PsyDefDetect
  (`psydef-full-20261214-r5`) finished 23/23 stages, passed handoff/idea
  verification, and received an independent host score. The score is new-run
  evidence, not a historical or paper value; no process review was requested.
  See [`full-run-20261214-autoresearchclaw-psydefdetect.md`](full-run-20261214-autoresearchclaw-psydefdetect.md).
- Two additional bounded route checks are recorded in
  [`bounded-multi-route-20261214.md`](bounded-multi-route-20261214.md):
  AutoResearchClaw × ARC-WBE-2026 passed Stage 01; EvoScientist's
  prebuilt-runtime smoke started but produced no contract artifacts. MountainCar
  is blocked by a broken dataset symlink, TDC by a stale derived manifest, and
  the other framework images by the package-network build failure.
- Real-run findings: AutoResearchClaw writes under `workspace/native-artifacts/`
  instead of the contract's root paths. The empty-`goal.md` path now has an
  adapter-level retry patch (`adapters/autoresearchclaw/topic_init_patch.py`),
  verified with a real Bianxie model through Stage 03. Root-level finalization
  still requires a framework-side fix or an authorized follow-up; the runner
  must not copy or patch artifacts to force a pass.
- The four historical display labels have no authorized service-model mapping;
  AI-Scientist-v2 additionally requires a vision-capable model on its native
  allowlist.
- ARIS requires Linux x86_64.
- The private paper snapshot root (or equivalent authorized archive) is absent;
  the public index records hashes, not run directories.
- 15 historical cells have no score; 77 reviewed entries are `unverified`; 6
  entries lack a recorded protocol.
- The candidate bundle is not published and no tag/release was created.

## What was deliberately not done

- No frozen split, historical score, table, tag, or paper result was changed.
- No missing score was filled with zero or a sibling value.
- No model was replaced, renamed, or silently aliased; unmapped labels are
  blocked.
- No adapter was allowed to write a native marker or promote a score on the
  framework's behalf.
- No scoring check was removed or relaxed to make a test pass.
- No large paid batch was started.