"""Start the VeriLoop OpenAI-compatible research agent through its native CLI."""

from __future__ import annotations

import os
from urllib.parse import urlsplit

endpoint = urlsplit(os.environ["OPENAI_BASE_URL"])
if (
    endpoint.scheme not in ("http", "https")
    or not endpoint.hostname
    or endpoint.username
    or endpoint.password
):
    raise SystemExit("OPENAI_BASE_URL must be an HTTP(S) API base URL without credentials")

# Ensure required provider variables are present before exec.
_ = os.environ["OPENAI_API_KEY"]
_ = os.environ["OPENAI_MODEL"]

agent_script = os.environ.get("VERILOOP_ARENA_AGENT", "/opt/framework/tools/arena_agent.py")
os.execvp("python3", ["python3", agent_script])
