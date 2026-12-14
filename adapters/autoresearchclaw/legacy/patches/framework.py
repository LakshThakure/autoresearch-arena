"""Patches for ResearchClaw AutoResearchClaw framework.

1. PromptManager._load_extras: catch OSError for long extra_prompts text
2. _extract_multi_file_blocks: strip filename line from code content
   Bug: LLM outputs filename as first line of code. Strip it.
3. _code_generation.py: retry on validation failure with previous errors as context
"""
import re
from pathlib import Path
import subprocess as _sp
import sys

ROOT = Path("/workspace")

# ── Patch 1: _load_extras OSError ──────────────────────────────────────
targets = [
    ROOT / "researchclaw" / "prompts" / "manager.py",
    Path.cwd() / "researchclaw" / "prompts" / "manager.py",
    Path(__file__).resolve().parent.parent / "researchclaw" / "prompts" / "manager.py",
]

for mgr in targets:
    if mgr.exists():
        text = mgr.read_text(encoding="utf-8")
        old = """            candidate = Path(text).expanduser()
            if candidate.exists() and candidate.is_file():"""
        new = """            candidate = Path(text).expanduser()
            try:
                _exists = candidate.exists() and candidate.is_file()
            except OSError:
                _exists = False
            if _exists:"""
        if old in text:
            text = text.replace(old, new, 1)
            mgr.write_text(text, encoding="utf-8")
            print(f"[patch 1] Patched {mgr}: OSError in _load_extras caught")
            break
else:
    print("[patch 1] WARNING: manager.py not found, skipping")

# ── Patch 2: _extract_multi_file_blocks — strip filename line ──────────
helpers_targets = [
    ROOT / "researchclaw" / "pipeline" / "_helpers.py",
    Path.cwd() / "researchclaw" / "pipeline" / "_helpers.py",
]

for hlp in helpers_targets:
    if hlp.exists():
        text = hlp.read_text(encoding="utf-8")
        old = """            if fname and fname.endswith(".py"):
                files[fname] = code.strip()"""
        new = """            if fname and fname.endswith(".py"):
                _code = code.strip()
                # Strip filename/comment line if LLM put it as first line of code
                _first_line = _code.split('\\n', 1)[0].strip()
                if _first_line == fname or _first_line == f"# {fname}" or _first_line == f":{fname}" or (_first_line.startswith(':') and _first_line[1:].endswith('.py')):
                    _code = _code.split('\\n', 1)[1].strip() if '\\n' in _code else ''
                files[fname] = _code"""
        if old in text:
            text = text.replace(old, new, 1)
            hlp.write_text(text, encoding="utf-8")
            print(f"[patch 2] Patched {hlp}: filename line stripped from code")
            break
else:
    print("[patch 2] WARNING: _helpers.py not found, skipping")

# ── Patch 3: package the experiment deliverables the pipeline actually wrote ──
# _package_deliverables() resolves estimator.py and submission.json only from
# run_dir/ and /workspace/, but the experiment stages write them under
# stage-NN/experiment*/ and stage-NN/refine_sandbox*/_project_1/.  The handoff
# therefore never found them, the workspace root was left without
# estimator.py/submission.json, and ARC scoring failed closed with
# "missing framework-native ARC handoff artifacts before scoring".  Extend the
# candidate lists so the framework packages its own honest outputs unchanged.
# Order matters: the final refined experiment wins over earlier iterations and
# over the sandbox run copies.
runner_targets = [
    ROOT / "researchclaw" / "pipeline" / "runner.py",
    Path.cwd() / "researchclaw" / "pipeline" / "runner.py",
]

_runner_old = '''        "submission.json": [
            run_dir / "submission.json",
            Path("/workspace/submission.json"),
        ],
        "estimator.py": [
            run_dir / "estimator.py",
            Path("/workspace/estimator.py"),
        ],'''

_runner_new = '''        "submission.json": [
            run_dir / "submission.json",
            Path("/workspace/submission.json"),
            *[p for p in sorted(run_dir.glob("stage-*/refine_sandbox*/_project_1/submission.json"), reverse=True) if "_v" not in p.parts[-3]],
            *[p for p in sorted(run_dir.glob("stage-*/**/submission.json"), reverse=True) if "_v" not in p.parts[-3]],
        ],
        "estimator.py": [
            run_dir / "estimator.py",
            Path("/workspace/estimator.py"),
            *[p for p in sorted(run_dir.glob("stage-*/experiment_final/estimator.py"), reverse=True) if "_v" not in p.parts[-3]],
            *[p for p in sorted(run_dir.glob("stage-*/experiment_v*/estimator.py"), reverse=True) if "_v" not in p.parts[-3]],
            *[p for p in sorted(run_dir.glob("stage-*/experiment/estimator.py"), reverse=True) if "_v" not in p.parts[-3]],
            *[p for p in sorted(run_dir.glob("stage-*/**/estimator.py"), reverse=True) if "_v" not in p.parts[-3]],
        ],'''

for rn in runner_targets:
    if not rn.exists():
        continue
    text = rn.read_text(encoding="utf-8")
    if "experiment_final/estimator.py" in text:
        print(f"[patch 3] {rn} already patched")
        break
    if _runner_old in text:
        rn.write_text(text.replace(_runner_old, _runner_new, 1), encoding="utf-8")
        print(f"[patch 3] Patched {rn}: stage-dir estimator/submission candidates added")
        break
    print(f"[patch 3] WARNING: handoff candidate block not found in {rn}")
    break
else:
    print("[patch 3] WARNING: runner.py not found, skipping")

# ── Patch 4: strip the ACP model-metadata banner from LLM responses ────
# The ACP adapter prepends the ACP CLI diagnostic
#   "Model metadata for `<model>` not found. Defaulting to fallback metadata;
#    this can degrade performance and cause issues."
# to EVERY assistant message, with no separator before the real answer.  The
# framework concatenates that text into the response, so Stage 09 received a
# 124-character "YAML" response, every Stage-14 chart script started with the
# banner and died on a syntax error, and stage artifacts such as goal.md were
# written with the banner as their first line.  Strip that exact sentence,
# matching only the known banner text so real content is never removed.
acp_targets = [
    ROOT / "researchclaw" / "llm" / "acp_client.py",
    Path.cwd() / "researchclaw" / "llm" / "acp_client.py",
]

_acp_re_old = '_TOOL_RE = re.compile(r"^\\[tool\\]")'

_acp_re_new = '''_TOOL_RE = re.compile(r"^\\[tool\\]")

# ACP prepends this banner to every assistant message.  It is pure client
# noise, but AutoResearchClaw concatenates it into the response, which corrupted
# generated YAML and Python.  Match the known sentence only, so that real
# content is never stripped.  See patch 4 in patch_autoresearchclaw_framework.py.
_MODEL_METADATA_NOISE_RE = re.compile(
    r"Model metadata for `[^`\\n]*` not found\\. "
    r"Defaulting to fallback metadata; this can degrade performance "
    r"and cause issues\\.\\s*"
)'''

_acp_use_old = '''        if not raw_output:
            return ""
        lines: list[str] = []'''

_acp_use_new = '''        if not raw_output:
            return ""
        raw_output = _MODEL_METADATA_NOISE_RE.sub("", raw_output)
        lines: list[str] = []'''

for ac in acp_targets:
    if not ac.exists():
        continue
    text = ac.read_text(encoding="utf-8")
    if "_MODEL_METADATA_NOISE_RE" in text:
        print(f"[patch 4] {ac} already patched")
        break
    if _acp_re_old not in text or _acp_use_old not in text:
        print(f"[patch 4] WARNING: anchor text not found in {ac}")
        break
    text = text.replace(_acp_re_old, _acp_re_new, 1)
    text = text.replace(_acp_use_old, _acp_use_new, 1)
    ac.write_text(text, encoding="utf-8")
    print(f"[patch 4] Patched {ac}: ACP model-metadata banner stripped")
    break
else:
    print("[patch 4] WARNING: acp_client.py not found, skipping")

# ── Patch 5: bound the default socket timeout ────────────────────────────────
# The third-party `arxiv` client issues requests.Session().get(url) with no
# timeout of its own (the package contains no `timeout=` at all), so a single
# stalled arXiv/Fastly read blocks the whole pipeline forever: observed stuck at
# Stage 08 with an ESTABLISHED socket to a Fastly host, 0% CPU, no log growth and
# no new LLM turn for 10+ minutes.  Bound the process-wide default socket
# timeout so any socket created without an explicit timeout raises instead of
# hanging.  Calls that pass their own timeout are unaffected (every urllib call
# in researchclaw passes one, and the ACP agent transport is a subprocess pipe,
# not a socket).
cli_targets = [
    ROOT / "researchclaw" / "cli.py",
    Path.cwd() / "researchclaw" / "cli.py",
]

_cli_old = '''from typing import cast

from researchclaw.adapters import AdapterBundle'''

_cli_new = '''from typing import cast

import socket as _socket

# See patch 5 in patch_autoresearchclaw_framework.py: the third-party arxiv
# client opens sockets with no timeout, which can wedge the whole pipeline.
_socket.setdefaulttimeout(120)

from researchclaw.adapters import AdapterBundle'''

for cl in cli_targets:
    if not cl.exists():
        continue
    text = cl.read_text(encoding="utf-8")
    if "setdefaulttimeout" in text:
        print(f"[patch 5] {cl} already patched")
        break
    if _cli_old not in text:
        print(f"[patch 5] WARNING: anchor text not found in {cl}")
        break
    cl.write_text(text.replace(_cli_old, _cli_new, 1), encoding="utf-8")
    print(f"[patch 5] Patched {cl}: default socket timeout bounded to 120s")
    break
else:
    print("[patch 5] WARNING: cli.py not found, skipping")

# ── Patch 6: keep the official entry point alive through every refinement ─────
# The ITERATIVE_REFINE sub-prompt ("iterative_improve" in prompts/shared.py)
# tells the model to preserve condition names and the class hierarchy, but says
# nothing about the deliverable entry point.  Observed 2026-10-03: the first
# generated estimator.py had `class Estimator` and scored fine, then refinement
# passes 2-3 replaced it with a file that only defined per-condition classes
# (GaussianMomentPropagation, LayerMomentPrior, ...) and no `Estimator` /
# `build_estimator` at all.  The official adapter then found no candidate and the
# scorer failed closed (wrapper rc=43) after a five-hour run.  Spell the entry
# point out in the refinement prompt itself.
shared_targets = [
    ROOT / "researchclaw" / "prompts" / "shared.py",
    Path.cwd() / "researchclaw" / "prompts" / "shared.py",
]

