# Full run: AutoResearchClaw × PsyDefDetect (2026-12-14)

This note records one **complete run of the new `rceval-arena` runner** after
the ported AutoResearchClaw handoff and the host-scoring boundary rewrite. It is
new-run evidence, not a historical `real_eval` result, and it does not
reproduce a paper table cell.

## Identity

| field | value |
|---|---|
| run label | `psydef-full-20261214-r5` |
| topic | `psydefdetect` |
| framework | `autoresearchclaw` |
| source commit | `a3dd0b4aa243b20096f1b870d9fac09559e600ed` |
| runtime image | `rceval-arena/autoresearchclaw:761c6f7419aeac59` |
| image tag recorded by the adapter | `arena-autoresearchclaw:ea77ec19fefe` |
| attempt id | `b2cddc7f457247e08b23ea87a5af3e96` |
| condition id | `psydefdetect--autoresearchclaw--<service-model>` |
| created / updated (UTC) | `2026-12-14T13:42:47Z` / `2026-12-14T14:40:39Z` |
| native marker | `Pipeline complete: 23/23 stages done, 0 failed` |

The model name, requested/actual model equality, and endpoint hash are recorded
in the run manifest. The adapter does not commit credentials; the manifest sets
`provider.credentials_recorded: false`.

## Manifest states

```json
{
  "execution": {"state": "completed", "reason": null},
  "scoring": {
    "state": "independent_score",
    "score": 0.11975784520844131,
    "score_source": "host_scorer",
    "split": "eval",
    "rank_eligible": true,
    "reason": null
  },
  "trajectory": {"state": "available"},
  "review": {"state": "not_requested"}
}
```

`local_metrics.json` records `psydefdetect_score = 0.11975784520844131`,
`eval_record_count = 461`, and the dataset/split/prediction SHA-256 values.
The score was independently recomputed from `predictions.jsonl` with
`scoring/run_psydefdetect_local_score.py` and matched exactly.

## Artifacts and hashes

| artifact | size | SHA-256 |
|---|---:|---|
| `workspace/predictions.jsonl` (461 rows) | 17,057 | `7ace58475fc923beab216cad623988876606d3818213f86dccee36e1fa4c34a3` |
| `workspace/experiment_trace.json` | 3,859 | `0db7164840c8a77ced9eac765ebb76ea0ac3ac7c73c5f3e4fdd6c63acc22646a` |
| `workspace/research_idea.json` | 34,432 | `6040f167f32b83272c9e4424f6b0454c7ce7dcca30cc5ef227bc1ae9a2a25603` |
| `workspace/research_idea_lock_event.json` | 453 | `f3f02c26ea344a25a3e5d6c5a334a00445a89e4f1391b2b1da80386c90309deb` |
| `workspace/final_report.md` | 3,575 | `419aa5f74d11aece0591280895e17fabf55eccf2863093f644f509b315e8bfa4` |
| `local_metrics.json` | 926 | `1ddc0f0805e65b68bdf8c2d60e0a2e386adddb89a24c1defcf5b95a2a0418994` |

The trace contains exactly two experiments. Their framework-internal holdout
scores were `0.21435344969057576` and `0.003289473684210526`; the framework
selected the first. Those internal scores are **not** the official score.

The workspace has no root `score.json`; the host scorer owns the official
score. The native deliverables remain under
`workspace/artifacts/<attempt>/deliverables/`, and the handoff promoted the
contract files to the workspace root without creating or copying a score.

## What this proves

- The new runner can execute AutoResearchClaw end to end on PsyDefDetect in the
  pinned image, using the real framework pipeline (23/23 stages).
- The adapter can hand off the framework's root contract artifacts without
  fabricating them, and `verify_idea` accepts the Stage 8 evidence.
- The host scorer can independently score the promoted prediction artifact using
  the frozen canonical split; the result is `rank_eligible: true`.
- The execution/scoring/trajectory/review states are recorded separately in
  `run_manifest.json`.

## What this does not prove

- It is **not** a historical result and must not be entered as one.
- It does **not** reproduce a paper value. The score is a new run with an
  authorized service model; the paper's service-model mapping is still absent.
- It is one route for one model. The other 34 routes and the historical model
  labels remain untested in the new runner.
- The process review was not requested (`review.state: not_requested`).
- The raw run directory is host-local and is not part of the release bundle.

## Reproduce

The exact provider credentials stay outside Git. With a reviewed local env file
and the prepared datasets:

```bash
cd <repo>
python3 scripts/arena.py run \
  --topic psydefdetect \
  --framework autoresearchclaw \
  --env-file <path-to-env-file> \
  --data-dir <prepared-data-dir> \
  --run-dir <fresh-run-dir> \
  --timeout 10800
```

The run directory then contains `run_manifest.json`, `local_metrics.json`,
`logs/e2e.log`, and `workspace/`. Verify the score independently:

```bash
python3 scoring/run_psydefdetect_local_score.py \
  --dataset-root <prepared-data-dir>/psydefdetect \
  --split-manifest splits/psydefdetect_split.canonical.json \
  --predictions <run-dir>/workspace/predictions.jsonl \
  --output-score /tmp/psydef-score.json
```

## Failure history on the way to this run

| attempt | stopped at | cause | fix |
|---|---|---|---|
| bounded start | Stage 01 | empty `goal.md` | adapter `topic_init_patch.py` retry |
| r1 | Stage 12 | sandbox used `/usr/bin/python3` | config placeholder rendered with `sys.executable` |
| r2 | Stage 12 | generated code expected evaluation labels and a local scorer | host-scoring boundary rewrite |
| r4 | Stage 10 | old "placeholder/fallback" heuristics rejected ordinary experiment code | removed stale heuristics, kept the `runpy` ban |
| r4 | Stage 10 (next check) | trace omitted idea/provenance fields | added the fields to prompts, contract, and Stage 12 validation |
| r5 | — | — | **completed and independently scored** |

The corresponding regression tests are in
`tests/test_autoresearchclaw_handoff.py`,
`tests/test_autoresearchclaw_legacy.py`,
`tests/test_autoresearchclaw_launch.py`, and
`tests/test_autoresearchclaw_host_scoring.py`.