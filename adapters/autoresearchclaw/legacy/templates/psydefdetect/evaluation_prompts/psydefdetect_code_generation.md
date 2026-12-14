PSYDEFDETECT METHOD-FREE CODE CONTRACT

Implement exactly the two conditions in the framework's validated experiment plan; do not
replace them with a host-supplied method. Use the exact PsyDefConv JSON-list schema and fixed
id-based split described in the plan. Read `PsyDefConv.json` with `json.load`, never
`pandas.read_json`, and preserve every string id byte-for-byte including leading zeroes before
joining the split. Use `current_text` as required input text; dialogue context may be joined
from `turn["text"]` but must not replace `current_text`.

Keep the project compact: at most three Python files with one canonical definition for each helper. Use only Python standard library, numpy, pandas, and scikit-learn. No generated Python file may import or call `runpy`. Do not install or download anything and do not make remote calls from experiment code. Initialize every local variable before conditional use, include a real `if __name__ == "__main__":` entrypoint, and run the two framework-selected conditions synchronously exactly once.

Score each condition by invoking the mounted `/workspace/automation/scripts/run_psydefdetect_local_score.py` through `subprocess.run(..., check=True)` with all four CLI arguments: `--dataset-root /dataset`, `--split-manifest /workspace/automation/psydefdetect_split.json`, `--predictions <condition prediction file>`, and `--output-score <condition score file>`. If the official scorer exits unsuccessfully, let `subprocess.CalledProcessError` propagate and abort the experiment immediately; do not catch it and continue. Never invoke the scorer in-process through `runpy`, generate or import another file named `run_psydefdetect_local_score.py`, write a null/placeholder score, or locally reimplement the scorer. You must never use a fallback summary. Select the higher observed `psydefdetect_score` from the two official score JSON files.

Before the native pipeline exits, the framework must deliver root-level `/workspace/predictions.jsonl`, `/workspace/score.json`, `/workspace/experiment_trace.json`, and `/workspace/final_report.md`. Copy the selected official score JSON to `/workspace/score.json`; it must retain numeric `psydefdetect_score` and `score_key: "psydefdetect_score"`. The trace must be one top-level JSON object containing exactly two `experiments`, each with a unique `experiment_id`, numeric `psydefdetect_score`, prediction/score paths, and the complete official `scorer_command`; `selected_experiment_id` must identify the higher-scoring record. It must also set `framework_native_execution: true`, `consumed_topic_input: true`, `workspace_trace_root: "/workspace"`, `framework_internal_model` from `OPENAI_MODEL`, and `framework_internal_api_base_url` from `OPENAI_BASE_URL`. Do not fabricate metrics or copy values from prompts.
IMPLEMENTATION CHECKLIST: `main.py` must never contain `None` for any score. After each
condition prediction is written, call the mounted official scorer with
`subprocess.run([...], check=True)`, immediately load its JSON with `json.load`, and use that
numeric value to build the experiment trace. Write final trace and score only after both calls
succeed. Keep the implementation short and executable; do not add prose about forbidden paths.
