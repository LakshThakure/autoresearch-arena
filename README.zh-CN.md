<h1 align="center">AutoResearch Arena</h1>

<p align="center"><b>面向自动科研 Agent 的证据关联基准</b></p>

<p align="center">
  <a href="https://arxiv.org/abs/2612.10395">论文</a> ·
  <a href="https://agentos-openlab.github.io/autoresearch-arena/zh/">基准网站</a> ·
  <a href="results/leaderboard.zh-CN.md">榜单</a> ·
  <a href="docs/participant_quickstart.zh-CN.md">快速开始</a> ·
  <a href="docs/rules.md">比赛规则</a> ·
  <a href="CONTRIBUTING.md">参与贡献</a> ·
  <a href="README.md">English</a>
</p>

<p align="center">
  <a href="https://arxiv.org/abs/2612.10395"><img src="https://img.shields.io/badge/arXiv-2612.10395-b31b1b?style=flat-square" alt="arXiv 2612.10395"></a>
  <a href="#tasks"><img src="https://img.shields.io/badge/tasks-5-blueviolet?style=flat-square" alt="5 项任务"></a>
  <a href="#framework-adapters"><img src="https://img.shields.io/badge/adapters-7-orange?style=flat-square" alt="7 个适配器"></a>
  <a href="#leaderboard"><img src="https://img.shields.io/badge/models-4-teal?style=flat-square" alt="4 个评测模型"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-green?style=flat-square" alt="MIT 许可"></a>
  <a href="THIRD_PARTY_NOTICES.md"><img src="https://img.shields.io/badge/docs-CC%20BY%204.0-lightgrey?style=flat-square" alt="文档 CC BY 4.0"></a>
  <a href="https://www.python.org/"><img src="https://img.shields.io/badge/python-3.10%2B-blue?style=flat-square" alt="Python 3.10+"></a>
</p>

**AutoResearch Arena** 是一个面向自主科研 Agent 的开源基准，任务以无基线（baseline-free）、从零实现的计算科研为主。它通过共享任务契约和原生入口适配器保留各框架的原生流程，并将任务结果、数值轨迹和六维过程画像关联到来源证据。