_shared_old = '''            "You improve experiment projects and return valid executable Python code. "
            "Use ```filename:xxx.py format for each file."'''

_shared_new = '''            "You improve experiment projects and return valid executable Python code. "
            "Use ```filename:xxx.py format for each file. "
            "ALWAYS preserve the deliverables the topic requires; refinement must never "
            "rename, remove, move, or replace them. For the white-box estimation topic that "
            "means estimator.py keeps a class named exactly Estimator, instantiated with no "
            "arguments, or a factory function build_estimator() taking no arguments, whose "
            "object exposes predict(self, mlp) returning a real (mlp.depth, mlp.width) array. "
            "For the MountainCar topic that means /workspace/checkpoints/ keeps exactly five "
            "files named config-42-0.pkl through config-42-4.pkl, being the same configuration "
            "trained under seeds 0 to 4; no differently named or .pt checkpoint may replace "
            "them and no subdirectories may be used. The official scoring adapter imports "
            "estimator.py and the frozen evaluator loads those five checkpoints, so a run whose "
            "deliverables lost that shape scores nothing at all."'''

for sh in shared_targets:
    if not sh.exists():
        continue
    text = sh.read_text(encoding="utf-8")
    if "ALWAYS keep the framework deliverable entry point" in text:
        print(f"[patch 6] {sh} already patched")
        break
    if _shared_old not in text:
        print(f"[patch 6] WARNING: anchor text not found in {sh}")
        break
    sh.write_text(text.replace(_shared_old, _shared_new, 1), encoding="utf-8")
    print(f"[patch 6] Patched {sh}: refinement prompt keeps the official entry point")
    break
else:
    print("[patch 6] WARNING: prompts/shared.py not found, skipping")

# ── Patch 7: package an estimator.py that actually exposes the entry point ────
# _package_deliverables() picks the first existing candidate.  Because a refined
# iteration can drop the entry point, the framework could ship an unscorable
# estimator.py.  Prefer candidates that define `class Estimator` or
# `build_estimator` (the adapter's own content requirements); fall back to the
# original order when none qualifies, so behaviour is unchanged in that case.
pkg_targets = [
    ROOT / "researchclaw" / "pipeline" / "runner.py",
    Path.cwd() / "researchclaw" / "pipeline" / "runner.py",
]

_pkg_old = '''    for name, candidates in _handoff_candidates.items():
        for src in candidates:
            if src.exists() and src.stat().st_size > 0:'''

_pkg_new = '''    def _exposes_official_entry(candidate: Path) -> bool:
        """Mirror the official adapter's static admissibility checks.

        The adapter rejects an estimator.py that lacks a class named exactly
        Estimator / a build_estimator() factory, that contains a
        `return <something>.zeros|ones|full|empty(` (its constant-placeholder
        heuristic), or that contains placeholder/synthetic/fallback prediction
        wording.  A refinement pass can introduce any of these, so ship the
        newest candidate that satisfies all of them rather than the newest one
        outright.
        """
        import re as _re

        try:
            body = candidate.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            return False
        if not (("class Estimator" in body) or ("def build_estimator" in body)):
            return False
        if _re.search(r"return\\s+(?:\\w+\\.)?(?:zeros|ones|full|empty)\\s*\\(", body):
            return False
        if _re.search(
            r"\\b(?:placeholder|synthetic\\s+prediction|fallback\\s+prediction)\\b",
            body,
            _re.IGNORECASE,
        ):
            return False
        # The whest grader sandbox has no third-party packages, so a top-level
        # import of torch/numpy/scipy makes the file unrunnable there.  An
        # indented one (e.g. the numpy branch of a try/except around
        # `import flopscope.numpy as fnp`) is fine and must not be flagged.
        if _re.search(r"^(?:import|from)\\s+(?:torch|numpy|scipy)\\b", body, _re.MULTILINE):
            return False
        return True

    for name, candidates in _handoff_candidates.items():
        if name == "estimator.py":
            preferred = [
                c for c in candidates if c.exists() and _exposes_official_entry(c)
            ]
            if preferred:
                candidates = preferred + [c for c in candidates if c not in preferred]
        for src in candidates:
            if src.exists() and src.stat().st_size > 0:'''

for pk in pkg_targets:
    if not pk.exists():
        continue
    text = pk.read_text(encoding="utf-8")
    if "_exposes_official_entry" in text:
        print(f"[patch 7] {pk} already patched")
        break
    if _pkg_old not in text:
        print(f"[patch 7] WARNING: anchor text not found in {pk}")
        break
    pk.write_text(text.replace(_pkg_old, _pkg_new, 1), encoding="utf-8")
    print(f"[patch 7] Patched {pk}: scoreable estimator.py preferred when packaging")
    break
else:
    print("[patch 7] WARNING: runner.py not found, skipping")

# ── Patch 8: resolve the OpenCode model name before writing opencode.json ─────
# Beast Mode died in ~1.8s on every attempt of both arc and mountaincar on
# 2026-10-03 ("Unexpected server error", UnknownError) and fell back to
# CodeAgent.  The cause is the model field that opencode_bridge writes:
#   * mountaincar: llm.primary_model is the shell-style template
#     "${OPENAI_MODEL:-the service model}".  The framework never expands it, so the
#     literal text became opencode.json's model and OpenCode could not resolve
#     a provider for it.
#   * arc: the model was empty, so opencode.json carried no model at all and
#     OpenCode fell back to a default provider it cannot reach here.
# Both surface as the same opaque error.  Expand ${VAR} / ${VAR:-default} against
# the environment and fall back to OPENAI_MODEL; when nothing resolves, behaviour
# is unchanged.
oc_targets = [
    ROOT / "researchclaw" / "pipeline" / "opencode_bridge.py",
    Path.cwd() / "researchclaw" / "pipeline" / "opencode_bridge.py",
]

_oc_old = r'''        cfg: dict[str, Any] = {
            "$schema": "https://opencode.ai/config.json",
        }

        if self._llm_base_url:'''

_oc_new = r'''        cfg: dict[str, Any] = {
            "$schema": "https://opencode.ai/config.json",
        }

        _resolved_model = self._model or ""
        if "${" in _resolved_model or not _resolved_model:
            _resolved_model = re.sub(
                r"\$\{([A-Za-z_][A-Za-z0-9_]*)(?::-([^}]*))?\}",
                lambda m: os.environ.get(m.group(1), m.group(2) or ""),
                _resolved_model,
            )
            if not _resolved_model:
                _resolved_model = os.environ.get("OPENAI_MODEL", "")
        self._model = _resolved_model

        # Same story for the endpoint.  The MountainCar config carries
        # llm.primary_model but no llm.base_url, so both bridge construction
        # sites passed an empty base URL; _build_opencode_config then emitted no
        # provider block at all, OpenCode fell back to its built-in OpenAI
        # endpoint (unreachable from this container) and every Beast attempt
        # died in ~1.9s with "Unexpected server error".  Fall back to the
        # injected environment.
        if not self._llm_base_url:
            self._llm_base_url = os.environ.get("OPENAI_BASE_URL", "")
        if not self._api_key_env:
            self._api_key_env = "OPENAI_API_KEY"

        if self._llm_base_url:'''

for oc in oc_targets:
    if not oc.exists():
        continue
    text = oc.read_text(encoding="utf-8")
    if "_resolved_model = self._model" in text:
        print(f"[patch 8] {oc} already patched")
        break
    if _oc_old not in text:
        print(f"[patch 8] WARNING: anchor text not found in {oc}")
        break
    oc.write_text(text.replace(_oc_old, _oc_new, 1), encoding="utf-8")
    print(f"[patch 8] Patched {oc}: OpenCode model name resolved before use")
    break
else:
    print("[patch 8] WARNING: opencode_bridge.py not found, skipping")

# ── Patch 9: keep the global opencode.json private to its owner ───────────────
# Flagged by automated review: the global OpenCode config is written with the
# process umask, so on a shared host the run directory (drwxrwxr-x) exposes the
# provider registration and the apiKey reference to other local accounts.  The
# apiKey field is an `{env:...}` reference rather than the secret itself, so this
# is hardening rather than a live credential leak; still, create the file 0600
# and its directory 0700.
perm_targets = [
    ROOT / "researchclaw" / "pipeline" / "opencode_bridge.py",
    Path.cwd() / "researchclaw" / "pipeline" / "opencode_bridge.py",
]

_perm_old = '''            _oc_global.parent.mkdir(parents=True, exist_ok=True)
            _oc_global.write_text(
                json.dumps(self._build_opencode_config(), indent=2),
                encoding="utf-8",
            )'''

_perm_new = '''            _oc_global.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            _oc_fd = os.open(
                str(_oc_global), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600
            )
            with os.fdopen(_oc_fd, "w", encoding="utf-8") as _oc_handle:
                _oc_handle.write(
                    json.dumps(self._build_opencode_config(), indent=2)
                )'''

for pm in perm_targets:
    if not pm.exists():
        continue
    text = pm.read_text(encoding="utf-8")
    if "_oc_handle" in text:
        print(f"[patch 9] {pm} already patched")
        break
    if _perm_old not in text:
        print(f"[patch 9] WARNING: anchor text not found in {pm}")
        break
    pm.write_text(text.replace(_perm_old, _perm_new, 1), encoding="utf-8")
    print(f"[patch 9] Patched {pm}: global opencode.json written 0600 in a 0700 dir")
    break
else:
    print("[patch 9] WARNING: opencode_bridge.py not found, skipping")

# ── Patch 10: never let an empty repair wipe non-empty generated files ────────
# Observed 2026-10-04 on mountaincar: CodeAgent generated config/env/agent/train
# (411/691/1103/... lines) and a main.py, then one repair call returned
# degenerate filename-only blocks.  _extract_multi_file_blocks turned those into
# empty strings and the merge below wrote them over ALL FIVE files.
# Hard validation treated "Code has only 0 effective lines" as a warning, so the
# empties were accepted, every experiment then finished in 0.0s with no metrics,
# Stage 12 burned its 5 retries and no checkpoints were ever produced.
# Refuse an empty replacement when the file already has content, and keep the
# originals when a repair changes nothing.
ca_targets = [
    ROOT / "researchclaw" / "pipeline" / "code_agent.py",
    Path.cwd() / "researchclaw" / "pipeline" / "code_agent.py",
]

