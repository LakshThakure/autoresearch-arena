# Historical evidence inventory

Source of truth: [`website/data/runs.json`](../website/data/runs.json) (snapshot
`2026-10-15`, paper data version `2026-10-30`) and
[`results/historical-evidence.json`](../results/historical-evidence.json). The
public index records **hashes and record ids**, not the original run directories.
No file in this repository contains enough material to recompute a historical
score.

## What the public index proves

| item | count |
|---|---|
| design cells | 140 |
| cells with a published value | 125 |
| cells without a value | 15 |
| reviewed evidence: `verified` | 35 |
| reviewed evidence: `self_reported` | 13 |
| reviewed evidence: `unverified` | 77 |
| reviewed evidence: `missing` | 15 |

The resolved source-role counts are:

| task | official resolved / unresolved / ambiguous | trajectory resolved / unresolved | judge resolved / unresolved |
|---|---|---|---|
| ARC-WBE-2026 | 26 / 2 / 0 | 27 / 1 | 28 / 0 |
| BabyLM-10M | 22 / 6 / 0 | 25 / 3 | 28 / 0 |
| MountainCar-Continuous | 24 / 4 / 0 | 26 / 2 | 28 / 0 |
| PsyDefDetect | 25 / 2 / 1 | 25 / 3 | 28 / 0 |
| TDC-ADMET-Tox | 27 / 1 / 0 | 27 / 1 | 25 / 3 |
| **total** | **124 / 15 / 1** | **130 / 10** | **137 / 3** |

`official resolved + ambiguous = 125`, matching the published values.

## Server files that are absent

The public index names two derived source files. Neither is in this checkout:

| expected path | purpose | affected scope |
|---|---|---|
| `generated/english/tables.json` (sha256 `1ed521107ec18f1b0db1df5351f319d19694d8ef6acb9e368130a461fc8b1c2c`) | generated paper tables used to render the frozen matrix | all 140 cells; needed to verify table generation only |
| `results/snapshots/server-paper-20261025T105508Z/paper/experiments_20261019/source_provenance.json` (sha256 `6837e2c4ffd3afaf5019cf62e8fc6774f564d4fbe8a31fc165b04a52b777aafe`) | maps cells to source records and hashes | all 140 cells; needed to audit identity and final-artifact binding |

Per-cell originals are referenced by record id in `runs.json`, but the archive
root is not published. The expected private layout is:

```text
<snapshot-root>/<recordId>/fullrun_manifest.json
<snapshot-root>/<recordId>/workspace/experiment_trace.json
<snapshot-root>/<recordId>/workspace/score.json
<snapshot-root>/<recordId>/workspace/local_metrics.json
<snapshot-root>/<recordId>/workspace/environment.json
<snapshot-root>/<recordId>/workspace/PROVENANCE.json
<snapshot-root>/<recordId>/logs/e2e.log
<snapshot-root>/<recordId>/process_review.json        # if a process score is claimed
```

Use the `recordId` and `evidenceHashes` in `runs.json` to match a file; do not
reconstruct content from a hash.

| absent file category | purpose | affected cells |
|---|---|---|
| `fullrun_manifest.json` | code revision, image, dataset and artifact fingerprints | 140 (124 official resolved, 1 ambiguous, 15 unresolved) |
| `workspace/experiment_trace.json` | experiment sequence and selected result | 140 (130 resolved, 10 unresolved) |
| `workspace/score.json` or official score artifact | task score and scorer provenance | 125 published values (124 resolved + 1 ambiguous); 15 have no score |
| `workspace/local_metrics.json` | validation or host-side diagnostics | all cells with a secondary metric; not independently enumerated here |
| `logs/e2e.log` | native execution evidence | all cells claiming native execution |
| `process_review.json` | six process dimensions and judge provenance | 140 (137 resolved, 3 unresolved) |
| `workspace/environment.json`, `PROVENANCE.json` | reproduction environment and submission metadata | all cells claiming reproduction |

## What can and cannot be claimed

- **Can:** re-render `results/leaderboard.md`, `results/leaderboard.zh-CN.md`,
  and `results/leaderboard.csv` from the frozen `website/data/leaderboard.json`.
  `python3 scripts/render_leaderboard.py --check` proves the table generation is
  reproducible.
- **Cannot:** recompute an individual historical score. That needs the original
  prediction/solution artifact, the exact dataset partition, the scorer version,
  and the protocol. A hash alone is not evidence of the content.
- **Cannot:** infer the 15 missing values from sibling cells or from a different
  task/protocol.
- **Cannot:** treat a new community run as a reproduction of a historical value
  unless the task, framework, model mapping, data partition, scorer, and budget
  all match and the evidence above is present.

## Next commands

```bash
# Re-render and verify the frozen public tables (no server archive needed)
python3 scripts/render_leaderboard.py
python3 scripts/render_leaderboard.py --check

# Show what the public index records for each cell
python3 - <<'PY'
import json
for row in json.load(open("website/data/runs.json"))["items"]:
    print(row["id"], row["source"])
PY
```

To close the gaps, the project owner must provide the private snapshot root
above (or the equivalent authorized archive) plus permission to read it. Do not
commit private run directories, credentials, or restricted raw data. Publish
only the inventory and redacted hashes.