# Historical run index (prior `real_eval` campaigns)

This index records **existing complete runs from the prior evaluation harness**.
They are not new runs of the `rceval-arena` runner, and their scores must not be
modified or presented as fresh arena evidence. The files live under the
maintained host's `$RESEARCHCLAWEVAL_ROOT` (for example
`real_eval/runs_0102/...`); they are not shipped in the public release bundle.

The prior harness produced root-level contract artifacts and a task score. The
new arena adapters were a simplified rewrite; the missing handoff is a
regression, not evidence that these frameworks never completed.

Exact model segments in directory names are replaced with `<model>` in this
public note; use the host directory listing for the concrete name. Paths are
relative to `$RESEARCHCLAWEVAL_ROOT`.

## PsyDefDetect — one complete run per framework

Each listed run has `workspace/experiment_trace.json`,
`workspace/final_report.md`, a non-empty prediction artifact, and a task-score
file.

| framework | example complete run | prediction | score |
|---|---|---|---|
| AI-Researcher | `real_eval/runs_0102/01_ai_researcher__psydefdetect__<model>__fullrun_psydef_01_ds_20260907_054702` | `workspace/predictions.jsonl` | `workspace/score.json` |
| AI-Scientist-v2 | `real_eval/runs_0102/02_ai_scientist_v2__psydefdetect__<model>__control_e2espec_rep2_psydef02_<model>_20260921_165245` | `workspace/predictions.jsonl` | `score.json` |
| ARIS | `real_eval/runs/f03-psydefdetect-<campaign>-20261005-230737/03_aris_psydefdetect_<variant>_fullrun` | `workspace/predictions.jsonl` | `score.json` |
| AutoResearchClaw | `real_eval/runs/f04-start-psydef-<model>-20260921-091326` | `workspace/predictions.jsonl` | `workspace/score.json` |
| DeepScientist | `real_eval/runs/f05-psydefdetect-<model>-20261002-090409/05_deepscientist_psydefdetect_fullrun` | `workspace/predictions.jsonl` | `score.json` |
| Dr. Claw | `real_eval/runs/f06-psydefdetect-<model>-20261002-202631/06_drclaw_psydefdetect_fullrun` | `workspace/predictions.jsonl` | `score.json` |
| EvoScientist | `real_eval/runs/f07-psydefdetect-<model>-20261003-002149/07_evoscientist_psydefdetect_fullrun` | `workspace/predictions.jsonl` | `score.json` |

Many more attempts, models, and repetitions exist under
`real_eval/runs_0102/`, `real_eval/runs/`, and `tmp-archive-20261021/`.

## AutoResearchClaw — other tasks

| task | example run | artifacts present |
|---|---|---|
| PsyDefDetect | `real_eval/runs/f04-start-psydef-<model>-20260921-091326` | `research_idea.json`, `experiment_trace.json`, `final_report.md`, `predictions.jsonl`, `score.json` |
| ARC-WBE-2026 | `real_eval/runs/f04v4-arc_wbe_2026-<model>-20261008-230023/04_autoresearchclaw_arc_wbe_2026_fullrun` | `research_idea.json`, `experiment_trace.json`, `final_report.md`, `estimator.py`, `submission.json` |
| BabyLM | `real_eval/runs/f04-babylm-<model>-v9-20260813-001148/04_autoresearchclaw_babylm_gpt_fullrun` | `research_idea.json`, `experiment_trace.json`, `final_report.md` |
| TDC-ADMET-Tox | `real_eval/runs/f04-tdc-<model>-v2-20260928-161052/04_autoresearchclaw_tdc_admet_tox_fullrun` | incomplete at this path; use the campaign-specific retry or the TDC campaign evidence |
| MountainCar-Continuous | `real_eval/runs/f04v4-mountaincar_continuous-<model>-20261010-182332/04_autoresearchclaw_mountaincar_continuous_fullrun` | incomplete at this path; use `tmp-archive-20261021/f04-*topic2*` or the MountainCar campaign retries |

The TDC and MountainCar rows are intentionally not marked complete: the
archived directories found so far do not contain the final score/prediction
set. Do not infer completion from a run directory name.

## Compatibility check performed offline

A copy of the AutoResearchClaw PsyDefDetect workspace from the run above
(prediction, trace, report, idea, score, lock event) was checked with the new
runner's `require_artifacts`:

```text
require_artifacts OK
selected predictions.jsonl
```

This proves the new contract is compatible with the prior complete artifact
shape. The new adapter's missing piece is the **run-time handoff** that creates
those root files from the framework's `deliverables/`, not the contract itself.

## Port status (2026-12-14)

The PsyDefDetect handoff and patches are now ported into
`adapters/autoresearchclaw/`:

- `autoresearchclaw_legacy.py` copies the framework, renders the topic config,
  applies the prior patches, applies the Stage 8 idea lock, and validates the
  idea provenance;
- `handoff.py` promotes the real `deliverables/` files to the workspace root,
  moves a framework-written self-evaluation score under the artifact root when
  present, and refuses symlinks, missing required files, or a pre-existing root
  score;
- `launch.py` runs the pipeline under an explicit artifact root and invokes the
  handoff only after a successful native exit;
- the host-scoring boundary rewrite keeps evaluation labels on the host, uses a
  train-internal holdout, and rejects a framework-written root `score.json`.

Offline coverage: 12 handoff tests, 7 legacy/Stage 8 tests, 3 launch tests, and
2 host-scoring boundary tests.

A **complete new-runner attempt** now exists:
`psydef-full-20261214-r5` finished all 23 stages, passed the handoff and idea
verification, and received host score `0.11975784520844131` with
`scoring.state = independent_score` and `rank_eligible = true`. See
[`autoresearchclaw-psydefdetect-evidence-20261214.md`](autoresearchclaw-psydefdetect-evidence-20261214.md).
This is new-run evidence, not a historical score, and no process review was
requested.

## Prior handoff reference

The AutoResearchClaw handoff used by these runs is:

- wrapper: `real_eval/scripts/04_autoresearchclaw_psydefdetect_fullrun.sh`
- handoff: `real_eval/scripts/lib_autoresearchclaw_handoff.sh`
- patches: `real_eval/scripts/patch_autoresearchclaw_*.py` and
  `real_eval/adapters/psydefdetect/patch_autoresearchclaw.py`
- Stage 8 idea lock: `apply_autoresearchclaw_stage8_idea_lock_adapter` in the
  handoff library

The wrapper runs the native pipeline with an explicit artifact root, instructs
the framework to write root-level contract files, promotes `deliverables/` to
the workspace root, and validates the framework-authored idea provenance. The
new `adapters/autoresearchclaw/launch.py` does none of these steps yet.

## How to use these records

- cite a historical run path and its existing score when discussing prior
  evidence;
- use a **copy** for format/compatibility tests, never mutate the original;
- do not copy a historical score into a new `run_manifest.json` or call it a new
  arena run;
- port the existing handoff/patches into the new adapter and verify with a fresh
  run before claiming new arena completion.