_ca_old = '''        fixed = self._extract_files(resp.content)
        if fixed:
            merged = dict(files)
            merged.update(fixed)
            self._log_event(
                f"  Repair updated {len(fixed)} file(s): "
                f"{', '.join(sorted(fixed))}"
            )
            return merged'''

_ca_new = '''        fixed = self._extract_files(resp.content)
        if fixed:
            merged = dict(files)
            _skipped_empty: list[str] = []
            for _name, _content in fixed.items():
                # See patch 10 in patch_autoresearchclaw_framework.py: a repair
                # response can carry filename-only blocks that the extractor
                # reduces to "", and writing those over good files emptied five
                # modules at once.
                if not str(_content).strip() and str(merged.get(_name, "")).strip():
                    _skipped_empty.append(_name)
                    continue
                merged[_name] = _content
            if _skipped_empty:
                self._log_event(
                    "  Repair skipped empty replacement for non-empty file(s): "
                    + ", ".join(sorted(_skipped_empty))
                )
            if all(merged[_k] == files.get(_k) for _k in merged):
                self._log_event(
                    "  Repair produced no usable change; keeping the originals"
                )
                return files
            self._log_event(
                f"  Repair updated {len(fixed) - len(_skipped_empty)} file(s): "
                f"{', '.join(sorted(set(fixed) - set(_skipped_empty)))}"
            )
            return merged'''

for ca in ca_targets:
    if not ca.exists():
        continue
    text = ca.read_text(encoding="utf-8")
    if "_skipped_empty" in text:
        print(f"[patch 10] {ca} already patched")
        break
    if _ca_old not in text:
        print(f"[patch 10] WARNING: anchor text not found in {ca}")
        break
    ca.write_text(text.replace(_ca_old, _ca_new, 1), encoding="utf-8")
    print(f"[patch 10] Patched {ca}: empty repairs no longer wipe good files")
    break
else:
    print("[patch 10] WARNING: code_agent.py not found, skipping")

# ── Patch 11: Stage 12 retry feedback keeps the exception line ─────────
# Bug: the retry prompt clipped stderr with a plain [:500] slice.  A Python
# traceback puts the stack-frame paths FIRST and the actual exception LAST, and
# the sandbox path prefix alone eats ~500 characters, so every retry was told
# "Traceback ... File .../sandbox/_project" and never saw
# "ValueError: split accepts a single key, but was given a key array of shape
# (64, 2) ... Use jax.vmap for batching."  Five regenerations in a row produced
# the same bug because the model was blind to the cause.  Keep a bounded window
# biased to the END of the stream instead of the start.
_ex_targets = [
    ROOT / "researchclaw" / "pipeline" / "stage_impls" / "_execution.py",
    Path.cwd() / "researchclaw" / "pipeline" / "stage_impls" / "_execution.py",
]

_ex_old = r'''                _failures = (
                    f"Experiment {_retry_n}/{_max_exp_retry}: "
                    f"status={run_status}, elapsed={result.elapsed_sec:.1f}s, "
                    f"metrics_found={_real_metric_count}. "
                    f"stdout_prefix={str(result.stdout or '')[:200]}\n"
                    f"stderr={str(result.stderr or '')[:500]}"
                )'''

_ex_new = r'''                _stderr_text = str(result.stderr or "")
                _stdout_text = str(result.stdout or "")
                # See patch 11 in patch_autoresearchclaw_framework.py: a
                # [:500] slice of a traceback keeps only stack-frame paths and
                # drops the exception line, which is the actionable part.
                if len(_stderr_text) > 2500:
                    _stderr_text = (
                        _stderr_text[:300]
                        + "\n...[middle of traceback omitted]...\n"
                        + _stderr_text[-2200:]
                    )
                if len(_stdout_text) > 600:
                    _stdout_text = (
                        _stdout_text[:250]
                        + "\n...[middle of stdout omitted]...\n"
                        + _stdout_text[-350:]
                    )
                _failures = (
                    f"Experiment {_retry_n}/{_max_exp_retry}: "
                    f"status={run_status}, elapsed={result.elapsed_sec:.1f}s, "
                    f"metrics_found={_real_metric_count}. "
                    f"stdout={_stdout_text}\n"
                    f"stderr={_stderr_text}"
                )'''

_ex_hint_old = r'''                    "Common fixes:\n"
                    "- If report_metric() gets TypeError, the harness only accepts (name, value).\n"'''

_ex_hint_new = r'''                    "Common fixes:\n"
                    "- Read the LAST line of the traceback first: the exception type "
                    "and its message there is the real cause. Fix exactly that.\n"
                    "- If report_metric() gets TypeError, the harness only accepts (name, value).\n"'''

for _ex in _ex_targets:
    if not _ex.exists():
        continue
    text = _ex.read_text(encoding="utf-8")
    if "_stderr_text" in text:
        print(f"[patch 11] {_ex} already patched")
        break
    if _ex_old not in text:
        print(f"[patch 11] WARNING: anchor text not found in {_ex}")
        break
    text = text.replace(_ex_old, _ex_new, 1)
    if _ex_hint_old in text:
        text = text.replace(_ex_hint_old, _ex_hint_new, 1)
    else:
        print(f"[patch 11] WARNING: hint anchor not found in {_ex} (main fix applied)")
    _ex.write_text(text, encoding="utf-8")
    print(f"[patch 11] Patched {_ex}: retry feedback now keeps the exception line")
    break
else:
    print("[patch 11] WARNING: _execution.py not found, skipping")

# ── Patch 12: give Beast Mode the frozen starter code to read ──────────
# Bug: OpenCodeBridge._prepare_workspace writes only EXPERIMENT_PLAN.yaml,
# GUIDANCE.md and opencode.json into the beast workspace.  The topic requires
# the generated code to be built on the frozen starter (src/networks.py,
# src/helpers.py, src/policy.py), and GUIDANCE.md does carry that contract, but
# the files themselves are not visible to the generator -- so it wrote against
# src/networks.py blind.  Observed consequences on MountainCar:
#   * Stage 10 emitted a 496-byte refusal: "Please provide the starter src/
#     files and the framework Stage 8 integration mechanism."
#   * regenerations hand-rolled config wrappers instead of using the starter
#     load_config, producing
#     "TypeError: src.networks.Model() argument after ** must be a mapping,
#      not types.SimpleNamespace".
# Mirror the read-only context in.  This copy is for READING only: the sandbox
# runs the real project dir, and PYTHONPATH carries /workspace so that the
# generated relative "from src... import ..." resolves at execution time.
_oc_targets = [
    ROOT / "researchclaw" / "pipeline" / "opencode_bridge.py",
    Path.cwd() / "researchclaw" / "pipeline" / "opencode_bridge.py",
]

_oc_anchor = r'''        # Write opencode.json config
        opencode_cfg = self._build_opencode_config()'''

_oc_insert = r'''        # See patch 12 in patch_autoresearchclaw_framework.py: the generator
        # must be able to READ the frozen starter it is told to build on.
        try:
            _ctx_root = Path.cwd()
            if not (_ctx_root / "src").is_dir() and Path("/workspace/src").is_dir():
                _ctx_root = Path("/workspace")
            for _rel in ("src", "evaluate.py", "topic.txt"):
                _src_path = _ctx_root / _rel
                if not _src_path.exists():
                    continue
                _dst_path = ws / _rel
                if _src_path.is_dir():
                    shutil.copytree(
                        _src_path,
                        _dst_path,
                        dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
                    )
                else:
                    shutil.copy2(_src_path, _dst_path)
        except Exception:  # noqa: BLE001
            pass

        # Write opencode.json config
        opencode_cfg = self._build_opencode_config()'''

for _oc in _oc_targets:
    if not _oc.exists():
        continue
    text = _oc.read_text(encoding="utf-8")
    if "_ctx_root" in text:
        print(f"[patch 12] {_oc} already patched")
        break
    if _oc_anchor not in text:
        print(f"[patch 12] WARNING: anchor text not found in {_oc}")
        break
    _oc.write_text(text.replace(_oc_anchor, _oc_insert, 1), encoding="utf-8")
    print(f"[patch 12] Patched {_oc}: starter src/ now visible to Beast Mode")
    break
else:
    print("[patch 12] WARNING: opencode_bridge.py not found, skipping")

# ── Patch 13: sandbox must mirror the src/ delivery layout ─────────────
# Bug: ExperimentSandbox.run_project copies the project's files FLAT into
# sandbox/_project_N/, but for topic 2 the project directory IS the deliverable
# src/ directory -- the frozen evaluate.py itself does "from src.helpers import
# ...", and the topic requires the framework's own modules to be delivered under
# /workspace/src/ alongside the starter.  So generated code legitimately writes
# "from src.experiment_runner import ...", which resolves at delivery time but
# not in the flattened sandbox:
#     ModuleNotFoundError: No module named 'src.experiment_runner'
# Keep the flat copy (other topics rely on it) and additionally expose the same
# modules as a package named "src", so the sandbox matches the layout the
# deliverable will actually be scored in.
_cfg_targets = [
    ROOT / "researchclaw" / "experiment" / "sandbox.py",
    Path.cwd() / "researchclaw" / "experiment" / "sandbox.py",
]

_cfg_anchor = r'''        # Post-copy resolve check — catches symlink-based escapes'''

_cfg_insert = r'''        # See patch 13 in patch_autoresearchclaw_framework.py: the deliverable
        # layout for this topic IS the src/ directory, so mirror it here too.
        try:
            _pkg_dir = sandbox_project / "src"
            _pkg_dir.mkdir(parents=True, exist_ok=True)
            for _f in sorted(sandbox_project.iterdir()):
                if (
                    _f.is_file()
                    and _f.suffix == ".py"
                    and _f.name != "experiment_harness.py"
                ):
                    shutil.copy2(_f, _pkg_dir / _f.name)
        except Exception:  # noqa: BLE001
            pass

        # Post-copy resolve check — catches symlink-based escapes'''

for _cf in _cfg_targets:
    if not _cf.exists():
        continue
    text = _cf.read_text(encoding="utf-8")
    if "_pkg_dir" in text:
        print(f"[patch 13] {_cf} already patched")
        break
    if _cfg_anchor not in text:
        print(f"[patch 13] WARNING: anchor text not found in {_cf}")
        break
    _cf.write_text(text.replace(_cfg_anchor, _cfg_insert, 1), encoding="utf-8")
    print(f"[patch 13] Patched {_cf}: sandbox now exposes a src/ package")
    break
