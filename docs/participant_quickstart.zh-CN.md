# 快速开始

> **请使用当前 `main` 检出。** 旧版 `v0.2.3` 发布包早于 `scripts/arena.py` 和 `adapters/`，下列命令无法从该归档运行。

本指南介绍如何使用内置或自定义适配器运行公开任务。任务输入、输出、运行限制和评分方法见 [`contracts/`](../contracts/)；通用要求见[规则](rules.md)。

## 环境要求

- Python 3.10 或更新版本
- 可运行容器的 Docker Engine
- 首次下载所选数据集和框架源码时可访问网络
- 对需要调用模型 API 的框架，准备一个可用的 API 账户
- 预留镜像与数据集磁盘空间：建议至少 100 GB；单个框架镜像可能超过
  10 GB，ARC 数据集约 4 GB
- ARIS 需要 Linux x86_64；适配器标记 `gpu: true` 的路由需要 GPU

适配器提供 Dockerfile 时，运行器会从固定的上游提交构建镜像。数据和源码缓存位于 `data/.arena-cache/`。

## 配置模型 API

将 `.env.example` 复制为 `.env`。选择一个支持框架所需 OpenAI 兼容 API 的服务，并在本机填写服务地址、API Key 和可用模型名：

```dotenv
OPENAI_BASE_URL=https://your-provider.example/v1
OPENAI_API_KEY=
OPENAI_MODEL=
```

`.env` 只保留在本机。不要把密钥写入适配器、命令行参数、报告或提交记录。运行器会遮盖保存日志中的 API Key。部分框架或任务不需要调用模型 API；运行前应查看对应适配器路由和框架要求。

## 运行前预检

先运行预检。它不会调用模型服务，也不会自动构建或拉取镜像：

```bash
python3 scripts/preflight.py \
  --topic psydefdetect --framework autoresearchclaw \
  --env-file .env --data-dir data --check-runtime
```

状态含义：

- `ready` — 没有已知缺失项；
- `needs_verification` — 可以尝试，但还需要真实运行验证镜像构建或产物交接
  （`image_build_required`、`output_subdirectory_risk`）；
- `blocked` — 已知前提缺失（凭据、数据集、GPU，或 AI-Scientist-v2 的原生模型
  白名单），不要在该状态花费 API 费用；
- `unsupported` — 适配器没有声明该路由。

加 `--json` 可得到逐路由的机器可读结果。不加 `--check-runtime` 时不检查
Docker 和本地镜像；此时 Dockerfile 路由通常显示 `image_build_required`。

## 当前验证状态（2026-12-14）

这是一个**实验性**基准。新的 `rceval-arena` 运行器已完整跑通一条路由，但矩阵
尚未验证：

- 之前的 `real_eval` campaign 已有七个框架在 PsyDefDetect 上的完整运行和任务
  分数（见 [`historical-run-index.md`](historical-run-index.md)）；这些是历史
  证据，不是新的 arena 运行；
- **AutoResearchClaw × PsyDefDetect** 已完成全部 23 个阶段，通过移植后的
  handoff 提升根级契约产物，并获得独立主机评分（`rank_eligible: true`）；见
  [`autoresearchclaw-psydefdetect-evidence-20261214.md`](autoresearchclaw-psydefdetect-evidence-20261214.md)。
  该分数是新运行证据，不是论文数值，且未请求 process review；
- AutoResearchClaw × ARC-WBE-2026 到过 Stage 01，随后被有界监控停止；
- MountainCar 被损坏的数据集软链阻塞，TDC 被过期的派生 manifest 阻塞，
  其他框架镜像被包管理网络阻塞。

规划大批量运行前，请先阅读
[`bounded-multi-route-20261214.md`](bounded-multi-route-20261214.md) 和
[`remaining-issues.md`](remaining-issues.md)。

## 已知可启动的单路由命令

先跑一个路由、一个框架，并设置时间上限：

```bash
bash scripts/setup_datasets.sh --dataset psydefdetect --dir data
python3 scripts/arena.py run \
  --topic psydefdetect --framework autoresearchclaw \
  --env-file .env --data-dir data --run-dir runs --timeout 1800
```

首次运行会构建框架镜像。如果构建环境无法访问包镜像源，请使用已构建的
`rceval-arena/<framework>:<signature>` 镜像，或换到可访问固定源码和包的
网络；不要用其他框架镜像替代并声称已验证。

## 查看任务和适配器

```bash
python3 scripts/arena.py list
```

目录会列出五项任务、七个内置适配器及其路由状态。具体模型和平台要求见[适配器说明](../adapters/README.md)。`unsupported` 表示该组合没有启动命令；`experimental` 表示已有启动配置，但尚未完成公开端到端验证。可先用 `--dry-run` 查看组合，无需 Docker、数据或 API 配置：

```bash
python3 scripts/arena.py run --topic psydefdetect --framework all --dry-run
python3 scripts/arena.py run --topic all --framework autoresearchclaw --dry-run
```

## 批量运行

选择一个任务运行所有已声明的内置路由：

```bash
python3 scripts/arena.py run --topic psydefdetect --framework all
```

选择一个框架运行全部任务：

