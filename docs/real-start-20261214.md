# Real run start — 2026-12-14

Scope: **one** route, AutoResearchClaw × PsyDefDetect, with the locally
configured service model. No batch, no other framework, no other topic. The
historical model labels were not used.

## Environment used

- Docker server 29.3.1, Linux x86_64, NVIDIA RTX PRO 5000 72 GB.
- Built image `arena-autoresearchclaw:ea77ec19fefe` (pinned upstream commit
  `ea77ec19fefe9198ac1364d2cdb4f9e928cf0705`).
- PsyDefDetect corpus SHA-256
  `88d55e1ae6f4653661baa795166ef103f5439f4d6720b1767c3be7bbc3904ad7`,
  matching the frozen split.
- A local `.env` supplied the provider endpoint/key; the service model name is
  omitted from this public note. No key, endpoint, raw log, or run directory is
  committed.

## What happened

The runner prepared the dataset, mounted only the visible corpus, started the
built-in AutoResearchClaw container, and the native framework process began:

```text
Preflight check... OK - model <configured-service-model> responding
[rc-...] Stage 01/23 TOPIC_INIT — running...
[rc-...] Stage 01/23 TOPIC_INIT — FAILED (29.9s) — Missing or empty output: goal.md
Pipeline complete: 0/1 stages done, 1 failed
```

The framework exited by itself; no container remains. The run directory records:

- `run_manifest.json`: `execution.state = failed`, `scoring.state = not_run`;
- `logs/e2e.log`: the native stdout/stderr above;
- `workspace/native-artifacts/stage-01/decision.json`: `status=failed`,
  `error="Missing or empty output: goal.md"`;
- `workspace/native-artifacts/stage-01/goal.md`: zero bytes;
- `workspace/native-artifacts/pipeline_summary.json`: `stages_failed=1`;
- no `score.json`, `experiment_trace.json`, `predictions.jsonl`, or
  `process_review.json` was produced.

The run root is outside the repository:
`workspaces/arena-real-start-20261214/runs/<batch>/psydefdetect--autoresearchclaw/`.
Raw run directories and logs must not be committed to Git.

## Two real findings

1. **AutoResearchClaw finalizes under `workspace/native-artifacts/`**, while the
   arena contract and runner require root-level contract artifacts. The
   preflight warning `output_subdirectory_risk` was correct. A successful
   stage would still need a framework-native finalizer or an adapter handoff to
   root; the runner must not fabricate those files.
2. **Stage 01 produced an empty `goal.md`** after the model preflight succeeded.
   This is a framework-side failure (or an input/format incompatibility), not a
   scoring result. It must be diagnosed by AutoResearchClaw or with an
   authorized follow-up run; the empty file must not be patched by the runner.

## Follow-up fix (offline, not yet re-run)

The adapter now applies `adapters/autoresearchclaw/topic_init_patch.py` at
container start. It mirrors the upstream `code_generation` R13-3 pattern:

- the first `topic_init` call uses at least 8192 tokens;
- empty content is retried once with 32768 tokens;
- if the retry is still empty, the stage raises a concrete
  `empty goal after retry` error instead of writing a zero-byte `goal.md`.

The patch was exercised against the real pinned framework source inside the
image with a fake LLM: first empty → retry budget `[8192, 32768]` → non-empty
goal; both empty → explicit error and no `goal.md` file. Unit coverage:
`tests/test_autoresearchclaw_patch.py` (4 tests). This fix has **not** been
verified by another paid run.

## Evidence level

| claim | result |
|---|---|
| real container and native framework process started | **yes** |
| model endpoint responded during framework preflight | **yes** (framework-reported) |
| real run completed | **no** (Stage 01 failed) |
| formal task score | **no** |
| six-dimensional process review | **no** |
| paper result reproduction | **no** |

This is a bounded startup attempt, not a completed research run. Token usage and
cost were not available from the framework log; they are left blank rather than
estimated. No further paid run was started after this attempt.