else:
    print("[patch 13] WARNING: experiment/sandbox.py not found, skipping")

# ── Patch 14: retry feedback must not accumulate across retries ────────
# Bug: on each Stage 12 experiment failure the retry path does
#     _new_topic = config.research.topic + "\n\n=== EXPERIMENT RETRY #N/M ===\n..."
#     object.__setattr__(config.research, 'topic', _new_topic)
# and then recurses into _execute_experiment_run.  Because it assigns the
# MUTATED topic back onto the config, the next retry appends onto the previous
# retry's block, and so on -- the prompt grows by ~600 characters per attempt
# on top of an already ~6 KB topic plus a 47 KB GUIDANCE document.  Observed
# symptom on MountainCar: retry 1 generated code that actually trained (78126
# PPO steps), then retries 2-5 degraded monotonically to "NameError: name
# 'main' is not defined" and finally "SyntaxError: invalid syntax".
# Always build the retry prompt from the ORIGINAL topic instead.  The base is
# kept on the function object so it survives the recursion without touching the
# frozen dataclass.
_retry_targets = [
    ROOT / "researchclaw" / "pipeline" / "stage_impls" / "_execution.py",
    Path.cwd() / "researchclaw" / "pipeline" / "stage_impls" / "_execution.py",
]

_retry_old = r'''                _new_topic = config.research.topic + (
                    "\n\n=== EXPERIMENT RETRY #%d/%d ===\n"'''

_retry_new = r'''                if getattr(
                    _execute_experiment_run, "_mc_base_topic", None
                ) is None:
                    _execute_experiment_run._mc_base_topic = config.research.topic
                _new_topic = _execute_experiment_run._mc_base_topic + (
                    "\n\n=== EXPERIMENT RETRY #%d/%d ===\n"'''

for _rt in _retry_targets:
    if not _rt.exists():
        continue
    text = _rt.read_text(encoding="utf-8")
    if "_mc_base_topic" in text:
        print(f"[patch 14] {_rt} already patched")
        break
    if _retry_old not in text:
        print(f"[patch 14] WARNING: anchor text not found in {_rt}")
        break
    _rt.write_text(text.replace(_retry_old, _retry_new, 1), encoding="utf-8")
    print(f"[patch 14] Patched {_rt}: retry prompt no longer accumulates")
    break
else:
    print("[patch 14] WARNING: _execution.py not found, skipping")

# ── Patch 15: agent-harness noise must never become a delivered file ───
# Bug: the generated artifact's BODY was the agent harness's own compaction
# marker.  stage-12/experiment/main.py, its sandbox copy, and runs/run-1.json
# all contained a main.py whose line 1 was literally "Context compacted":
#     File ".../sandbox/_project_1/main.py", line 1
#         Context compacted
#                 ^^^^^^^^^
#     SyntaxError: invalid syntax
# _extract_multi_file_blocks accepts whatever follows the fences -- and its
# fallback wraps the ENTIRE response as main.py -- so a harness notice (or any
# other non-code preamble) is taken as the program and every subsequent retry
# is spent on a file that cannot even parse.  Drop such content at extraction
# time so the caller sees "no files" and regenerates instead.
_hn_targets = [
    ROOT / "researchclaw" / "pipeline" / "_helpers.py",
    Path.cwd() / "researchclaw" / "pipeline" / "_helpers.py",
]

_hn_anchor = r'''def _extract_multi_file_blocks(content: str) -> dict[str, str]:'''

_hn_insert = r'''_HARNESS_NOISE_RE = re.compile(
    r"^\s*(?:context\s+compact(?:ed|ion)|context\s+summari[sz]ed"
    r"|conversation\s+compact(?:ed|ion)|context\s+window\s+(?:full|exceeded))\b",
    re.IGNORECASE,
)


def _is_harness_noise(text: str) -> bool:
    """True when a block body is an agent-harness notice, not generated code.

    See patch 15 in patch_autoresearchclaw_framework.py: the harness's own
    "Context compacted" marker has been observed as the whole body of the
    delivered main.py, which then fails to parse on line 1.
    """
    if not text or not text.strip():
        return True
    return bool(_HARNESS_NOISE_RE.match(text))


def _extract_multi_file_blocks(content: str) -> dict[str, str]:'''

# NOTE: patch 2 has already rewritten this block by the time patch 15 runs, so
# the anchor is its post-patch-2 form (files[fname] = _code), not code.strip().
_hn_mid_old = '''                files[fname] = _code'''

_hn_mid_new = '''                if _is_harness_noise(_code):
                    continue
                files[fname] = _code'''

_hn_fb_old = '''    # Fallback: single code block → main.py
    code = _extract_code_block(content)
    if code.strip():
        return {"main.py": code}
    return {}'''

_hn_fb_new = '''    # Fallback: single code block → main.py
    code = _extract_code_block(content)
    if code.strip() and not _is_harness_noise(code):
        return {"main.py": code}
    return {}'''

for _hn in _hn_targets:
    if not _hn.exists():
        continue
    text = _hn.read_text(encoding="utf-8")
    if "_is_harness_noise" in text:
        print(f"[patch 15] {_hn} already patched")
        break
    if _hn_anchor not in text:
        print(f"[patch 15] WARNING: anchor text not found in {_hn}")
        break
    text = text.replace(_hn_anchor, _hn_insert, 1)
    if _hn_mid_old in text:
        text = text.replace(_hn_mid_old, _hn_mid_new, 1)
    else:
        print(f"[patch 15] WARNING: block-body anchor not found in {_hn}")
    if _hn_fb_old in text:
        text = text.replace(_hn_fb_old, _hn_fb_new, 1)
    else:
        print(f"[patch 15] WARNING: fallback anchor not found in {_hn}")
    _hn.write_text(text, encoding="utf-8")
    print(f"[patch 15] Patched {_hn}: harness noise rejected at extraction")
    break
else:
    print("[patch 15] WARNING: pipeline/_helpers.py not found, skipping")

print("All patches applied")

# ── Patch 16: Beast Mode 允许把已有入口提升为 main.py ─────────────────────────
# 2026-10-08: 沙箱硬性执行 python3 main.py，而 _ensure_main_entry_point 只在
# main.py 存在但缺 __main__ guard 时才换名；main.py 整个缺失时直接原样返回，
# 于是 Beast Mode 报 "succeeded but no main.py found" 并回落 CodeAgent。
# mc 这类 topic 的交付布局是 src/train.py，本来就没有 main.py，必然中招。
# 纯入口点约定，不涉及任何研究方法。
def _patch_beast_entry_promotion() -> None:
    PROMOTE_ENTRY = True  # noqa: F841  (sentinel for idempotency)
    path = Path("/workspace/researchclaw/pipeline/opencode_bridge.py")
    if not path.is_file():
        print("[patch 16] opencode_bridge.py not found, skipping")
        return
    text = path.read_text(encoding="utf-8")
    old = """        main_code = files.get("main.py", "")
        if not main_code:
            return files
"""
    new = """        main_code = files.get("main.py", "")
        if not main_code:
            # [patch 16] main.py 完全缺失时，把第一个带 __main__ guard 的生成文件
            # 提升为 main.py —— 复用已有的换名语义，只把条件从
            # "main.py 存在但没 guard" 放宽到 "main.py 不存在"。
            # [patch 16 guard] 绝不提升 starter 自带文件 —— 否则会跑出一个
            # "能跑但等于没做实验"的空洞结果。若唯一候选是 starter 文件则显式放弃。
            _starter = {
                "train.py", "evaluate.py", "policy.py", "networks.py",
                "helpers.py", "__init__.py",
            }
            for _bn in sorted(files):
                if not _bn.endswith(".py") or not OpenCodeBridge._has_main_guard(files[_bn]):
                    continue
                if _bn in _starter:
                    logger.warning(
                        "Beast mode: only starter file %s has a __main__ guard; "
                        "refusing to promote it (would yield a hollow experiment)",
                        _bn,
                    )
                    continue
                files["main.py"] = files.pop(_bn)
                logger.warning(
                    "Beast mode: no main.py found, promoted %s instead", _bn
                )
                break
            main_code = files.get("main.py", "")
            if not main_code:
                return files
"""
    if "promoted %s instead" in text:
        print("[patch 16] already patched")
    elif old not in text:
        print("[patch 16] WARNING: anchor not found")
    else:
        path.write_text(text.replace(old, new, 1), encoding="utf-8")
        print("[patch 16] Beast Mode: main.py 缺失时改用已有入口")


if __name__ == "__main__":
    _patch_beast_entry_promotion()

# ── Patch 17: Beast 禁止原样复用 starter 文件 ─────────────────────────────────
# 2026-10-08 取证：mc 上 Beast Mode 每次"成功"产出的都是 starter 六件套
# (evaluate.py/policy.py/train.py/networks.py/helpers.py/__init__.py) —— 模型把
# Patch 12 镜像进来供阅读的 src/ 当成了答案，没写自己的实验，于是 no main.py。
# 原有第 6 条只禁止"实验条件之间改个变量名的复制"，管不到照抄 starter。
# 这是"禁止退化行为"，不是提示方法，边界内。
def _patch_beast_no_starter_copy() -> None:
    PATCH17 = True  # noqa: F841  (idempotency sentinel)
    path = Path("/workspace/researchclaw/pipeline/opencode_bridge.py")
    if not path.is_file():
        print("[patch 17] opencode_bridge.py not found, skipping")
        return
    text = path.read_text(encoding="utf-8")
    anchor = "6. Each ablation/condition MUST be genuinely different — not copy-paste with a renamed variable.\n"
    added = (
        "8. The workspace may ALSO contain pre-existing starter files (for example "
        "src/networks.py, src/train.py, src/evaluate.py, src/policy.py, src/helpers.py). "
        "They are provided ONLY as a reference for the interfaces you must satisfy. "
        "Do NOT copy them verbatim into your deliverable, do NOT ship them back as your "
        "result, and do NOT treat them as your experiment. You must write your own "
        "experiment code that USES those interfaces.\n"
    )
    if "do NOT ship them back as your result" in text:
        print("[patch 17] already patched")
    elif anchor not in text:
        print("[patch 17] WARNING: anchor not found")
    else:
        path.write_text(text.replace(anchor, anchor + added, 1), encoding="utf-8")
        print("[patch 17] Beast: 已加入「禁止原样复用 starter」指令")


if __name__ == "__main__":
    _patch_beast_no_starter_copy()


