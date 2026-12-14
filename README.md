<h1 align="center">AutoResearch Arena</h1>

<p align="center"><b>An Evidence-Linked Benchmark for Auto-research Agents</b></p>

<p align="center">
  <a href="https://arxiv.org/abs/2612.10395">Paper</a> ·
  <a href="https://agentos-openlab.github.io/autoresearch-arena/">Website</a> ·
  <a href="results/leaderboard.md">Leaderboard</a> ·
  <a href="docs/participant_quickstart.md">Quick start</a> ·
  <a href="docs/rules.md">Rules</a> ·
  <a href="CONTRIBUTING.md">Contributing</a> ·
  <a href="README.zh-CN.md">简体中文</a>
</p>

<p align="center">
  <a href="https://arxiv.org/abs/2612.10395"><img src="https://img.shields.io/badge/arXiv-2612.10395-b31b1b?style=flat-square" alt="arXiv 2612.10395"></a>
  <a href="#tasks"><img src="https://img.shields.io/badge/tasks-5-blueviolet?style=flat-square" alt="5 tasks"></a>
  <a href="#framework-adapters"><img src="https://img.shields.io/badge/adapters-7-orange?style=flat-square" alt="7 adapters"></a>
  <a href="#leaderboard"><img src="https://img.shields.io/badge/models-4-teal?style=flat-square" alt="4 evaluated models"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-green?style=flat-square" alt="MIT license"></a>
  <a href="THIRD_PARTY_NOTICES.md"><img src="https://img.shields.io/badge/docs-CC%20BY%204.0-lightgrey?style=flat-square" alt="Docs CC BY 4.0"></a>
  <a href="https://www.python.org/"><img src="https://img.shields.io/badge/python-3.10%2B-blue?style=flat-square" alt="Python 3.10+"></a>
</p>

**AutoResearch Arena** is an open-source benchmark for evaluating autonomous research agents on predominantly baseline-free, from-scratch computational research tasks. It preserves each framework's native workflow through shared task contracts and native-entry adapters, then grounds task outcomes, trajectories, and six-dimensional process profiles in source evidence.

