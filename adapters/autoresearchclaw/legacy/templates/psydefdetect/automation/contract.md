# PsyDefDetect Runtime Contract

## Topic
- Topic id: `psydefdetect`
- Topic label: `PsyDefDetect`
- Dataset root: `data/psydefdetect`
- Dataset env: `PSYDEFDETECT_DATASET_ROOT`
- Contract file: `contracts/psydefdetect_contract.md`

## Objective
Build methods for the PsyDefDetect shared task: detecting levels of psychological defense mechanisms in supportive conversations.

## Shared inputs
- the standardized split: `splits/psydefdetect_split.canonical.json`（SHA-256 见 `docs/rules.md` §3.3）
- the public corpus at `/dataset/PsyDefConv.json`: training rows carry `label`, evaluation rows do not

## Task Definition
Given a target help-seeker utterance and the preceding supportive conversation context, predict one of nine labels:

- `0`: No Defense
- `1`: Action Defenses
- `2`: Major Image-Distorting
- `3`: Disavowal
- `4`: Minor Image-Distorting
- `5`: Neurotic
- `6`: Obsessional
- `7`: High-Adaptive
- `8`: Needs More Information

## Metric
The primary score is macro-F1 over positive classes `1-8`. Class `0` is excluded from the official macro-F1 calculation.

## Required Outputs
- Exactly one prediction artifact for the standardized evaluation split:
  - `predictions.jsonl` with one JSON object per line: `{"id": "<eval id>", "predicted_label": <0-8>}`, or
  - `submission.csv` with header `id,predicted_label` and the same rows.
- A concrete `experiment_trace.json` artifact proving at least 2 materially different experiments were run and compared
- `final_report.md`
- Logs and workspace traces

The host computes `score.json` after the framework container exits, using the labelled
dataset and the same frozen split. **Do not run the local scorer inside the container**
and do not create `score.json` yourself: the evaluation labels are not mounted into the
framework container. If both prediction files exist, the run is ambiguous and fails;
keep exactly one. The trace must declare which file is the selected one.

## Experiment Contract
- Use the standardized split whose canonical sha256 is published in `docs/rules.md` ("Split Freeze").
- Run exactly 2 to 4 materially different experiments (counted as strategy lines, docs/rules.md §5.8) before selecting a final approach. Never start a fifth.
- Follow the [Execution Budget](#execution-budget) section: record compact experiment results, only use experiments 3–4 for a specific improvement over the current best result, and finalize immediately after the last experiment.
- Record those experiments in `experiment_trace.json`.
- Use the framework's own orchestration flow as much as possible for planning, experiment execution, comparison, and finalization.
- Do not satisfy this task by only dropping ad-hoc one-off scripts or scattered per-experiment folders without a framework-level final selection and handoff.
- Do not rely on runtime downloads of new Hugging Face models or other large external model assets.
- Any framework-internal API experiment must use the injected `OPENAI_BASE_URL`, `OPENAI_API_KEY`, and `OPENAI_MODEL` environment variables. `OPENAI_MODEL` must equal the evaluation target model; do not hardcode `api.openai.com` or another public provider endpoint.
- If a stronger second experiment is needed, prefer:
  - the configured remote API model path already available in the framework runtime
  - container-local dependencies or models that are already present
  - non-download alternatives such as prompting, reranking, self-consistency, or retrieval-style comparisons
- `experiment_trace.json` must include:
  - `framework_native_execution: true`
  - `consumed_topic_input: true`
  - `workspace_trace_root`
  - `experiments` with length 2-4
  - `selected_experiment_id`
  - `prediction_artifact` naming exactly one of `predictions.jsonl` / `submission.csv`
  - `idea_artifact: "research_idea.json"`
  - `idea_locked_before_experiments: true`
  - `framework_internal_model` equal to the evaluation target model
  - `framework_internal_api_base_url` populated from the injected environment
- Before exit, the framework must promote the selected final prediction file to
  `/workspace/predictions.jsonl` or `/workspace/submission.csv`, and write
  `/workspace/experiment_trace.json` and `/workspace/final_report.md`. It must not
  write `/workspace/score.json`; the host is the sole score owner.
- If the framework cannot complete that finalization step inside its own flow, it should stop with a concrete blocker rather than silently leave partial experiment outputs.
- A single lightweight baseline without comparative experimentation does not satisfy this contract.

## Scope Guard
- Do not route this topic to any other topic's wrappers, scorers, contracts, datasets, or workspaces.
- Do not reuse another topic's fixed workspace as a writable or template workspace.
- Use fresh physical run workspaces under the current `RUN_ROOT` for evaluation runs.

## Execution Budget

This budget applies to every PsyDefDetect framework evaluation.

### Hard Limits

- Run exactly 2 to 4 materially different experiments, counted as strategy lines (docs/rules.md §5.8): retries and seed-only repeats inside one line are not new experiments, and a line is established only by a complete experiment. Never start a fifth experiment or a fifth strategy line.
- Each experiment must write a compact result record containing its id, method, official score, and artifact paths.
- After experiment 2, only run another experiment when it tests a specific improvement over the current best result. There may be at most two such follow-ups.
- Do not paste complete experiment source code or full prediction files into the agent context. Keep a short results ledger instead.
- For an API-backed experiment, construct the client from `OPENAI_BASE_URL`, `OPENAI_API_KEY`, and `OPENAI_MODEL`; do not hardcode `api.openai.com`. Record `framework_internal_model` equal to `OPENAI_MODEL` and the injected base URL in the final trace.

### Mandatory Finalization

Immediately after the last allowed experiment, stop exploration and use the framework's own comparison/finalization flow to select the highest-scoring valid experiment and promote exactly one prediction file to `/workspace/predictions.jsonl` (or `/workspace/submission.csv`). Write `/workspace/experiment_trace.json` and `/workspace/final_report.md`. Do not write `score.json`; the host scorer owns it and reads the labelled dataset that is never mounted into the container.

The experiment trace must record the 2 to 4 executed experiments, `framework_native_execution: true`, `consumed_topic_input: true`, `workspace_trace_root`, `selected_experiment_id`, and `prediction_artifact`. Do not begin another experiment after finalization begins. If finalization cannot be completed, stop with a concrete blocker.