# ── Patch 18: 截断的 LLM 回复不得覆盖已经能解析的代码 ────────────────────
# 2026-10-08 取证（这就是上一轮 12 格 0 增分的真因，之前被误判成"模型写代码不行"）：
#
#   CodeAgent.generate(..., max_tokens) 会把预算转发给 _phase3_tree_search 和
#   _phase2_generate_and_fix，**唯独不转发给 _phase2_sequential_generate**
#   （调用点少传一个参数，被调函数签名里也没有这个参数），而后者在生成每个
#   文件时把 max_tokens **硬编码成 8192**：
#       resp = self._chat(sp.system, sp.user, max_tokens=8192)
#   于是 patch_autoresearchclaw_max_tokens.py 千辛万苦抬到 32768 的预算，
#   在默认的「顺序生成」路径上被完全绕过。
#
#   实证：reruni-f04-mountaincar_continuous-gpt56-20261008-191916 的
#   stage-10/experiment/train.py = 28594 字节，最后一个字符串字面量没闭合，
#   Stage 12 报 `SyntaxError: unterminated string literal (detected at line 907)`。
#   28594 B / 8192 token ≈ 3.49 B/token —— 正好是 8192 token 的截断点。
#   同一战役里至少还有 4 个格死在同一个形态上（rerund arc×the model 的 main.py
#   7973B/L194、rerunh mc×5.6 的 main.py 3449B/L108、rerun arc×the model 2803B/L70）。
#
#   而 LLMResponse.truncated 早就由 llm/client.py 算好了（finish_reason ==
#   "length" / "max_output_tokens"），**全仓没有任何一处读它**，所以截断是静默的。
#
#   放大伤害的是合并方式：_repair_critical_issues / _phase4_review /
#   _fix_runtime_error / _targeted_file_repair 四个点都要求模型"把全部文件原样
#   回吐"，预算却固定 16384（而输入有 ~140KB），然后无条件 `merged.update(fixed)`。
#   截断的尾巴于是覆盖掉好文件，下一轮再拿这堆残骸去修 —— stage-10 日志里
#   main.py 就是 354 行 → 语法错(line 2) → 174 行 → "2 effective lines" 这么烂掉的。
#
# 本补丁做三件事：把预算打通、读 truncated、拒绝会退化的替换。
# 只改工装行为，不碰任何研究方法。
def _patch_code_agent_truncation_guards() -> None:
    PATCH18 = True  # noqa: F841  (idempotency sentinel)
    cands = [
        Path("/workspace/researchclaw/pipeline/code_agent.py"),
        Path.cwd() / "researchclaw" / "pipeline" / "code_agent.py",
        Path("/workspace/researchclaw/pipeline/code_agent.py"),
    ]
    path = next((p for p in cands if p.is_file()), None)
    if path is None:
        print("[patch 18] code_agent.py not found, skipping")
        return
    text = path.read_text(encoding="utf-8")
    if "_acw_keeps_good_files" in text:
        print("[patch 18] already patched")
        return

    helper_anchor = "@dataclass(frozen=True)\nclass CodeAgentConfig:"
    helpers = '''def _acw_parses(src: str) -> bool:
    """该源码能否通过 ast 解析（patch 18）。"""
    try:
        ast.parse(src)
    except (SyntaxError, ValueError, TypeError):
        return False
    return True


def _acw_keeps_good_files(
    files: dict[str, str], fixed: dict[str, str], log, origin: str,
) -> dict[str, str]:
    """把 `fixed` 合进 `files`，但拒绝任何会造成退化的替换（patch 18）。

    修复/审查类调用要求模型把整个工程原样回吐，而输出预算是封顶的，因此大工程
    必然以 TRUNCATED 结尾。旧代码无条件 `merged.update(fixed)`，一个被截断的
    尾巴就能盖掉原本解析正常的文件，下一轮又拿残骸去修，越修越短（实测
    main.py 354 -> 174 -> 2 行）。这里保留原文件，条件是候选：为空、原本能解析
    而候选解析不了、或把能解析的原文件缩水超过 40%。
    """
    merged = dict(files)
    rejected: list[str] = []
    for name, content in fixed.items():
        content = "" if content is None else str(content)
        old = str(files.get(name, "") or "")
        if not content.strip():
            if old.strip():
                rejected.append(f"{name}(empty)")
                continue
        elif old.strip() and _acw_parses(old) and not _acw_parses(content):
            rejected.append(f"{name}(unparseable)")
            continue
        elif (
            name.endswith(".py")
            and old.strip()
            and _acw_parses(old)
            and len(content) < 0.6 * len(old)
        ):
            rejected.append(f"{name}(shrank {len(old)}->{len(content)})")
            continue
        merged[name] = content
    if rejected:
        try:
            log(
                f"  {origin}: refused regressing replacement for "
                + ", ".join(rejected)
            )
        except Exception:
            pass
    return merged


'''
    if helper_anchor not in text:
        print("[patch 18] WARNING: CodeAgentConfig anchor not found")
        return
    text = text.replace(helper_anchor, helpers + helper_anchor, 1)

    edits: list[tuple[str, str, str]] = []

    # (a) 顺序生成：把预算真正传进去（原来调用点少传、函数里硬编码 8192）
    edits.append((
        "sequential signature",
        "        arch_spec: str,\n        blueprint: dict[str, Any],\n    ) -> dict[str, str]:\n"
        '        """Generate files one-by-one following blueprint dependency order."""',
        "        arch_spec: str,\n        blueprint: dict[str, Any],\n"
        "        max_tokens: int = 32768,\n    ) -> dict[str, str]:\n"
        '        """Generate files one-by-one following blueprint dependency order."""',
    ))
    edits.append((
        "sequential call site",
        "            files = self._phase2_sequential_generate(\n"
        "                topic, exp_plan, metric, pkg_hint, arch_spec, blueprint,\n"
        "            )",
        "            files = self._phase2_sequential_generate(\n"
        "                topic, exp_plan, metric, pkg_hint, arch_spec, blueprint,\n"
        "                max_tokens=max_tokens,\n"
        "            )",
    ))

    # (b) 单文件生成：8192 -> 配置预算；截断则重试一次并留证据
    edits.append((
        "per-file budget",
        "            resp = self._chat(sp.system, sp.user, max_tokens=8192)\n"
        "\n"
        "            # Extract code from response\n"
        "            code = self._extract_single_file_code(resp.content, file_name)\n"
        "            if not code:\n"
        '                self._log_event(f"  WARNING: Empty code for {file_name}")\n'
        "                continue",
        "            # See patch 18 in patch_autoresearchclaw_framework.py: this call\n"
        "            # used to hardcode 8192 regardless of the configured budget, so\n"
        "            # every file over ~28 KB came back cut mid-token.\n"
        "            _file_budget = max(32768, int(max_tokens or 0))\n"
        "            _retry_budget = min(65536, _file_budget * 2)\n"
        "            resp = self._chat(sp.system, sp.user, max_tokens=_file_budget)\n"
        '            if getattr(resp, "truncated", False):\n'
        "                self._log_event(\n"
        '                    f"  WARNING: TRUNCATED reply generating {file_name} "\n'
        '                    f"(finish_reason={getattr(resp, \'finish_reason\', \'\')!r}, "\n'
        '                    f"completion_tokens={getattr(resp, \'completion_tokens\', 0)}) "\n'
        '                    f"— retrying once at {_retry_budget}"\n'
        "                )\n"
        "                # Asking again at the budget that just truncated is\n"
        "                # pointless; double it, but stay inside the relay ceiling.\n"
        "                try:\n"
        "                    _retry = self._chat(\n"
        "                        sp.system, sp.user, max_tokens=_retry_budget,\n"
        "                    )\n"
        '                    if not getattr(_retry, "truncated", False):\n'
        "                        resp = _retry\n"
        "                except Exception as _exc:\n"
        "                    self._log_event(\n"
        '                        f"  WARNING: retry at {_retry_budget} failed "\n'
        '                        f"({type(_exc).__name__}); keeping the first reply"\n'
        "                    )\n"
        "\n"
        "            # Extract code from response\n"
        "            code = self._extract_single_file_code(resp.content, file_name)\n"
        "            if not code:\n"
        '                self._log_event(f"  WARNING: Empty code for {file_name}")\n'
        "                continue\n"
        '            if getattr(resp, "truncated", False) and not _acw_parses(code):\n'
        "                self._log_event(\n"
        '                    f"  WARNING: dropping TRUNCATED unparseable body for "\n'
        '                    f"{file_name} — better missing than broken"\n'
        "                )\n"
        "                continue",
    ))

    # (c) 蓝图：同样是 8192，而架构 spec 实测 49897 字符
    edits.append((
        "blueprint budget",
        "        resp = self._chat(sp.system, sp.user, max_tokens=8192)\n\n"
        "        # Extract YAML block from response",
        "        # See patch 18: the blueprint was also capped at 8192 while the\n"
        "        # observed architecture spec is ~50 000 chars.\n"
        "        resp = self._chat(sp.system, sp.user, max_tokens=32768)\n\n"
        "        # Extract YAML block from response",
    ))

    # (d) 四处「回吐全部文件」的合并点：预算抬到 32768 且改用退化守卫
    edits.append((
        "repair-critical merge",
        "        sys_prompt = self._pm.system(\"code_generation\")\n"
        "        resp = self._chat(sys_prompt, prompt, max_tokens=16384)\n"
        "\n"
        "        fixed = self._extract_files(resp.content)\n"
        "        if fixed:\n"
        "            merged = dict(files)\n"
        "            _skipped_empty: list[str] = []\n"
        "            for _name, _content in fixed.items():\n"
        "                # See patch 10 in patch_autoresearchclaw_framework.py: a repair\n"
        "                # response can carry filename-only blocks that the extractor\n"
        '                # reduces to "", and writing those over good files emptied five\n'
        "                # modules at once.\n"
        '                if not str(_content).strip() and str(merged.get(_name, "")).strip():\n'
        "                    _skipped_empty.append(_name)\n"
        "                    continue\n"
        "                merged[_name] = _content\n"
        "            if _skipped_empty:\n"
        "                self._log_event(\n"
        '                    "  Repair skipped empty replacement for non-empty file(s): "\n'
        '                    + ", ".join(sorted(_skipped_empty))\n'
        "                )\n"
        "            if all(merged[_k] == files.get(_k) for _k in merged):\n"
        "                self._log_event(\n"
        '                    "  Repair produced no usable change; keeping the originals"\n'
        "                )\n"
        "                return files\n"
        "            self._log_event(\n"
        '                f"  Repair updated {len(fixed) - len(_skipped_empty)} file(s): "\n'
        '                f"{\', \'.join(sorted(set(fixed) - set(_skipped_empty)))}"\n'
        "            )\n"
        "            return merged",
        "        sys_prompt = self._pm.system(\"code_generation\")\n"
        "        # See patch 18: this prompt asks for every file back, so 16384 could\n"
        "        # never hold the reply and the tail was truncated silently.\n"
        "        resp = self._chat(sys_prompt, prompt, max_tokens=32768)\n"
        "\n"
        "        fixed = self._extract_files(resp.content)\n"
        "        if fixed:\n"
        "            merged = _acw_keeps_good_files(\n"
        '                files, fixed, self._log_event, "Repair",\n'
        "            )\n"
        "            if all(merged[_k] == files.get(_k) for _k in merged):\n"
        "                self._log_event(\n"
        '                    "  Repair produced no usable change; keeping the originals"\n'
        "                )\n"
        "                return files\n"
        "            _changed = sum(\n"
        "                1 for _k in merged if merged[_k] != files.get(_k)\n"
        "            )\n"
        "            self._log_event(\n"
        '                f"  Repair updated {_changed} file(s)"\n'
        "            )\n"
        "            return merged",
    ))
    edits.append((
        "exec-fix fallback merge",
        "        resp = self._chat(sp.system, sp.user, max_tokens=16384)\n"
        "\n"
        "        fixed = self._extract_files(resp.content)\n"
        "        if fixed:\n"
        "            merged = dict(files)\n"
        "            merged.update(fixed)\n"
        "            return merged\n"
        "        return files",
        "        # See patch 18: budget raised and the merge is now regression-safe.\n"
        "        resp = self._chat(sp.system, sp.user, max_tokens=32768)\n"
        "\n"
        "        fixed = self._extract_files(resp.content)\n"
        "        if fixed:\n"
        "            return _acw_keeps_good_files(\n"
        '                files, fixed, self._log_event, "Exec-fix",\n'
        "            )\n"
        "        return files",
    ))
    edits.append((
        "targeted repair merge",
        "        resp = self._chat(sys_prompt, prompt, max_tokens=16384)\n"
        "\n"
        "        fixed = self._extract_files(resp.content)\n"
        "        if not fixed:",
        "        # See patch 18: a single file, but a 1400-line one does not fit in\n"
        "        # 16384 either.\n"
        "        resp = self._chat(sys_prompt, prompt, max_tokens=32768)\n"
        "\n"
        "        fixed = self._extract_files(resp.content)\n"
        "        if not fixed:",
    ))
    edits.append((
        "targeted repair apply",
        "        if fixed and target_file in fixed:\n"
        "            merged = dict(files)\n"
        "            merged.update(fixed)\n"
        "            self._log_event(\n"
        '                f"  Targeted repair applied to {target_file} "\n'
        '                f"({len(fixed[target_file].split(chr(10)))} lines)"\n'
        "            )\n"
        "            return merged\n"
        "\n"
        "        return None",
        "        if fixed and target_file in fixed:\n"
        "            merged = _acw_keeps_good_files(\n"
        '                files, fixed, self._log_event, "Targeted repair",\n'
        "            )\n"
        "            if merged.get(target_file) == files.get(target_file):\n"
        "                self._log_event(\n"
        '                    f"  Targeted repair for {target_file} refused "\n'
        "                    f\"(truncated/regressing); keeping the original\"\n"
        "                )\n"
        "                return None\n"
        "            self._log_event(\n"
        '                f"  Targeted repair applied to {target_file} "\n'
        '                f"({len(merged[target_file].split(chr(10)))} lines)"\n'
        "            )\n"
        "            return merged\n"
        "\n"
        "        return None",
    ))
    edits.append((
        "review fix merge",
        "            fix_resp = self._chat(sys_prompt, fix_prompt, max_tokens=16384)\n"
        "\n"
        "            fixed = self._extract_files(fix_resp.content)\n"
        "            if fixed:\n"
        "                files = dict(files)\n"
        "                files.update(fixed)",
        "            # See patch 18: asks for ALL files back; keep the budget honest\n"
        "            # and refuse a truncated tail that would mangle a good file.\n"
        "            fix_resp = self._chat(sys_prompt, fix_prompt, max_tokens=32768)\n"
        "\n"
        "            fixed = self._extract_files(fix_resp.content)\n"
        "            if fixed:\n"
        "                files = _acw_keeps_good_files(\n"
        "                    files, fixed, self._log_event,\n"
        '                    f"Review round {r + 1}",\n'
        "                )",
    ))

    applied, missing = [], []
    for label, old, new in edits:
        if new in text and old not in text:
            applied.append(label + "(already)")
            continue
        if old in text:
            text = text.replace(old, new, 1)
            applied.append(label)
        else:
            missing.append(label)

    if missing:
        print(f"[patch 18] WARNING: anchors not found: {', '.join(missing)}")
    if not applied:
        print("[patch 18] nothing applied, source unchanged")
        return
    path.write_text(text, encoding="utf-8")
    print(f"[patch 18] Patched {path.name}: {', '.join(applied)}")


