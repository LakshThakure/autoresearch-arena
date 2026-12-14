# Attempt records (`run_manifest.json`)

Every runner attempt writes `run_manifest.json` at the run root. It is additive:
existing readers of `workspace/`, `logs/e2e.log`, `local_metrics.json` and a
batch `summary.json` keep working. The manifest makes the three result layers
separate and reviewable.

## Identity

| field | meaning |
|---|---|
| `attempt_id` | unique id for this physical attempt; retries get a new one |
| `condition_id` | stable logical condition: task × framework × model configuration |
| `protocol_version` | manifest/runner protocol, currently `arena-run-manifest/v1` |
| `code_commit` | repository commit used by the runner (null outside Git) |
| `topic`, `framework`, `model_requested` | requested identity |
| `model_actual`, `model_actual_source` | model recorded by the framework trace, or null with `unknown` |
| `upstream_commit`, `image` | pinned framework revision and runtime image |
| `dataset.markers` | SHA-256 of split/dataset manifests (not raw data) |
| `budget.timeout_seconds`, `budget.retry_policy` | the limits that applied |

The manifest never contains API keys or private endpoint URLs. The provider is
recorded as a model name and an endpoint SHA-256.

## Separate states

- `execution.state`: `pending`, `blocked`, `running`, `failed`, `completed`.
- `scoring.state`: `not_run`, `validation_only`, `framework_self_reported`,
  `independent_score`, `score_failed`.
- `trajectory.state`: `not_requested`, `available`, `missing_evidence`, `failed`.
- `review.state`: `not_requested`, `completed`, `failed`, `rejected`.

A task score survives a process-review failure. A missing or failed score never
turns execution into a fabricated success. `rank_eligible` is true only for an
independently computed score with a declared split; BabyLM's framework
self-report stays `rank_eligible: false`.

## Artifacts and selection

`artifacts` maps `workspace/...` relative paths to size and SHA-256. The
`selection` block records `selected_experiment_id`, the selected
`prediction_artifact`, and whether the runner verified both against the trace.

PsyDefDetect accepts exactly one of `predictions.jsonl` / `submission.csv`; two
files is an ambiguity error. TDC requires `predictions.csv` for a formal score
and keeps `validation_predictions.csv` as a separate validation-only result.
ARC's official score reads `<dataset>/scoring`; the framework only sees
`visible-validation` and the scoring partition is never mounted into its
container.

## Compatibility

Legacy run directories remain readable. The judge resolves identity from this
manifest first, then a matching batch `summary.json`, then an explicit legacy
directory pattern. If none of those proves the identity, it reports an
insufficient source instead of guessing.