```bash
python3 scripts/arena.py run --topic all --framework autoresearchclaw
```

按顺序运行完整的 35 组组合：

```bash
python3 scripts/arena.py run --topic all --framework all
```

每次尝试都会在运行根目录写入 `run_manifest.json`，记录 attempt id、逻辑条件 id、产物哈希、执行/评分/评审状态和是否具备榜单资格。字段定义见 [`run-record.md`](run-record.md)。旧的 `workspace/`、`logs/e2e.log`、`local_metrics.json` 和批次 `summary.json` 仍可读取。

## 规划 140 个条件

历史设计为 5 个任务 × 7 个框架 × 4 个记录模型标签 = 140 个逻辑条件。以下命令完全离线枚举和预检，不启动 Docker、不下载数据、不调用模型：

```bash
export TMPDIR="$(mktemp -d)"
python3 scripts/run_matrix.py --dry-run --out "$TMPDIR/arena-plan.json"
python3 scripts/run_matrix.py --preflight --out "$TMPDIR/arena-preflight.json"
```

历史标签不是服务模型 ID。请用 `--model-map configs/model-map.example.json` 或 `ARENA_MODEL_ALIASES` 显式映射；未映射的标签会在任何付费调用前保持阻塞。`scripts/run_matrix.py --run` 必须显式启用，默认串行，使用原子状态文件断点续跑，重试会创建新的 attempt 目录。枚举出 140 个条件不等于其中任何一条已经真实运行。

运行器只准备所选任务，并在独立容器中逐项执行。未支持的组合会记入批次摘要；只要有组合不支持、运行失败或评分器报错，命令就会以非零状态退出。已完成的运行及本地指标仍保存在批次目录中。需要重跑单项时，明确选择一个任务和一个框架。

每个批次会在 `runs/` 下创建独立目录。记录命令输出的目录路径，并查看其中的 `summary.json`、`logs/e2e.log` 和框架工作区。失败运行的文件不能作为有效成绩。

## 添加适配器

新建目录并在其中添加 `adapter.json`。可从 [`templates/example-adapter/`](../templates/example-adapter/) 开始。自定义清单须声明适配器 ID、名称、任务路由、已有 Docker 镜像、参数数组形式的启动命令，以及由框架本身输出的原生标记。运行器不为自定义适配器构建 Dockerfile。

路由示例：

```json
{
  "image": "my-framework:latest",
  "command": ["python", "/app/run.py", "--input", "/input/prompt.txt"],
  "native_marker": "Framework run started",
  "status": "experimental"
}
```

容器中的 `/input`、`/dataset`、`/arena-adapter` 和 `/arena-scoring` 为只读挂载；`/workspace` 可写且初始为空。环境变量包括 `WORKSPACE`、`DATASET_ROOT`、`ARENA_PROMPT`、`ARENA_TOPIC`，配置后还会传入模型 API 的三个变量。容器不能读取主机仓库或主机数据路径。

使用以下命令试运行自定义适配器：

```bash
python3 scripts/arena.py run --topic <topic-id> --adapter ./path/to/adapter
```

只添加原生流程确实可以启动、且能满足任务契约输出要求的路由。

## 常见问题

| 现象 | 含义 | 处理 |
|---|---|---|
| `Missing or empty output: goal.md` | 框架返回了空的 topic 内容 | 使用内置 AutoResearchClaw 适配器；它会用更大 token 预算重试，并在仍为空时明确报错，不再写零字节文件 |
| `Permission denied: .../checkpoint.json` | 容器写入了 root 所有、`0600` 的文件 | 使用当前运行器；manifest 会记录 `readable: false` 和空哈希，必需预测/轨迹文件仍会单独校验 |
| `[Errno 17] File exists: .../mountaincar_continuous` | 数据集路径是损坏或已存在的软链 | 将软链指向真实 `topic2` 目录，或在干净的数据目录重新准备 MountainCar |
| `derived dataset has wrong source or split` | TDC 派生 manifest 缺少 provenance 字段 | 用 `admet_group.zip` 重新执行官方准备流程；不要手改 manifest |
| Docker 构建 `DeadlineExceeded` / `deb.debian.org` 超时 | 构建环境无法下载 Dockerfile frontend 或 Debian 包 | 换到可访问网络、使用经过审核的镜像源，或使用已构建的 `rceval-arena/<framework>:<signature>` 镜像 |
| 预检显示 `image_build_required` | 预期镜像标签不在本地 | 用适配器 Dockerfile 构建一次；构建结果会缓存复用 |
| 预检显示 `output_subdirectory_risk` | 原生流程把产物写到工作区子目录 | 确认框架原生 finalizer；不要复制文件到根目录强行通过 |

## 结果说明

运行器先检查框架原生标记和必需文件，再调用评分器。MountainCar 和 ARC-WBE 在无网络隔离容器中评分；ARC 只使用框架可见的验证切分。PsyDefDetect 的标签留在主机侧评分。提供验证集预测文件时，TDC 会计算验证指标。BabyLM 当前读取框架报告的验证困惑度，不会独立重算。

[历史榜单](../results/leaderboard.md)按任务、模型和协议分组，仅展示通过证据核验的名次。本地运行不会自动修改已发布榜单。