if __name__ == "__main__":
    _patch_code_agent_truncation_guards()


# ── Patch 19: 交付文件里不许留 filename 标记 / 工装会话回显 ──────────────
# 2026-10-08 取证，同一条战役里的第二类污染：
#   (1) stage-10/experiment/train.py 的**第一行就是** `filename:train.py`。
#       Patch 2 的剥离条件是「首行与 fname 完全相等」，所以 `filename:` 这种
#       常见写法原样留在了交付文件里。
#   (2) 更快更硬的一条：多份 main.py 的全部内容其实是**工装自己跑校验命令的
#       回显**，首行是字面量 `sh`：
#           'sh\n    main.py ok 46 lines\n    Traceback (most recent call last):\n
#              File "<stdin>", line 6, in <module>\n    AssertionError'
#           'sh\n    config.py: OK\n    data.py: OK\n    models.py: OK\n
#              train.py: OK\n    main.py: OK'
#           'sh\n    Failed to find expected lines in /workspace/config.py: ...'
#       这些块被 _extract_multi_file_blocks 当成 main.py 收下，Stage 12 于是
#       拿一段 shell 回显当实验程序跑（实测 87B / 126B / 492B 三种）。
# Patch 15 只认「Context compacted」那一类，管不到这两种。这里补上。
def _patch_filename_marker_and_tool_echo() -> None:
    PATCH19 = True  # noqa: F841  (idempotency sentinel)
    cands = [
        Path("/workspace/researchclaw/pipeline/_helpers.py"),
        Path.cwd() / "researchclaw" / "pipeline" / "_helpers.py",
        Path("/workspace/researchclaw/pipeline/_helpers.py"),
    ]
    path = next((p for p in cands if p.is_file()), None)
    if path is None:
        print("[patch 19] _helpers.py not found, skipping")
        return
    text = path.read_text(encoding="utf-8")
    if "_acw_is_filename_marker" in text:
        print("[patch 19] already patched")
        return

    # (1) 补齐「工装回显」识别（挂在 patch 15 建好的 _is_harness_noise 上）
    noise_anchor = "def _is_harness_noise(text: str) -> bool:"
    noise_add = '''_TOOL_ECHO_RE = re.compile(
    r"^\\s*(?:sh|bash|zsh)\\s*\\n\\s+\\S",
    re.IGNORECASE,
)


def _acw_is_filename_marker(line: str) -> bool:
    """首行是不是模型写的文件名标记（patch 19）。

    覆盖 `train.py`、`filename:train.py`、`# filename: train.py`、`:train.py`
    这几种实测写法；不提防误伤——一行普通 Python 代码不可能长成这样。
    """
    line = (line or "").strip()
    if not line:
        return False
    line = re.sub(r"^#\\s*", "", line)
    line = re.sub(r"^:?\\s*", "", line)
    line = re.sub(r"^(?:file)?name\\s*:\\s*", "", line, flags=re.IGNORECASE)
    line = re.sub(r"^filename\\s*:\\s*", "", line, flags=re.IGNORECASE)
    return bool(re.fullmatch(r"[A-Za-z0-9_.\\-/]+\\.py", line))


'''
    if noise_anchor not in text:
        print("[patch 19] WARNING: _is_harness_noise anchor not found")
        return
    text = text.replace(noise_anchor, noise_add + noise_anchor, 1)

    old_noise = "    if not text or not text.strip():\n        return True\n    return bool(_HARNESS_NOISE_RE.match(text))"
    new_noise = (
        "    if not text or not text.strip():\n"
        "        return True\n"
        "    # See patch 19: a body that starts with a bare `sh` line followed by\n"
        "    # indented output is the agent harness echoing its own verification\n"
        "    # commands, never generated Python.\n"
        "    if _TOOL_ECHO_RE.match(text):\n"
        "        return True\n"
        "    return bool(_HARNESS_NOISE_RE.match(text))"
    )
    if old_noise in text:
        text = text.replace(old_noise, new_noise, 1)
    else:
        print("[patch 19] WARNING: _is_harness_noise body anchor not found")

    # (2) 用正则版剥离文件名标记，替掉 patch 2 的「完全相等」判据
    old_mid = (
        "                _code = code.strip()\n"
        "                # Strip filename/comment line if LLM put it as first line of code\n"
        "                _first_line = _code.split('\\n', 1)[0].strip()\n"
        "                if _first_line == fname or _first_line == f\"# {fname}\" or _first_line == f\":{fname}\" or (_first_line.startswith(':') and _first_line[1:].endswith('.py')):\n"
        "                    _code = _code.split('\\n', 1)[1].strip() if '\\n' in _code else ''"
    )
    new_mid = (
        "                _code = code.strip()\n"
        "                # See patch 19: patch 2 only matched exact equality with the\n"
        "                # filename, so the common `filename:train.py` form survived\n"
        "                # into the delivered file and broke it at line 1.\n"
        "                _first_line = _code.split('\\n', 1)[0] if _code else ''\n"
        "                if _acw_is_filename_marker(_first_line):\n"
        "                    _code = _code.split('\\n', 1)[1].strip() if '\\n' in _code else ''"
    )
    if old_mid in text:
        text = text.replace(old_mid, new_mid, 1)
    else:
        print("[patch 19] WARNING: filename-strip anchor not found")

    path.write_text(text, encoding="utf-8")
    print(f"[patch 19] Patched {path.name}: filename markers + tool echo rejected")


