"""Compatibility patch for AutoResearchClaw's empty topic_init goal.

Why this exists
---------------
The pinned AutoResearchClaw tree writes `resp.content` to `stage-01/goal.md`
without checking it. A reasoning-heavy model can return an empty final content
(e.g. the completion budget was consumed) and the stage still returns DONE;
the executor then fails with `Missing or empty output: goal.md`, which hides the
real LLM failure.

This adapter-level patch mirrors the upstream `code_generation` R13-3 pattern:
use a larger default budget, retry once with 32768 tokens when the content is
empty, and raise a concrete error instead of writing a zero-byte goal. It does
not invent goal text or substitute a model.

The patch is applied at container start by `launch.py`; the upstream source is
never modified on the host.
"""
from __future__ import annotations

from pathlib import Path

DEFAULT_TOPIC_PATH = Path(
    "/opt/framework/researchclaw/pipeline/stage_impls/_topic.py"
)

_ORIGINAL = '''        resp = llm.chat(
            [{"role": "user", "content": sp.user}],
            system=sp.system,
        )
        goal_md = resp.content
'''

_PATCHED = '''        _topic_max_tokens = sp.max_tokens or 8192
        resp = llm.chat(
            [{"role": "user", "content": sp.user}],
            system=sp.system,
            max_tokens=_topic_max_tokens,
        )
        goal_md = resp.content
        if not goal_md.strip():
            logger.warning(
                "topic_init returned empty content (finish_reason=%s, tokens=%s); "
                "retrying with 32768 tokens",
                getattr(resp, "finish_reason", "unknown"),
                getattr(resp, "total_tokens", 0),
            )
            resp = llm.chat(
                [{"role": "user", "content": sp.user}],
                system=sp.system,
                max_tokens=32768,
            )
            goal_md = resp.content
        if not goal_md.strip():
            raise RuntimeError(
                "topic_init returned an empty goal after retry "
                f"(finish_reason={getattr(resp, 'finish_reason', 'unknown')}, "
                f"tokens={getattr(resp, 'total_tokens', 0)})"
            )
'''

_MARKER = "topic_init returned an empty goal after retry"


def patch_topic_init(path: Path = DEFAULT_TOPIC_PATH) -> bool:
    """Patch the installed framework source.

    Returns True when the file was changed, False when it was already patched.
    Raises SystemExit with a concrete message when the pinned upstream snippet
    is absent, so a silent no-op cannot be mistaken for a fix.
    """
    path = Path(path)
    try:
        source = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise SystemExit(f"topic_init patch target is unreadable: {path}: {exc}") from exc
    if _MARKER in source:
        return False
    if _ORIGINAL not in source:
        raise SystemExit(
            f"topic_init patch target not found in {path}; "
            "the pinned upstream snippet changed, review the adapter patch"
        )
    path.write_text(source.replace(_ORIGINAL, _PATCHED, 1), encoding="utf-8")
    return True