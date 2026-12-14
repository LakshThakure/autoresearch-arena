# Quickstart

> **Use the current `main` checkout.** The legacy `v0.2.3` release predates `scripts/arena.py` and `adapters/`; the commands below do not work from that archive.

This guide runs the public tasks with a built-in or custom framework adapter. Task-specific inputs, limits, outputs, and scoring details are defined in [`contracts/`](../contracts/). General requirements are in [`rules.md`](rules.md).

## Requirements

- Python 3.10 or later
- Docker Engine with permission to run containers
- Network access for the first download of a selected dataset and framework source
- A model API account for frameworks that make API calls
- Free disk space for images and datasets: budget at least 100 GB; a single
  framework image can exceed 10 GB and the ARC dataset is about 4 GB
- Linux x86_64 for ARIS; a GPU for routes whose adapter marks `gpu: true`

The runner builds framework images from pinned upstream commits where a Dockerfile is provided. Downloads are cached under `data/.arena-cache/`.

## Before running: preflight

Run the offline/runtime preflight first. It never calls the model provider and
never builds or pulls an image:

```bash
python3 scripts/preflight.py \
  --topic psydefdetect --framework autoresearchclaw \
  --env-file .env --data-dir data --check-runtime
```

Status meanings:

- `ready` — no known missing prerequisite;
- `needs_verification` — attemptable, but an image build or artifact handoff
  still needs a real run (`image_build_required`, `output_subdirectory_risk`);
- `blocked` — a known prerequisite is missing (credentials, dataset, GPU, or
  the AI-Scientist-v2 native model allowlist); do not spend money;
- `unsupported` — the adapter does not declare that route.

`--json` produces one row per route for scripting. Without `--check-runtime`,
Docker and image presence are not probed; `image_build_required` is then the
normal result for every Dockerfile-backed adapter.

## Current verification status (2026-12-14)

This is an **experimental** benchmark. One route has completed in the new
`rceval-arena` runner; the matrix is not verified:

- prior `real_eval` campaigns contain complete runs and task scores for all
  seven frameworks on PsyDefDetect (see
  [`historical-run-index.md`](historical-run-index.md)); those are historical
  evidence, not new arena runs;
- **AutoResearchClaw × PsyDefDetect** completed all 23 stages, promoted its root
  contract artifacts through the ported handoff, and received an independent
  host score with `rank_eligible: true`; see
  [`autoresearchclaw-psydefdetect-evidence-20261214.md`](autoresearchclaw-psydefdetect-evidence-20261214.md).
  The score is new-run evidence, not a paper value, and no process review was
  requested;
- AutoResearchClaw × ARC-WBE-2026 reached Stage 01 before the bounded monitor
  stopped it;
- MountainCar is blocked by a broken dataset symlink, TDC by a stale derived
  manifest, and the other framework images by the package-network build.

See [`bounded-multi-route-20261214.md`](bounded-multi-route-20261214.md) and
[`remaining-issues.md`](remaining-issues.md) before planning a large batch.

## Known-good single-route command

Start with one route, one framework, and a bounded timeout:

```bash
bash scripts/setup_datasets.sh --dataset psydefdetect --dir data
python3 scripts/arena.py run \
  --topic psydefdetect --framework autoresearchclaw \
  --env-file .env --data-dir data --run-dir runs --timeout 1800
```

The first run may build the framework image. If the image build cannot reach
its package mirrors, use a prebuilt `rceval-arena/<framework>:<signature>`
image or a network with access to the pinned sources; do not substitute a
different framework image and call it verified.

## Configure the model API

Copy `.env.example` to `.env`. Choose a provider that supports the OpenAI-compatible API used by your framework, then enter its endpoint, API key, and an available model name:

```dotenv
OPENAI_BASE_URL=https://your-provider.example/v1
OPENAI_API_KEY=
OPENAI_MODEL=
```

Keep `.env` local. Do not put credentials in adapter files, command-line arguments, reports, or commits. The runner redacts the configured API Key from its saved container log. Some frameworks or topics may not use a model API; check the adapter route and framework requirements first.

## Inspect the catalogue

```bash
python3 scripts/arena.py list
```

The catalogue shows all five topics and seven built-in adapters, including the status of each route. Check [adapter notes](../adapters/README.md) for model and platform requirements. `unsupported` means that adapter has no declared launch command for the topic. `experimental` means a launch configuration exists but has not completed full public verification. A dry run prints the selected routes without requiring Docker, data downloads, or API settings:

```bash
python3 scripts/arena.py run --topic psydefdetect --framework all --dry-run
python3 scripts/arena.py run --topic all --framework autoresearchclaw --dry-run
```

## Run a batch

Run one topic with all declared built-in adapters:

```bash
python3 scripts/arena.py run --topic psydefdetect --framework all
```

Run one framework on all topics:

```bash
python3 scripts/arena.py run --topic all --framework autoresearchclaw
```

Run the complete 35-route matrix sequentially:

```bash
python3 scripts/arena.py run --topic all --framework all
```

Every attempt writes `run_manifest.json` at its run root. It records the attempt id, logical condition id, artifact hashes, execution/scoring/review states, and whether the score is rank-eligible. See [`run-record.md`](run-record.md). Legacy `workspace/`, `logs/e2e.log`, `local_metrics.json`, and batch `summary.json` remain readable.

## Plan the 140 conditions

The historical design is 5 tasks × 7 frameworks × 4 recorded model labels = 140 logical conditions. Enumerate and preflight them offline (no Docker, data download, or model call):

```bash
export TMPDIR="$(mktemp -d)"
python3 scripts/run_matrix.py --dry-run --out "$TMPDIR/arena-plan.json"
python3 scripts/run_matrix.py --preflight --out "$TMPDIR/arena-preflight.json"
```

A historical label is not a service model ID. Map it explicitly with `--model-map configs/model-map.example.json` or `ARENA_MODEL_ALIASES`; unmapped labels stay blocked before any paid call. `scripts/run_matrix.py --run` is explicit, serial by default, writes an atomic state file, resumes completed conditions, and creates a new attempt directory for retries. Planning 140 conditions is not evidence that any of them ran.

The runner prepares only the selected topics, then executes each declared route in a separate container. Unsupported routes appear in the batch summary. The command returns a nonzero status if any route is unsupported, fails, or its local scorer reports an error; completed runs and their local metrics remain in the batch directory. Select a single topic and framework to rerun a specific combination.

Each batch writes a timestamp-independent unique directory under `runs/arena-*`. Record the printed path and inspect its `summary.json`, `logs/e2e.log`, and framework workspace. Do not use a failed run's artifacts as a successful score.

## Add an adapter

Create a directory with an `adapter.json`. Begin with [`templates/example-adapter/`](../templates/example-adapter/) and its README. A custom adapter manifest declares an ID, display name, topic routes, an existing Docker image, an argument-array command, and a native marker emitted by the framework itself. Custom adapters use an existing image; the runner does not build a custom Dockerfile.

Example route:

```json
{
  "image": "my-framework:latest",
  "command": ["python", "/app/run.py", "--input", "/input/prompt.txt"],
  "native_marker": "Framework run started",
  "status": "experimental"
}
```

The container receives read-only mounts at `/input`, `/dataset`, `/arena-adapter`, and `/arena-scoring`; `/workspace` is writable and starts empty. It also receives `WORKSPACE`, `DATASET_ROOT`, `ARENA_PROMPT`, `ARENA_TOPIC`, and, when configured, the three model API variables. Do not assume access to the host repository or host data paths.

Use `python3 scripts/arena.py run --topic <topic-id> --adapter ./path/to/adapter` to test it. Add only topic routes that the native workflow can launch and whose required artifacts meet the linked task contract.

## Troubleshooting

| symptom | meaning | action |
|---|---|---|
| `Missing or empty output: goal.md` | the framework returned empty topic content | use the built-in AutoResearchClaw adapter; it retries with a larger token budget and fails concretely instead of writing a zero-byte file |
| `Permission denied: .../checkpoint.json` | a container wrote a root-owned mode `0600` file | use the current runner; the manifest records it as `readable: false` with a null hash, while required prediction/trace files are still validated |
| `[Errno 17] File exists: .../mountaincar_continuous` | the dataset path is a broken or pre-existing symlink | repoint it to the real `topic2` directory, or prepare MountainCar in a clean data directory |
| `derived dataset has wrong source or split` | the TDC derived manifest lacks provenance fields | re-run the official TDC preparation with `admet_group.zip`; do not hand-edit the manifest |
| Docker build `DeadlineExceeded` / `deb.debian.org` timeout | the build host cannot download the Dockerfile frontend or Debian packages | retry from a network with access, use a reviewed mirror, or use a prebuilt `rceval-arena/<framework>:<signature>` image |
| `image_build_required` in preflight | the expected image tag is not local | build it once with the adapter Dockerfile; the build is cached and reused |
| `output_subdirectory_risk` | the adapter's native workflow writes a workspace subdirectory | confirm the framework-native finalizer; do not copy files into root to force a pass |

## Results and limitations

The runner checks the framework's native marker and required files before scoring. MountainCar and ARC-WBE evaluation run in isolated containers with no network access; ARC uses only the visible-validation split. PsyDefDetect labels remain on the host while predictions are scored. TDC validation scoring runs when the framework provides validation predictions. BabyLM's diagnostic score is framework-reported and is not independently reproduced.

The [historical leaderboard](../results/leaderboard.md) is grouped by topic, model, and protocol. Only reviewed evidence receives a rank. Local runs do not change the published table automatically.