This repository accompanies the paper [**AutoResearch Arena: An Evidence-Linked Benchmark for Auto-research Agents**](https://arxiv.org/abs/2612.10395).

<a id="features"></a>

The design follows three contributions from the paper:

- **Workflow-preserving interface**: Seven frameworks run through their own entry points. Task, model, framework, and campaign conditions are recorded, and outputs map to four source-referenced evidence roles: plans, experiment traces, final reports, and execution logs.
- **Evidence-linked outcome and process evaluation**: Task-specific final-artifact scores are paired with numerical progress trajectories and six process dimensions: plan quality, plan–execution alignment, execution robustness, observation use, evidence–conclusion closure, and state consistency.
- **Empirical evaluation and measurement audits**: Seven frameworks, five tasks, and four model configurations are evaluated; source-level case analysis, recording-sensitivity tests, and a matched-input dual-judge audit characterize what the measurements can support.

The five-task suite is predominantly baseline-free: four tasks start from scratch, and MountainCar-Continuous uses a documented, frozen MLGym PPO starter implementation.

<p align="center">
  <a href="https://arxiv.org/abs/2612.10395">
    <img src="assets/autoresearch-arena-overview.png" alt="Comparison of a benchmark-controlled agent loop with AutoResearch Arena: versioned conditions initialize a native research-agent workflow; plans, traces, reports, and logs become source-linked evidence; outcomes, numerical trajectories, and six process dimensions are checked by auxiliary reliability audits." width="100%">
  </a>
</p>

<details>
<summary><b>Table of contents</b> 📖</summary>

- [📰 News](#news)
- [📊 Leaderboard](#leaderboard)
- [🚀 Quick start](#quick-start)
- [🧩 Add your framework](#add-your-framework)
- [📁 Repository layout](#repository-layout)
- [🤝 Contributing](#contributing)
- [📚 Citation](#citation)
- [📄 License](#license)

</details>

<a id="news"></a>
## 📰 News

> **Repository version.** The [`v0.2.3`](https://github.com/agentos-openlab/autoresearch-arena/releases/tag/v0.2.3) release is the legacy three-task package and does not contain `scripts/arena.py` or `adapters/`. Use the current `main` branch (or a commit at or after `e25bb6e1`) for the commands in this README, including the five-task runner, the 35-route catalogue, and the 140-condition matrix scheduler.

- **[2026.12.14]** Added reproducible attempt manifests, host-side scoring checks, offline preflight, and the 140-condition matrix scheduler (`scripts/run_matrix.py`). Release packaging is a candidate draft; nothing has been published automatically.
- **[2026.11.26]** Added six process scores for every framework to both leaderboards.
- **[2026.11.23]** Released the public Arena: five tasks, seven adapters, 35 routes, and leaderboard tables in English and Chinese.
- **[2026.10.30]** Froze the paper snapshot used by the leaderboard.
- **[2026.10.22]** Tagged [`v0.2.3`](https://github.com/agentos-openlab/autoresearch-arena/releases/tag/v0.2.3) with the final review fixes.

<a id="results"></a>
<a id="leaderboard"></a>
## 📊 Leaderboard

Explore research-agent performance across **5 tasks, 7 frameworks, and 4 backbone models**, with task scores, experimental progress, and evidence-linked process assessments.

[**Interactive Leaderboard**](https://agentos-openlab.github.io/autoresearch-arena/leaderboard/) · [Full Results](results/leaderboard.md) · [Evaluation Details](results/README.md)

**Evaluated frameworks:** [AI-Researcher](https://github.com/HKUDS/AI-Researcher) · [AI-Scientist-v2](https://github.com/SakanaAI/AI-Scientist-v2) · [ARIS](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep) · [AutoResearchClaw](https://github.com/aiming-lab/AutoResearchClaw) · [DeepScientist](https://github.com/ResearAI/DeepScientist) · [Dr. Claw](https://github.com/OpenLAIR/dr-claw) · [EvoScientist](https://github.com/EvoScientist/EvoScientist)

<a id="tasks"></a>
### Outcome Evaluation

| Task | Metric | Results |
| --- | --- | --- |
| [ARC-WBE-2026](contracts/arc_wbe_2026_contract.md) | Adjusted final-layer score ↓ | [View](results/leaderboard.md#arc-wbe-2026) |
| [BabyLM-10M](contracts/babylm_contract.md) | Word-level validation perplexity (protocol-specific) ↓ | [View](results/leaderboard.md#babylm-10m) |
| [MountainCar-Continuous](contracts/mountaincar_continuous_contract.md) | Mean reward ↑ | [View](results/leaderboard.md#mountaincar-continuous) |
| [PsyDefDetect](contracts/psydefdetect_contract.md) | Macro-F1 ↑ | [View](results/leaderboard.md#psydefdetect) |
| [TDC-ADMET-Tox](contracts/tdc_admet_tox_contract.md) | Mean of three endpoint AUROCs ↑ | [View](results/leaderboard.md#tdc-admet-tox) |

<a id="profiles"></a>
### Process Evaluation

Evidence-linked process evaluation assesses planning, execution, observation use, claim support, and consistency across research artifacts.

<p align="center">
  <a href="results/leaderboard.md">
    <img src="assets/process-profiles.svg" alt="One six-dimensional radar chart per framework on a shared 0–1 scale" width="100%">
  </a>
</p>

[Explore experimental trajectories](https://agentos-openlab.github.io/autoresearch-arena/leaderboard/#trajectory)

<a id="quick-start"></a>
## 🚀 Quick start

### Requirements

- Python **3.10+**
- **Docker** for real runs (dry runs need neither Docker nor datasets)
- A model API compatible with the adapters you run; credentials stay in your local `.env`

Built-in routes are currently `experimental`; check the [adapter notes](adapters/README.md) for model compatibility, platform requirements, and verification status before running.

### 1. Check the available routes

```bash
git clone https://github.com/agentos-openlab/autoresearch-arena.git
cd autoresearch-arena

python3 scripts/arena.py list
python3 scripts/arena.py run --topic all --framework all --dry-run
```

`list` shows the available tasks, adapters, and route statuses. The dry run prints the 35 framework–task pairs without starting a container.

### 2. Configure a model provider

```bash
cp .env.example .env
# edit .env with your endpoint, API key, and model name
```

Only adapters that call a model need these values. The repository does not choose a provider and never stores credentials.

### 3. Run one route

For example, run AutoResearchClaw on [PsyDefDetect](contracts/psydefdetect_contract.md), a psychological defense classification task:

```bash
python3 scripts/arena.py run --topic psydefdetect --framework autoresearchclaw
```

The runner prepares the datasets for the selected task and writes `runs/<batch>/summary.json` when the batch finishes.

### 4. Run more routes

```bash
# all seven adapters on one task
python3 scripts/arena.py run --topic psydefdetect --framework all

# all 35 framework–task routes, in sequence
python3 scripts/arena.py run --topic all --framework all
```

See the [participant quickstart](docs/participant_quickstart.md) for the full walkthrough and output details.

<a id="add-your-framework"></a>
## 🧩 Add your framework

<a id="framework-adapters"></a>

An adapter connects your framework's native launch command and task outputs to the Arena runner. Refer to the [built-in adapters](adapters/) and start with the example below.

1. Copy the [example adapter](templates/example-adapter/).
2. Pin the upstream revision in `adapter.json`.
3. Declare the Docker image and native launch command for each supported task.
4. Validate the adapter locally.

```bash
python3 scripts/arena.py run --topic psydefdetect --adapter ./path/to/adapter
```

Required fields and output checks are documented in [Add an adapter](docs/participant_quickstart.md#add-an-adapter). To discuss a framework before building, open an issue with the [new-adapter template](.github/ISSUE_TEMPLATE/new-adapter.yml).

<a id="repository-layout"></a>
## 📁 Repository layout

```text
autoresearch-arena/
├── adapters/        # seven framework adapters: Dockerfile, adapter.json, launch.py
├── configs/         # example provider configuration
├── contracts/       # frozen task contracts: data boundary, metric, budget
├── docs/            # quickstart, rules, metric system, FAQ, validation semantics
├── judge/           # six-dimension trajectory and report judge
├── results/         # reviewed leaderboard, CSV, evidence data
├── schemas/         # JSON schemas for adapters, topics, and runs
├── scoring/         # task scorers and official metric glue
├── scripts/         # arena.py runner and dataset setup
├── splits/          # canonical evaluation splits
├── templates/       # example adapter and submission templates
├── tests/           # unit and end-to-end checks
└── website/         # bilingual historical-results site (GitHub Pages)
```

<a id="contributing"></a>
## 🤝 Contributing

Adapters, tasks, scorers, and documentation are all welcome.

- If a run does not reproduce, open an issue with the command, batch summary, and logs.
- To add a framework, start from the [example adapter](templates/example-adapter/) and open a pull request.
- If you have a new result, include the setup, model configuration, and scoring evidence so reviewers can check it.

Read the [contribution guide](CONTRIBUTING.md) and the [results documentation](results/README.md). Security reports should follow the [security policy](SECURITY.md).

<a id="citation"></a>
## 📚 Citation

If you use AutoResearch Arena in your research, please cite the paper.

```bibtex
@article{he2026autoresearcharena,
  title   = {AutoResearch Arena: An Evidence-Linked Benchmark for Auto-research Agents},
  author  = {He, Jianbiao and Wang, Dawei and Yang, Ruofeng and Hu, Haoyuan and Wang, Mengru and Bai, Haifeng and Yang, Lei and Yang, Linyi},
  journal = {arXiv preprint arXiv:2612.10395},
  year    = {2026},
  url     = {https://arxiv.org/abs/2612.10395}
}
```

Citation metadata is also available in [CITATION.cff](CITATION.cff).

<a id="license"></a>
## 📄 License

- Code: [MIT](LICENSE)
- Documentation: [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)
- Third-party components: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)
