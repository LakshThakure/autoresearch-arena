# Real run start — 2026-12-14

Scope: **one** route, AutoResearchClaw × PsyDefDetect, with the locally
configured service model. No batch, no other framework, no other topic. The
historical model labels were not used. A second bounded follow-up used the
Bianxie endpoint (`https://api.bianxie.ai/v1`) with the configured service
model to verify the empty-goal patch.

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

## Follow-up fix and real-model verification

The adapter now applies `adapters/autoresearchclaw/topic_init_patch.py` at
container start. It mirrors the upstream `code_generation` R13-3 pattern:

- the first `topic_init` call uses at least 8192 tokens;
- empty content is retried once with 32768 tokens;
- if the retry is still empty, the stage raises a concrete
  `empty goal after retry` error instead of writing a zero-byte `goal.md`.

The patch was first exercised against the real pinned framework source inside
the image with a fake LLM: first empty → retry budget `[8192, 32768]` →
non-empty goal; both empty → explicit error and no `goal.md` file. Unit
coverage: `tests/test_autoresearchclaw_patch.py` (4 tests).

A second bounded real attempt on 2026-12-14 used the Bianxie endpoint and the
configured service model. The native framework log records:

```text
Stage 01/23 TOPIC_INIT — done (48.0s) → goal.md, hardware_profile.json
Stage 02/23 PROBLEM_DECOMPOSE — done (39.9s) → problem_tree.md
Stage 03/23 SEARCH_STRATEGY — done (28.4s) → search_plan.yaml, sources.json, queries.json
Stage 04/23 LITERATURE_COLLECT — running...
S2 circuit breaker TRIPPED after 3 consecutive 429s...
```

`workspace/native-artifacts/stage-01/goal.md` is **13,296 bytes**
(SHA-256 `4e59f43833064615affb812d01419fac026ddb3dfdfa1587fd1858f368534538`),
not zero bytes. Stage 04 was still in Semantic Scholar rate-limit cooldown
when the monitor stopped the run at its nine-minute bound; the run is recorded
as `interrupted`, not completed. No prediction, trace, score, or review exists.

### New runner finding: unreadable container artifact

The framework writes `workspace/native-artifacts/checkpoint.json` as
root-owned mode `0600`. The host runner could not read it while updating the
run manifest, so the interruption handler raised `PermissionError: [Errno 13]`
instead of recording `interrupted`. The runner now records an unreadable
artifact as `{"readable": false, "sha256": null, "reason":
"permission_denied"}` and continues; required prediction/trace artifacts are
still read and validated separately, so this is not a validation bypass.
Regression coverage:
`tests/test_arena_contracts.py::test_unreadable_artifact_is_recorded_not_fatal`
and `::test_manifest_update_survives_unreadable_container_artifact`.

The batch `summary.json` was written by the pre-fix runner and still records
`failed` with the `PermissionError`; it was not edited. The run manifest was
updated with the fixed runner to `execution.state=interrupted` and the real
48-file artifact inventory, including the unreadable checkpoint entry.

## Evidence level

| claim | result |
|---|---|
| real container and native framework process started | **yes** |
| model endpoint responded during framework preflight | **yes** (framework-reported) |
| Stage 01 produced a non-empty `goal.md` | **yes** (13,296 bytes, Bianxie follow-up) |
| real run completed | **no** (bounded interruption during Stage 04) |
| formal task score | **no** |
| six-dimensional process review | **no** |
| paper result reproduction | **no** |

The Bianxie follow-up is a bounded verification of the topic-init patch, not a
completed research run. Token usage and cost were not available from the
framework log; they are left blank rather than estimated.