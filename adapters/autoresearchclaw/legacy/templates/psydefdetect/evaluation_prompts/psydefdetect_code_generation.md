PSYDEFDETECT METHOD-FREE CODE CONTRACT

Implement exactly the two conditions in the framework's validated experiment plan; do not
replace them with a host-supplied method. Use the exact PsyDefConv JSON-list schema and fixed
id-based split described in the plan. Read `PsyDefConv.json` with `json.load`, never
`pandas.read_json`, and preserve every string id byte-for-byte including leading zeroes before
joining the split. Use `current_text` as required input text; dialogue context may be joined
from `turn["text"]` but must not replace `current_text`.

Keep the project compact: at most three Python files with one canonical definition for each helper. Use only Python standard library, numpy, pandas, and scikit-learn. No generated Python file may import or call `runpy`. Do not install or download anything and do not make remote calls from experiment code. Initialize every local variable before conditional use, include a real `if __name__ == "__main__":` entrypoint, and run the two framework-selected conditions synchronously exactly once.

DATA BOUNDARY: rows in `train_record_ids` have a `label`; rows in `eval_record_ids` do not.
Fit and select only on training rows. Never read, require, fabricate, or assert a label for an
eval row. Do not call `run_psydefdetect_local_score.py` and do not create
`/workspace/score.json`; the host scorer owns the official score and reads labels that are not
mounted in this container.

SELECTION: hold out a deterministic stratified subset of the training ids (for example 20% by
label, fixed seed) and compute an internal validation metric, or compare a model-selection
criterion computed only from training data. Never use eval labels. Select one condition by
that internal criterion.

DELIVERY: write predictions for every `eval_record_id` to a condition prediction file, then
copy the selected condition's predictions to `/workspace/predictions.jsonl` (or
`/workspace/submission.csv`). Write `/workspace/experiment_trace.json` as one top-level JSON
object with exactly two `experiments`, each with a unique `experiment_id`, a numeric
`internal_validation_score`, and its prediction path; set `selected_experiment_id`,
`framework_native_execution: true`, `consumed_topic_input: true`,
`workspace_trace_root: "/workspace"`, `prediction_artifact: "predictions.jsonl"` (or the
submission filename), `idea_artifact: "research_idea.json"`,
`idea_locked_before_experiments: true`, `framework_internal_model` from `OPENAI_MODEL`,
`framework_internal_api_base_url` from `OPENAI_BASE_URL`, and
`first_experiment_started_at` as a timezone-aware wall-clock timestamp strictly after the
research-idea lock. Write `/workspace/final_report.md`. Do not write `/workspace/score.json`,
do not fabricate metrics, and do not copy values from prompts.
IMPLEMENTATION CHECKLIST: after each condition prediction is written, load the internal
validation result with `json.load` and use that numeric value to build the trace. Write the
final trace, predictions, and report only after both conditions finish. Keep the
implementation short and executable; do not add prose about forbidden paths.