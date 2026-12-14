# Release candidate draft — v0.3.0-rc1

Status: **candidate only; not published**. No tag, GitHub Release, website
deploy, or package upload has been performed. Publication requires the project
owner's authorization.

## Why this candidate exists

The legacy `v0.2.3` package predates `scripts/arena.py` and `adapters/`. A reader
who downloads that archive cannot run the five-task runner, the 35-route
catalogue, or the 140-condition matrix described in the current documentation.
This candidate is built from the `fix/arena-community-repro` candidate branch
commit recorded in `dist/release-manifest.json`; it is not merged or published.

## Candidate contents

- 7 built-in adapter manifests and their launch code
- 5 task contracts
- frozen split manifests with SHA-256
- `scripts/arena.py`, `scripts/preflight.py`, `scripts/run_matrix.py`,
  `scripts/run_record.py`
- host-side scoring code, including TDC private-label preparation
- judge prompts and the independent `process_review.json` writer
- English and Chinese README/quickstart
- `docs/run-record.md`, `docs/model-compatibility-matrix.md`,
  `docs/historical-evidence-inventory.md`, and the reproduction report

## Build and verification

```bash
python3 scripts/build_release.py --out-dir dist --version 0.3.0-rc1
```

The builder:

1. reads Git-tracked files (never private runs or local data);
2. writes `autoresearch-arena-0.3.0-rc1.zip` and `.tar.gz`;
3. extracts the ZIP without `.git` and runs `arena.py list`, the 35-route
   dry-run, and `validate_schemas.py --all-repo`;
4. writes `dist/SHA256SUMS` and `dist/release-manifest.json` with
   `published: false`.

Check the manifest before sharing. A successful offline extraction is **not** an
end-to-end research run.

## Upgrade notes

- Use the current `main` checkout or this candidate; do not follow the old
  `v0.2.3` commands.
- Run `python3 scripts/arena.py list` and a `--dry-run` first.
- Read `docs/remaining-issues.md` before purchasing API capacity. Historical
  display labels need an explicit service-model mapping.
- Run `scripts/run_matrix.py --preflight` without credentials to see which
  conditions are blocked before spend.
- Keep `.env`, model maps with private endpoints, `data/`, and `runs/` out of
  Git.

## Known limitations

- One bounded real-start attempt was made (AutoResearchClaw × PsyDefDetect); it
  failed at Stage 01 with an empty `goal.md`, so there is no completed real run
  or formal score for this candidate.
- No historical score was recomputed; only table rendering is reproducible.
- The private paper snapshot root is not included.
- ARIS is x86_64-only; AI-Scientist-v2's native model allowlist remains in force.
- BabyLM is framework self-reported and not rank-eligible.
- 15 historical cells remain missing.

## Rollback

Use the previous published tag/commit recorded by the project owner. This
candidate does not rewrite tags or release attachments. Removing `dist/` and
checking out the prior commit restores the source state; historical results are
untouched.

## Publication checklist (owner)

- [ ] Re-run the full offline acceptance commands on the candidate commit.
- [ ] Confirm `git status` is clean and the allowlist/release gate passes.
- [ ] Review the candidate manifest and `docs/remaining-issues.md`.
- [ ] Decide whether an authorized real run is required before publication.
- [ ] Build the final archive from the candidate commit; record SHA-256.
- [ ] Publish only after explicit approval; do not include private runs or keys.