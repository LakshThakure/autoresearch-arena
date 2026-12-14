# Model compatibility matrix

The matrix is the historical design **5 tasks × 7 frameworks × 4 recorded model
labels = 140 logical conditions**. The four display labels are read from
[`results/leaderboard.csv`](../results/leaderboard.csv); this document calls
them **M1–M4** because a display label is not a service model ID. The scheduler
maps them only through an explicit `--model-map` or `ARENA_MODEL_ALIASES`
entry.

## Current evidence level

| claim | status |
|---|---|
| routes declared by the seven built-in adapters | 35 |
| prior `real_eval` complete runs | **yes** for all seven frameworks on PsyDefDetect and several other tasks; see [`historical-run-index.md`](historical-run-index.md) |
| routes with a fresh end-to-end run in this work | **1 route**: AutoResearchClaw × PsyDefDetect; see [`autoresearchclaw-psydefdetect-evidence-20261214.md`](autoresearchclaw-psydefdetect-evidence-20261214.md) |
| routes with a real framework start | **4 route starts**: AutoResearchClaw × PsyDefDetect (completed), AutoResearchClaw × ARC-WBE-2026, and one EvoScientist prebuilt-runtime smoke (not an official adapter run) |
| conditions enumerable offline | 140 |
| conditions with a local service-model mapping | 0 for the historical M1–M4 labels (no map supplied); the completed route used an explicitly supplied service model |
| conditions attempted with a real model | **1 condition** completed and scored (PsyDefDetect × AutoResearchClaw); earlier attempts on the same condition plus 2 additional route smoke starts are not counted as success |
| conditions with an independent formal score | **1** (`independent_score`, `host_scorer`, `rank_eligible: true`, score `0.11975784520844131`) |
| conditions comparable to the paper | **0** — the new run is not a mapped historical model label and its score is not a paper value |

All 35 routes remain `experimental`. A route declaration, a dry-run, or an
offline preflight is not evidence that the route works.

## Route probe for PsyDefDetect (2026-12-14)

A live preflight (`scripts/preflight.py --topic psydefdetect --framework all
--check-runtime`) produced this state on the maintained host:

| framework | status | blocker |
|---|---|---|
| AutoResearchClaw | completed | independent host score, `rank_eligible: true`; no blocker |
| AI-Researcher | needs verification | adapter runtime image not cached; native finalizer still uses a workspace subdirectory |
| AI-Scientist-v2 | blocked | native LLM/VLM allowlist requires a reviewed vision model; runtime image not cached |
| ARIS | needs verification | adapter runtime image not cached |
| DeepScientist | needs verification | adapter runtime image not cached; native finalizer still uses a workspace subdirectory |
| Dr. Claw | needs verification | adapter runtime image not cached |
| EvoScientist | needs verification | adapter runtime image not cached |

The adapter images must be built from their pinned Dockerfiles. On this host the
registry connection timed out while fetching the shared `uv` base image, so the
builds did not run. Prebuilt `*:runtime-ready` images exist locally, but they
are framework-independent or older builds and do not contain the pinned
`/opt/framework` checkout, so they are not substitutes for the adapter images.
AI-Scientist-v2 additionally remains blocked until a vision-capable model from
its native allowlist is authorized; do not rename another model to bypass it.

This is an environment/build result, not a framework success or failure.

## Framework constraints

| framework | task routes | model / platform constraint | offline preflight result |
|---|---|---|---|
| AI-Researcher | 5 | OpenAI-compatible model; service mapping required | blocked until M1–M4 are mapped and credentials exist |
| AI-Scientist-v2 | 5 | native LLM + VLM allowlist accepts only `gpt-4o-2024-05-13`, `gpt-4o-2024-08-06`, `gpt-4o-mini-2024-07-18`; historical labels are not service IDs | 20 conditions blocked on model identity until a reviewed vision-capable mapping is supplied |
| ARIS | 5 | upstream release binary is Linux x86_64 only | on non-x86_64 hosts, 20 conditions blocked; on x86_64, model mapping and credentials still required |
| AutoResearchClaw | 5 | OpenAI-compatible model; BabyLM route requires a GPU; service mapping required | **PsyDefDetect route completed** (23/23 stages, independent host score, `rank_eligible: true`) with an authorized service model; ARC-WBE-2026 reached Stage 01; BabyLM, TDC, and MountainCar remain unverified in the new runner |
| DeepScientist | 5 | OpenAI-compatible model; service mapping required | blocked until M1–M4 are mapped and credentials exist |
| Dr. Claw | 5 | OpenAI-compatible model; service mapping required | blocked until M1–M4 are mapped and credentials exist |
| EvoScientist | 5 | OpenAI-compatible model; BabyLM route requires a GPU; service mapping required | built-in image build is blocked by the package network; a prebuilt-runtime smoke started and made model calls but produced no contract artifacts (repeated text stream) |

The preflight distinguishes:

- `ready` — every known prerequisite is present;
- `needs_verification` — attemptable, but an image/dataset/account check remains;
- `blocked` — a known prerequisite is missing; do not spend money;
- `unsupported` — the adapter does not declare the route.

Preflight never contacts a provider and never claims an account works. A blocked
condition is re-evaluated on the next resume; it does not consume API budget.

## Task-level constraints

| task | formal-score constraint | what remains blocked without server materials |
|---|---|---|
| ARC-WBE-2026 | official scorer reads the host-only `scoring` partition; the framework sees only `visible-validation` | image, data download, Docker, and authorized scorer runtime |
| TDC-ADMET-Tox | host scorer needs `private/test_labels.csv`; `predictions.csv` is required for a formal score | archive, hidden labels, Docker |
| PsyDefDetect | host scorer accepts exactly one of `predictions.jsonl` / `submission.csv` | dataset download and Docker |
| MountainCar-Continuous | pinned evaluator and exactly five `config*.pkl` checkpoints | dataset, Docker CPU runtime |
| BabyLM-10M | framework self-report only; `rank_eligible=false`; independent evaluation is future work | training corpus and a model runtime |

## How to produce the live matrix

```bash
export TMPDIR="$(mktemp -d)"
python3 scripts/run_matrix.py --dry-run --out "$TMPDIR/arena-plan.json"
python3 scripts/run_matrix.py --preflight --out "$TMPDIR/arena-preflight.json"

# after supplying a reviewed local mapping and credentials
python3 scripts/run_matrix.py --preflight \
  --model-map /path/to/reviewed-model-map.json --check-runtime \
  --out "$TMPDIR/arena-preflight-live.json"
```

`--preflight` reports counts by status and one row per condition. `--run`
creates a fresh attempt directory for every try and never reuses a historical
score. Expanding the plan to 140 rows is **not** 140 valid runs.

## Missing evidence needed for a stronger claim

1. The authorized historical service model ID behind each display label M1–M4,
   with the service-returned model name and endpoint class (public/private).
2. For AI-Scientist-v2, evidence that the mapped service model supports both the
   native chat and VLM paths.
3. An x86_64 Linux host with Docker for ARIS.
4. Dataset downloads, image builds, and an authorized model budget.
5. A real run, an independent score, and a same-attempt process review for any
   route that is to be called verified.