if __name__ == "__main__":
    _patch_filename_marker_and_tool_echo()


# ── Patch 20: 推理模型把预算烧在思考上、content 为空时必须重试 ──────────
# 2026-10-08 实测（直连中继，非推测）：
#
#   the service model + max_tokens=4096 → finish_reason=length,
#   completion_tokens=4096, reasoning_tokens=4096, **content_len=0**
#   同一 prompt 抬到 8192 → finish=stop, content 3162 字符；16384 / 32768 同样正常。
#
# 即：这是个推理模型，预算不够时**全部 token 都给 reasoning，答案一个字都没有**。
# 而 LLMConfig.max_tokens 默认就是 4096（llm/client.py:80），stage-01 的
# topic_init 调用又没有显式传 max_tokens：
#   resp = llm.chat([{"role": "user", "content": sp.user}], system=sp.system)
#   goal_md = resp.content                      # 不检查、不重试
#   (stage_dir / "goal.md").write_text(goal_md) # 于是写出 0 字节
# → Stage 01 在 26 秒内 FAILED "Missing or empty output: goal.md"。
#
# 实证吻合：F04×arc×the service model 在 10-07 16:14、10-07 22:08、10-08 22:51 三次
# 全部以同一个 0 字节 goal.md 死在 Stage 01（24.8s / 32.7s / 26.0s）。
# 这不是模型能力问题 —— 同一 prompt 给够预算它就答得出来。
#
# client.py 自己早就把「空 content」当成已知情形（_parse_responses_response 的
# 注释："reasoning-only response, empty completion"），只是**没有任何调用方处理**。
# 这里补上：空且 finish_reason 表示撞上限时，抬预算重试一次。
# 判定条件收得很紧——只在「内容为空 + 明确是撞长度上限 + 确实产生了 completion
# token」时触发，不会碰正常的空回复，也不会影响 preflight（它 max_tokens=64）。
def _patch_empty_reasoning_retry() -> None:
    PATCH20 = True  # noqa: F841  (idempotency sentinel)
    cands = [
        Path("/workspace/researchclaw/llm/client.py"),
        Path.cwd() / "researchclaw" / "llm" / "client.py",
        Path("/workspace/researchclaw/llm/client.py"),
    ]
    path = next((p for p in cands if p.is_file()), None)
    if path is None:
        print("[patch 20] llm/client.py not found, skipping")
        return
    text = path.read_text(encoding="utf-8")
    if "_acw_is_empty_on_length" in text:
        print("[patch 20] already patched")
        return

    anchor = "class LLMClient:"
    helper = '''def _acw_is_empty_on_length(resp: "LLMResponse", max_tok: int) -> bool:
    """该回复是不是「推理模型把预算烧完、一个字没吐」（patch 20）。

    条件收紧，避免误伤：调用方显式要了很小的预算（preflight 用 64）就跳过；
    内容非空跳过；finish_reason 不是撞上限就跳过。
    """
    if max_tok < 1024:
        return False
    if (getattr(resp, "content", "") or "").strip():
        return False
    if getattr(resp, "finish_reason", "") not in ("length", "max_output_tokens"):
        return False
    return bool(getattr(resp, "completion_tokens", 0))


'''
    if anchor not in text:
        print("[patch 20] WARNING: LLMClient anchor not found")
        return
    text = text.replace(anchor, helper + anchor, 1)

    old = "                resp = self._call_with_retry(m, messages, max_tok, temp, json_mode)\n"
    new = (
        "                resp = self._call_with_retry(m, messages, max_tok, temp, json_mode)\n"
        "                # See patch 20 in patch_autoresearchclaw_framework.py: a\n"
        "                # reasoning model can spend the whole output budget on\n"
        "                # reasoning and answer nothing at all.\n"
        "                if _acw_is_empty_on_length(resp, max_tok):\n"
        "                    _bumped = min(65536, max(max_tok * 4, 16384))\n"
        "                    logger.warning(\n"
        "                        'Empty content with finish_reason=%s after %s completion '\n"
        "                        'tokens (budget exhausted by reasoning) - retrying once '\n"
        "                        'at %s tokens',\n"
        "                        resp.finish_reason, resp.completion_tokens, _bumped,\n"
        "                    )\n"
        "                    _retry = self._call_with_retry(\n"
        "                        m, messages, _bumped, temp, json_mode,\n"
        "                    )\n"
        "                    if (_retry.content or '').strip():\n"
        "                        resp = _retry\n"
    )
    if old not in text:
        print("[patch 20] WARNING: chat() call anchor not found")
        return
    text = text.replace(old, new, 1)

    path.write_text(text, encoding="utf-8")
    print(f"[patch 20] Patched {path.name}: empty reasoning-only replies retried")


if __name__ == "__main__":
    _patch_empty_reasoning_retry()


# ── Patch 20b: 空的 goal.md 不该再静默落盘 ──────────────────────────────
# stage-01 把 resp.content 直接写进 goal.md，空字符串就是 0 字节文件，然后整个
# run 以 "Missing or empty output: goal.md" 结束，日志里看不出为什么。patch 20
# 会在上游把空回复挡掉；这里只是再加一条明确的日志，便于以后再遇到时一眼定位。
# 不改任何产出内容，也不替框架写任何东西。
def _patch_topic_init_empty_guard() -> None:
    PATCH20B = True  # noqa: F841  (idempotency sentinel)
    cands = [
        Path("/workspace/researchclaw/pipeline/stage_impls/_topic.py"),
        Path.cwd() / "researchclaw" / "pipeline" / "stage_impls" / "_topic.py",
        Path("/workspace/researchclaw/pipeline/stage_impls/_topic.py"),
    ]
    path = next((p for p in cands if p.is_file()), None)
    if path is None:
        print("[patch 20b] _topic.py not found, skipping")
        return
    text = path.read_text(encoding="utf-8")
    if "empty topic_init response" in text:
        print("[patch 20b] already patched")
        return
    old = (
        "        goal_md = resp.content\n"
        "    else:\n"
    )
    new = (
        "        goal_md = resp.content\n"
        "        if not (goal_md or '').strip():\n"
        "            # See patch 20b in patch_autoresearchclaw_framework.py.\n"
        "            logger.error(\n"
        "                'Stage 01: empty topic_init response (finish_reason=%s, '\n"
        "                'completion_tokens=%s) - a 0-byte goal.md would abort the run',\n"
        "                getattr(resp, 'finish_reason', ''),\n"
        "                getattr(resp, 'completion_tokens', 0),\n"
        "            )\n"
        "    else:\n"
    )
    if old not in text:
        print("[patch 20b] WARNING: goal_md anchor not found")
        return
    path.write_text(text.replace(old, new, 1), encoding="utf-8")
    print(f"[patch 20b] Patched {path.name}: empty topic_init response logged")


if __name__ == "__main__":
    _patch_topic_init_empty_guard()

print("All patches applied (incl. 18/19/20)")


# ── Patch 22: ACP 会话丢失必须走重连，而不是直接放弃 ────────────────────
# 2026-10-10 定位。三格（F04×mc/babylm/psydef×the model）重跑全部死在
#   ACP prompt failed (exit 4): ⚠ No acpx session found (searched up to /workspace)
#
# acpx 的 findRoutedSessionOrThrow 走 directory walk 找会话时，调用
#   matchesSessionEntry(session, cwd, name)            ← 没传 includeClosed
# 而该函数签名是 (..., includeClosed = false)，即**只认未关闭的会话**。
# 偏偏 index.json 里所有历史会话的 closed 都是 true，所以只要 `sessions ensure`
# 复用到一条已关闭的会话，紧跟的 send 就必然找不到。
#
# 本可以自愈：acp_client 的 prompt 循环里有重连机制（_MAX_RECONNECT_ATTEMPTS = 2），
# _force_reconnect() 会 close + 置 _session_ready=False，下次 _ensure_session()
# 就会新建会话。但触发重连要先把异常字符串匹配进白名单：
#     _RECONNECT_ERRORS = ("agent needs reconnect", "session not found", "Query closed")
# 而 acpx 抛的是 "No acpx session found" —— "session not found" 不是它的子串，
# 匹配失败 → 直接 raise，一次就死，重连机制形同虚设。
#
# 只补字符串，不改重连语义、不碰任何契约或方法。
def _patch_acp_reconnect_whitelist() -> None:
    PATCH22 = True  # noqa: F841  (idempotency sentinel)
    cands = [
        Path("/workspace/researchclaw/llm/acp_client.py"),
        Path.cwd() / "researchclaw" / "llm" / "acp_client.py",
        Path("/workspace/researchclaw/llm/acp_client.py"),
    ]
    path = next((q for q in cands if q.is_file()), None)
    if path is None:
        print("[patch 22] acp_client.py not found, skipping")
        return
    text = path.read_text(encoding="utf-8")
    if "No acpx session found" in text:
        print("[patch 22] already patched")
        return
    old = '    _RECONNECT_ERRORS = (\n        "agent needs reconnect",\n        "session not found",\n        "Query closed",\n    )'
    new = ('    _RECONNECT_ERRORS = (\n'
           '        "agent needs reconnect",\n'
           '        "session not found",\n'
           '        # See patch 22 in patch_autoresearchclaw_framework.py: acpx 实际抛的是\n'
           '        # "No acpx session found"，而上面那条 "session not found" 不是它的子串 ——\n'
           '        # 匹配不上就直接 raise，重连机制永远不会触发。\n'
           '        "No acpx session found",\n'
           '        "Query closed",\n'
           '    )')
    if old not in text:
        print("[patch 22] WARNING: _RECONNECT_ERRORS anchor not found")
        return
    path.write_text(text.replace(old, new, 1), encoding="utf-8")
    print(f"[patch 22] Patched {path.name}: ACP 会话丢失现在会触发重连")


if __name__ == "__main__":
    _patch_acp_reconnect_whitelist()

print("All patches applied (incl. 22)")


