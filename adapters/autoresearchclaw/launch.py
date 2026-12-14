"""Configure and invoke the upstream researchclaw pipeline once."""

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from topic_init_patch import patch_topic_init  # noqa: E402


workspace = Path(os.environ['WORKSPACE'])
objective = Path('/input/prompt.txt').read_text(encoding='utf-8')
name = os.environ['ARENA_TOPIC']
(workspace / 'knowledge').mkdir(exist_ok=True)
config = {
    'project': {'name': name, 'mode': 'full-auto'},
    'research': {'topic': name},
    'runtime': {'timezone': 'UTC'},
    'notifications': {'channel': 'terminal'},
    'knowledge_base': {'backend': 'markdown', 'root': str(workspace / 'knowledge')},
    'llm': {
        'provider': 'openai-compatible',
        'base_url': os.environ['OPENAI_BASE_URL'],
        'api_key_env': 'OPENAI_API_KEY',
        'primary_model': os.environ['OPENAI_MODEL'],
        'fallback_models': [],
    },
    'experiment': {
        'mode': 'sandbox',
        'max_iterations': 4,
        'time_budget_sec': 900,
        'metric_direction': 'minimize' if name in {'arc_wbe_2026', 'babylm'} else 'maximize',
        'sandbox': {'python_path': sys.executable},
    },
}
config_path = Path('/tmp/researchclaw-arena.yaml')
# JSON is a subset of YAML and quotes user-provided values correctly.
config_path.write_text(json.dumps(config), encoding='utf-8')
# Empty topic_init content is an LLM failure, not a valid zero-byte goal.
patch_topic_init()
os.execvp('researchclaw', [
    'researchclaw', 'run', '--config', str(config_path), '--topic', objective,
    '--output', str(workspace / 'native-artifacts'), '--auto-approve',
    '--no-graceful-degradation',
])