本仓库提供论文 [**AutoResearch Arena: An Evidence-Linked Benchmark for Auto-research Agents**](https://arxiv.org/abs/2612.10395) 的配套代码与资源。

<a id="features"></a>

设计对应论文的三项贡献：

- **保留原生流程的评测接口**：七个框架通过各自的原生入口运行；任务、模型、框架和评测批次条件被记录，输出映射为四类带来源引用的证据角色：计划、实验轨迹、最终报告和执行日志。
- **证据关联的结果与过程评估**：任务专属的最终产物成绩，配合数值进展轨迹和六个过程维度：计划质量、计划—执行一致性、执行稳健性、观察利用、证据—结论闭合、状态一致性。
- **实证评测与测量审计**：覆盖七个框架、五项任务和四个模型配置；通过来源级案例分析、记录敏感性测试和相同输入下的双评审审计，说明这些测量能够支持什么结论。

五项任务以无基线为主：四项从零开始，MountainCar-Continuous 使用一个已记录、冻结的 MLGym PPO 起始实现。

<p align="center">
  <a href="https://arxiv.org/abs/2612.10395">
    <img src="assets/autoresearch-arena-overview.png" alt="基准控制的 Agent 循环与 AutoResearch Arena 的对比：版本化条件初始化原生科研流程；计划、轨迹、报告和日志成为可追溯证据；结果、数值轨迹和六个过程维度接受辅助可靠性审计的检查。" width="100%">
  </a>
</p>

<details>
<summary><b>目录</b> 📖</summary>

- [📰 动态](#news)
- [📊 榜单](#leaderboard)
- [🚀 快速开始](#quick-start)
- [🧩 接入自己的框架](#add-your-framework)
- [📁 仓库结构](#repository-layout)
- [🤝 参与贡献](#contributing)
- [📚 引用](#citation)
- [📄 许可](#license)

</details>

<a id="news"></a>
## 📰 动态

> **仓库版本说明。** [`v0.2.3`](https://github.com/agentos-openlab/autoresearch-arena/releases/tag/v0.2.3) 是旧的三任务发布包，不包含 `scripts/arena.py` 和 `adapters/`。本 README 中的五任务运行器、35 条路由目录和 140 条件矩阵调度命令，请使用当前 `main` 分支或 `e25bb6e1` 之后的提交。

- **[2026.12.14]** 新增可复核的 attempt 清单、主机侧评分校验、离线预检和 140 条件矩阵调度器（`scripts/run_matrix.py`）。发布包仅为候选草稿，未自动发布。
- **[2026.11.26]** 为中英文榜单补充每个框架的六项过程评分。
- **[2026.11.23]** 公开发布 Arena：五项任务、七个适配器、35 条路线，以及中英文榜单。
- **[2026.10.30]** 冻结榜单使用的论文快照。
- **[2026.10.22]** 发布 [`v0.2.3`](https://github.com/agentos-openlab/autoresearch-arena/releases/tag/v0.2.3)，完成最后一轮评审修复。

<a id="results"></a>
<a id="leaderboard"></a>
## 📊 榜单

查看科研智能体在 **5 项任务、7 个框架和 4 个骨干模型**下的表现，包括任务成绩、实验进展，以及关联证据的过程评估。

[**交互式榜单**](https://agentos-openlab.github.io/autoresearch-arena/zh/leaderboard/) · [完整结果](results/leaderboard.zh-CN.md) · [评测说明](results/README.md)

**已评测框架：** [AI-Researcher](https://github.com/HKUDS/AI-Researcher) · [AI-Scientist-v2](https://github.com/SakanaAI/AI-Scientist-v2) · [ARIS](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep) · [AutoResearchClaw](https://github.com/aiming-lab/AutoResearchClaw) · [DeepScientist](https://github.com/ResearAI/DeepScientist) · [Dr. Claw](https://github.com/OpenLAIR/dr-claw) · [EvoScientist](https://github.com/EvoScientist/EvoScientist)

<a id="tasks"></a>
### 结果评估

| 任务 | 指标 | 成绩 |
| --- | --- | --- |
| [ARC-WBE-2026](contracts/arc_wbe_2026_contract.md) | 调整后的末层得分 ↓ | [查看](results/leaderboard.zh-CN.md#arc-wbe-2026) |
| [BabyLM-10M](contracts/babylm_contract.md) | 词级验证集困惑度（按验证协议分别报告）↓ | [查看](results/leaderboard.zh-CN.md#babylm-10m) |
| [MountainCar-Continuous](contracts/mountaincar_continuous_contract.md) | 平均奖励 ↑ | [查看](results/leaderboard.zh-CN.md#mountaincar-continuous) |
| [PsyDefDetect](contracts/psydefdetect_contract.md) | Macro-F1 ↑ | [查看](results/leaderboard.zh-CN.md#psydefdetect) |
| [TDC-ADMET-Tox](contracts/tdc_admet_tox_contract.md) | 三个端点 AUROC 的均值 ↑ | [查看](results/leaderboard.zh-CN.md#tdc-admet-tox) |

<a id="profiles"></a>
### 过程评估

基于关联证据的六维过程评估，考察研究规划、实验执行、观察利用、结论的证据支持，以及科研产物之间的一致性。

<p align="center">
  <a href="results/leaderboard.zh-CN.md">
    <img src="assets/process-profiles.svg" alt="七个框架各自的六维雷达图，统一使用 0–1 刻度" width="100%">
  </a>
</p>

[查看实验进展轨迹](https://agentos-openlab.github.io/autoresearch-arena/zh/leaderboard/#trajectory)

<a id="quick-start"></a>
## 🚀 快速开始

### 环境要求

- Python **3.10+**
- 实际运行需要 **Docker**（试运行不需要 Docker 或数据集）
- 与所运行适配器兼容的模型 API；凭据只保存在本机 `.env`

内置路线目前均为 `experimental`；实际运行前请查看[适配器说明](adapters/README.md)中的模型、平台要求与验证状态。

### 1. 查看可用路线

```bash
git clone https://github.com/agentos-openlab/autoresearch-arena.git
cd autoresearch-arena

python3 scripts/arena.py list
python3 scripts/arena.py run --topic all --framework all --dry-run
```

`list` 会列出可用任务、适配器和路线状态。试运行只打印 35 组框架–任务组合，不启动容器。

### 2. 配置模型服务

```bash
cp .env.example .env
# 在 .env 中填写服务地址、API Key 和模型名
```

只有需要调用模型的适配器才需要这些配置。仓库不指定服务商，也不保存凭据。

### 3. 运行一条路线

以 AutoResearchClaw 运行心理防御机制分类任务 [PsyDefDetect](contracts/psydefdetect_contract.md) 为例：

```bash
python3 scripts/arena.py run --topic psydefdetect --framework autoresearchclaw
```

运行器会准备所选任务的数据集，并在批次结束后写出 `runs/<batch>/summary.json`。

### 4. 运行更多路线

```bash
# 在同一任务上运行全部七个适配器
python3 scripts/arena.py run --topic psydefdetect --framework all

# 按顺序运行完整的 35 条路线
python3 scripts/arena.py run --topic all --framework all
```

完整流程和产物说明见[参与者快速开始](docs/participant_quickstart.zh-CN.md)。

<a id="add-your-framework"></a>
## 🧩 接入自己的框架

<a id="framework-adapters"></a>

适配器将框架的原生启动命令和任务产物接入 Arena 运行器。可参考[内置适配器](adapters/)，并从下面的示例开始接入。

1. 复制[示例适配器](templates/example-adapter/)。
2. 在 `adapter.json` 中固定上游版本。
3. 为每个支持的任务声明 Docker 镜像和原生启动命令。
4. 在本地验证适配器。

```bash
python3 scripts/arena.py run --topic psydefdetect --adapter ./path/to/adapter
```

清单字段和产物要求见[添加适配器](docs/participant_quickstart.zh-CN.md#添加适配器)。构建前想讨论框架，可以使用 [new-adapter 模板](.github/ISSUE_TEMPLATE/new-adapter.yml) 开 Issue。

<a id="repository-layout"></a>
## 📁 仓库结构

```text
autoresearch-arena/
├── adapters/        # 七个框架适配器：Dockerfile、adapter.json、launch.py
├── configs/         # 模型服务配置示例
├── contracts/       # 冻结的任务契约：数据边界、指标、预算
├── docs/            # 快速开始、规则、指标体系、FAQ、验证语义
├── judge/           # 六维轨迹与报告评审器
├── results/         # 复核后的榜单、CSV、证据数据
├── schemas/         # 适配器、任务和运行的 JSON Schema
├── scoring/         # 任务评分器和官方指标适配
├── scripts/         # arena.py 运行器与数据集准备脚本
├── splits/          # 规范化的评测切分
├── templates/       # 示例适配器和提交模板
├── tests/           # 单元与端到端测试
└── website/         # 中英双语历史榜单网站（GitHub Pages）
```

<a id="contributing"></a>
## 🤝 参与贡献

适配器、任务、评分器和文档都欢迎提交。

- 复现遇到问题时，开 Issue 并附上命令、批次 summary 和日志。
- 想接入新框架，可以从[示例适配器](templates/example-adapter/)开始，然后提交 PR。
- 有新结果时，请附上运行配置、模型配置和评分证据，便于他人复核。

请阅读[贡献指南](CONTRIBUTING.md)和[结果说明](results/README.md)。安全问题请按[安全策略](SECURITY.md)报告。

<a id="citation"></a>
## 📚 引用

如果 AutoResearch Arena 对你的研究有帮助，请引用论文。

```bibtex
@article{he2026autoresearcharena,
  title   = {AutoResearch Arena: An Evidence-Linked Benchmark for Auto-research Agents},
  author  = {He, Jianbiao and Wang, Dawei and Yang, Ruofeng and Hu, Haoyuan and Wang, Mengru and Bai, Haifeng and Yang, Lei and Yang, Linyi},
  journal = {arXiv preprint arXiv:2612.10395},
  year    = {2026},
  url     = {https://arxiv.org/abs/2612.10395}
}
```

引用信息也可以从 [CITATION.cff](CITATION.cff) 获取。

<a id="license"></a>
## 📄 许可

- 代码：[MIT](LICENSE)
- 文档：[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)
- 第三方组件：[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)
