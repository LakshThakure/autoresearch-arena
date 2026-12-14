"""Configure and invoke the upstream researchclaw pipeline once."""

import json
import os
import subprocess
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from topic_init_patch import patch_topic_init  # noqa: E402
import autoresearchclaw_legacy as legacy  # noqa: E402
import handoff  # noqa: E402


def _run_generic(workspace: Path, objective: str, name: str) -> int:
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
    completed = subprocess.run([
        'researchclaw', 'run', '--config', str(config_path), '--topic', objective,
        '--output', str(workspace / 'native-artifacts'), '--auto-approve',
        '--no-graceful-degradation',
    ])
    return completed.returncode


def _run_psydefdetect(workspace: Path, objective: str, name: str) -> int:
    attempt = os.environ.get('ARENA_ATTEMPT_ID') or uuid.uuid4().hex[:12]
    artifact_root = workspace / 'artifacts' / f'psydefdetect-{attempt}'
    legacy.prepare_workspace(
        workspace=workspace,
        framework_root=Path('/opt/framework'),
        topic=name,
        artifact_root=artifact_root,
        model=os.environ['OPENAI_MODEL'],
        base_url=os.environ['OPENAI_BASE_URL'],
    )
    contract = (workspace / 'automation' / 'execution_contract.md').read_text(encoding='utf-8')
    topic = objective + "\n\n" + contract
    env = {**os.environ, 'PYTHONPATH': str(workspace)}
    completed = subprocess.run([
        sys.executable, '-m', 'researchclaw.cli', 'run',
        '--config', str(workspace / 'config.psydefdetect.yaml'),
        '--topic', topic,
        '--output', str(artifact_root),
        '--auto-approve',
    ], cwd=str(workspace), env=env)
    if completed.returncode:
        return completed.returncode
    legacy.verify_idea(workspace)
    handoff.promote(name, workspace, artifact_root)
    return 0


def main() -> int:
    workspace = Path(os.environ['WORKSPACE'])
    prompt_path = Path(os.environ.get('ARENA_PROMPT', '/input/prompt.txt'))
    objective = prompt_path.read_text(encoding='utf-8')
    name = os.environ['ARENA_TOPIC']
    (workspace / 'knowledge').mkdir(exist_ok=True)
    if name == 'psydefdetect':
        return _run_psydefdetect(workspace, objective, name)
    return _run_generic(workspace, objective, name)


if __name__ == '__main__':
    raise SystemExit(main())