PSYDEFDETECT METHOD-FREE EXPERIMENT CONTRACT

Design exactly two materially different, directly executable conditions and no ablations.
Choose both method names, representations, model families, and configuration details yourself
from the installed dependency allowlist. The host must not select or imply a baseline,
algorithm family, feature representation, architecture, hyperparameter, or experiment order.
The two conditions must be scientifically motivated and distinguish the hypothesis in the
framework-authored `research_idea.json`.

The dataset is `/dataset/PsyDefConv.json`, a top-level JSON list. Each row has `id` (string), `dialogue_id` (string), `dialogue` (list of `{text, speaker}` objects), `current_text` (string), and, for training rows only, `label` (integer 0-8). Rows selected by `eval_record_ids` have no label: the host keeps evaluation labels out of the container and owns the official score. Load the file with Python `json.load`, preserving each `row["id"]` exactly as a string including leading zeroes such as `"0001"`; do not use `pandas.read_json`, which may coerce those ids to integers. Join `/workspace/automation/psydefdetect_split.json` to rows by the unchanged `row["id"]`, using `train_record_ids` and `eval_record_ids`. Fit on train rows and write eval predictions; never read, require, fabricate, or assert a label for an eval row. For method selection, use a deterministic stratified holdout carved only from `train_record_ids` (fixed seed) or a training-only selection criterion. Do not invent CSV files, positional indices, another evaluation split, distant supervision, synthetic labels, or a different class count.

The primary metric is macro-F1 over positive labels 1-8, direction `maximize`. The plan must
explicitly state 9 classes (labels 0-8), exactly two total runs, and the fixed split and
filenames. `compute_budget.conditions` must contain the two framework-selected condition names.
Keep `ablations` empty. Do not request repeated seeds, grid search, significance tests,
bootstrap confidence intervals, downloads, package installation, or remote calls from
experiment code. Return only the framework's normal experiment-plan YAML.
