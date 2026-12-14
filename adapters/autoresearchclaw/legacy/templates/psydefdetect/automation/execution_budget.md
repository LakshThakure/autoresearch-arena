# PsyDefDetect Execution Budget

This budget applies to every PsyDefDetect framework evaluation.

## Hard Limits

- Run exactly 2 to 4 materially different experiments, counted as strategy lines. Retries and
  seed-only repeats inside one line are not new experiments. Never start a fifth experiment.
- Each experiment must write a compact result record containing its id, method, internal
  validation result, and artifact paths.
- After experiment 2, only run another experiment when it tests a specific improvement over
  the current best result. There may be at most two such follow-ups.
- Do not paste complete experiment source code or full prediction files into the agent context.
  Keep a short results ledger instead.
- Do not read, require, fabricate, or assert labels for evaluation rows. Evaluation labels are
  not mounted in the container; the host computes the official score after the container exits.
- For an API-backed experiment, construct the client from `OPENAI_BASE_URL`, `OPENAI_API_KEY`,
  and `OPENAI_MODEL`; do not hardcode `api.openai.com`. Record `framework_internal_model`
  equal to `OPENAI_MODEL` and the injected base URL in the final trace.

## Mandatory Finalization

Immediately after the last allowed experiment, stop exploration and use the framework's own
comparison/finalization flow to select the best valid experiment using a deterministic
train-internal validation criterion. Promote exactly one prediction file to
`/workspace/predictions.jsonl` (or `/workspace/submission.csv`). Write
`/workspace/experiment_trace.json` and `/workspace/final_report.md`.

Do **not** write `/workspace/score.json`; the host scorer owns it. Do not begin another
experiment after finalization begins. If finalization cannot be completed, stop with a concrete
blocker.