# ── Patch 23: 中继 429 / 重试上限也必须走重连，而不是直接放弃 ────────────
# 2026-10-10 定位。F04×mc×the model 的 `ACP prompt failed (exit 1)` 真因不在框架：
# 该会话的 .stream.ndjson 最后一条是
#   {"error": {"code": -32603, "message": "Internal error",
#              "data": {"message": "exceeded retry limit, last status: 429 Too Many Requests",
#                       "ACP_error_info": {"response_too_many_failed_attempts":
#                                            {"http_status_code": 429}}}}}
# 即 ACP 在 41 分钟里反复重试后撞上重试上限（会话上下文已用到 184360/258400 ≈ 71%），
# acpx 据此以 EXIT_CODES.ERROR(=1) 退出。
#
# 这本身是中继侧的临时限流，不是框架缺陷；但框架同样没有接住它 ——
# acpx 把这个错误塞进 stderr 文本，而 _RECONNECT_ERRORS 里没有对应模式，
# 于是 `if not any(pat in str(exc) ...): raise` 一次就把整轮丢掉。
# 这与 patch 22 是同一个弱点、同一个修法：只补匹配串，让既有的重连/重发机制
# 真正有机会生效（_force_reconnect → 新建会话 → 重发 prompt，最多 2 次）。
# 不改退避策略、不碰契约、不影响任何评分口径。
def _patch_acp_ratelimit_reconnect() -> None:
    PATCH23 = True  # noqa: F841  (idempotency sentinel)
    cands = [
        Path("/workspace/researchclaw/llm/acp_client.py"),
        Path.cwd() / "researchclaw" / "llm" / "acp_client.py",
        Path("/workspace/researchclaw/llm/acp_client.py"),
    ]
    path = next((q for q in cands if q.is_file()), None)
    if path is None:
        print("[patch 23] acp_client.py not found, skipping")
        return
    text = path.read_text(encoding="utf-8")
    if "exceeded retry limit" in text:
        print("[patch 23] already patched")
        return
    old = '        "Query closed",\n    )\n    _MAX_RECONNECT_ATTEMPTS = 2'
    new = ('        "Query closed",\n'
           '        # See patch 23 in patch_autoresearchclaw_framework.py: ACP 撞到重试上限时\n'
           '        # 会把 "exceeded retry limit, last status: 429 Too Many Requests" 塞进 stderr。\n'
           '        # 那是中继临时限流，框架应当重连后重发，而不是一次就丢掉整轮。\n'
           '        "exceeded retry limit",\n'
           '        "Too Many Requests",\n'
           '    )\n'
           '    _MAX_RECONNECT_ATTEMPTS = 2')
    if old not in text:
        print("[patch 23] WARNING: _RECONNECT_ERRORS tail anchor not found")
        return
    path.write_text(text.replace(old, new, 1), encoding="utf-8")
    print(f"[patch 23] Patched {path.name}: 429/重试上限现在会触发重连")


if __name__ == "__main__":
    _patch_acp_ratelimit_reconnect()

print("All patches applied (incl. 23)")


# ── Patch 24: acpx 失败时把 stdout 尾部也带进异常，否则 patch 23 永远匹配不上 ──
# 2026-10-10。patch 23 把 "exceeded retry limit" / "Too Many Requests" 加进了
# _RECONNECT_ERRORS，但**框架根本看不到这些词**：实测它收到的异常文本只有
#     ACP prompt failed (exit 1): [acpx] session rc-... (01a123ee-...) · /workspace · agent connected
# 那段 429 的详细信息只存在于会话事件流里：
#     {"error": {"code": -32611, "message": "Internal error",
#                "data": {"message": "exceeded retry limit, last status: 429 Too Many Requests"}}}
# acpx 的 emitRequestedError 写 stderr 用的是 formatErrorMessage(error)，
# 而该错误的顶层 message 只是 "Internal error" —— 结论在嵌套的 data.message 里，
# 这正是「截断/取错片段」那一类老坑（同 patch 11 的教训）。
# 这里补上：非零退出时把 stdout 尾部一并有界地纳入异常文本，让关键词能被匹配到。
# 只扩大诊断信息，不改控制流。
def _patch_acp_error_include_stdout() -> None:
    PATCH24 = True  # noqa: F841  (idempotency sentinel)
    cands = [
        Path("/workspace/researchclaw/llm/acp_client.py"),
        Path.cwd() / "researchclaw" / "llm" / "acp_client.py",
        Path("/workspace/researchclaw/llm/acp_client.py"),
    ]
    path = next((q for q in cands if q.is_file()), None)
    if path is None:
        print("[patch 24] acp_client.py not found, skipping")
        return
    text = path.read_text(encoding="utf-8")
    if "stdout_tail_for_matching" in text:
        print("[patch 24] already patched")
        return
    old = ('        if result.returncode != 0:\n'
           '            stderr = (result.stderr or "").strip()\n'
           '            raise RuntimeError(f"ACP prompt failed (exit {result.returncode}): {stderr}")')
    new = ('        if result.returncode != 0:\n'
           '            stderr = (result.stderr or "").strip()\n'
           '            # See patch 24 in patch_autoresearchclaw_framework.py: acpx 把真正的\n'
           '            # 结论（例如 429 / exceeded retry limit）放在嵌套字段里，而它写 stderr\n'
           '            # 时用的是顶层 message（只有 "Internal error"）。把 stdout 尾部一并有界\n'
           '            # 带上，_RECONNECT_ERRORS 才可能匹配到；同时留证便于事后诊断。\n'
           '            _stdout_tail_for_matching = (result.stdout or "").strip()[-4000:]\n'
           '            _detail = stderr\n'
           '            if _stdout_tail_for_matching and _stdout_tail_for_matching not in _detail:\n'
           '                _NL = chr(10)\n'
           '                _detail = (f"{stderr}{_NL}[stdout-tail] {_stdout_tail_for_matching}"\n'
           '                           if stderr else _stdout_tail_for_matching)\n'
           '            raise RuntimeError(\n'
           '                f"ACP prompt failed (exit {result.returncode}): {_detail}"\n'
           '            )')
    if old not in text:
        print("[patch 24] WARNING: _send_prompt_cli raise site not found")
        return
    path.write_text(text.replace(old, new, 1), encoding="utf-8")
    print(f"[patch 24] Patched {path.name}: acpx 失败时附带 stdout 尾部")


if __name__ == "__main__":
    _patch_acp_error_include_stdout()

print("All patches applied (incl. 24)")


# ── Patch 25: acpx 不给细节时，从会话事件流里把真实错误取出来 ──────────────
# 2026-10-10。patch 24 证明了一件事：acpx 失败时 **stderr 只有 banner、
# stdout 只是 agent 的部分输出**，真正的错误它两个流都没写。三次实测
# （F04×mc×the model）的真实根因都在 `.acpx/sessions/<id>.stream.ndjson` 的最后一条：
#   {"error": {"code": -32603, "message": "Internal error",
#              "data": {"message": "exceeded retry limit, last status: 429 Too Many Requests",
#                       "ACP_error_info": {"response_too_many_failed_attempts":
#                                            {"http_status_code": 429}}}}}
# 框架看不到它 → patch 23 的白名单永远匹配不上 → 重连永不触发。
#
# 这里做 best-effort 的反查：非零退出时，去 cwd 下的 .acpx/sessions 取最新的
# 事件流，从尾部有界地找最后一条 error 事件，附到异常文本里。
# 全程 try/except —— 拿不到就退回原行为，绝不影响控制流。
# 同时把读取上限压得很小（尾部 32KB），避免在大 run 上产生额外开销。
def _patch_acp_read_session_error() -> None:
    PATCH25 = True  # noqa: F841  (idempotency sentinel)
    cands = [
        Path("/workspace/researchclaw/llm/acp_client.py"),
        Path.cwd() / "researchclaw" / "llm" / "acp_client.py",
        Path("/workspace/researchclaw/llm/acp_client.py"),
    ]
    path = next((q for q in cands if q.is_file()), None)
    if path is None:
        print("[patch 25] acp_client.py not found, skipping")
        return
    text = path.read_text(encoding="utf-8")
    if "acpx-session-error" in text:
        print("[patch 25] already patched")
        return
    anchor = ('            _stdout_tail_for_matching = (result.stdout or "").strip()[-4000:]\n'
              '            _detail = stderr\n')
    inject = (
        '            _stdout_tail_for_matching = (result.stdout or "").strip()[-4000:]\n'
        '            # See patch 25: acpx writes the real error to neither stream; the only\n'
        '            # place it lands is the session event stream. Best-effort, bounded read.\n'
        '            _sess_err = ""\n'
        '            try:\n'
        '                import pathlib as _pl\n'
        '                _sd = _pl.Path(self._abs_cwd()) / ".acpx" / "sessions"\n'
        '                _streams = sorted(\n'
        '                    _sd.glob("*.stream.ndjson"),\n'
        '                    key=lambda _x: _x.stat().st_mtime,\n'
        '                    reverse=True,\n'
        '                )\n'
        '                if _streams:\n'
        '                    with _streams[0].open("rb") as _fh:\n'
        '                        _fh.seek(0, 2)\n'
        '                        _sz = _fh.tell()\n'
        '                        _fh.seek(max(0, _sz - 32768))\n'
        '                        _tail = _fh.read().decode("utf-8", "replace")\n'
        '                    for _line in reversed(_tail.splitlines()):\n'
        '                        if chr(34) + "error" + chr(34) in _line:\n'
        '                            _sess_err = _line[-1500:]\n'
        '                            break\n'
        '            except Exception:\n'
        '                _sess_err = ""\n'
        '            _detail = stderr\n'
        '            if _sess_err and _sess_err not in _detail:\n'
        '                _detail = f"{_detail}{chr(10)}[acpx-session-error] {_sess_err}"\n'
    )
    if anchor not in text:
        print("[patch 25] WARNING: patch-24 anchor not found (apply 24 first)")
        return
    text = text.replace(anchor, inject, 1)
    # 让 patch 24 那段用新的 _detail 起点不再重复拼 stdout
    old24 = ('            if _stdout_tail_for_matching and _stdout_tail_for_matching not in _detail:\n'
             '                _NL = chr(10)\n'
             '                _detail = (f"{stderr}{_NL}[stdout-tail] {_stdout_tail_for_matching}"\n'
             '                           if stderr else _stdout_tail_for_matching)\n')
    new24 = ('            if _stdout_tail_for_matching and _stdout_tail_for_matching not in _detail:\n'
             '                _NL = chr(10)\n'
             '                _detail = f"{_detail}{_NL}[stdout-tail] {_stdout_tail_for_matching}"\n')
    if old24 in text:
        text = text.replace(old24, new24, 1)
    else:
        print("[patch 25] WARNING: patch-24 stdout merge not rewritten")
    path.write_text(text, encoding="utf-8")
    print(f"[patch 25] Patched {path.name}: 失败时从会话事件流反查真实错误")


if __name__ == "__main__":
    _patch_acp_read_session_error()

print("All patches applied (incl. 25)")
