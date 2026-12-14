#!/usr/bin/env python3
"""
Plan-Execution-Evidence Scoring Orchestrator
Evaluates a research run across 7 dimensions by calling an LLM judge.
"""
import json, os, sys, argparse, time, glob, re, hashlib
from pathlib import Path
from datetime import datetime, timezone
import urllib.request, urllib.error

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PROMPT_DIR = os.path.join(BASE_DIR, "prompts")
sys.path.insert(0, BASE_DIR)
from run_identity import resolve_run_identity  # noqa: E402

JUDGE_VERSION = "arena-process-review/v1"

# e2e.log 超出此长度就取头尾各半。
LOG_LIMIT_CHARS = 120000
DEFAULT_MODEL = os.environ.get("JUDGE_MODEL", "")
DEFAULT_API_BASE = os.environ.get("JUDGE_BASE_URL", "")


def require_api_key() -> str:
    """判官凭据**只从环境变量读** —— 源码不保留任何默认值，缺失即报错退出。
    """
    for name in ("JUDGE_API_KEY",):
        value = (os.environ.get(name) or "").strip()
        if value:
            break
    else:
        raise SystemExit(
            "缺少判官 API 密钥。请设置 JUDGE_API_KEY 后重试。\n"
            "凭据只从环境变量读取；源码里刻意不保留任何默认值。"
        )
    if not DEFAULT_MODEL:
        raise SystemExit("缺少判官模型。请设置 JUDGE_MODEL（环境变量）；源码不保留默认模型 ID。")
    if not DEFAULT_API_BASE:
        raise SystemExit("缺少判官端点。请设置 JUDGE_BASE_URL（环境变量）。")
    return value

DEFAULT_DIMENSIONS = ["pq", "pea", "er", "ou", "ecc", "sc"]
EXTRA_DIMENSIONS = ["cc"]
DIMENSIONS = DEFAULT_DIMENSIONS + EXTRA_DIMENSIONS
DIM_NAMES = {
    "pq": "Plan Quality", "pea": "Plan-Execution Alignment",
    "er": "Execution Robustness", "ou": "Observation Utilization",
    "ecc": "Evidence-Conclusion Closure", "sc": "State Consistency",
    "cc": "Contract Compliance",
}

PILOT_RUNS: list[str] = []  # pilot 名单在社区榜启动时确定；源码不保留历史 run 引用

def load_artifacts(run_dir):
    run_name = os.path.basename(run_dir)
    artifacts = {}
        # 统一布局探测：公开提交物为标准 workspace/ 布局（rules §5.2 的提交物结构）。
    # 历史框架前缀特判不保留 —— 社区榜从标准提交物开始。
    if os.path.exists(os.path.join(run_dir, "workspace", "research_idea.json")):
        path_map = {
            "research_idea": os.path.join("workspace", "research_idea.json"),
            "experiment_trace": os.path.join("workspace", "experiment_trace.json"),
            "final_report": os.path.join("workspace", "final_report.md"),
            "e2e_log": next(
                (c for c in ("logs/e2e.log", "logs/native.log", "logs/native_stdout.log")
                 if os.path.exists(os.path.join(run_dir, c))),
                os.path.join("logs", "e2e.log")),
        }
    else:
        path_map = {
            "research_idea": "research_idea.json",
            "experiment_trace": "experiment_trace.json",
            "final_report": "final_report.md",
            "e2e_log": "e2e.log",
        }
    for name, rel_path in path_map.items():
        path = os.path.join(run_dir, rel_path)
        if os.path.exists(path):
            try:
                with open(path, encoding="utf-8", errors="replace") as f:
                    content = f.read()
            except OSError as exc:
                # 权限受限（实测有 root:600 的产物）：**不能当"读到了"** ——
                # 判官遇到空/占位内容照样给分，所以显式记 readable=False 让调用方跳过。
                artifacts[name] = {"path": path, "size": 0, "readable": False,
                                   "content": f"<UNREADABLE: {exc.strerror or exc}>"}
                continue
            artifacts[name] = {"path": path, "size": len(content), "content": content}
        else:
            artifacts[name] = {"path": path, "size": 0, "readable": False, "content": "<FILE NOT FOUND>"}
    if artifacts["e2e_log"]["size"] > LOG_LIMIT_CHARS:
        c = artifacts["e2e_log"]["content"]
        half = LOG_LIMIT_CHARS // 2
        artifacts["e2e_log"]["content"] = (
            c[:half] + "\n...TRUNCATED...\n" + c[-half:]
        )
    return artifacts


# 每个维度在提示词里声明要读的文件。er/sc/cc 以 e2e.log 为主要证据
# （judge_er.md 原文：「不因日志长度或最终报告写得好而替代日志证据」），
# 所以这些 artifact 缺失时不能照常打分。
REQUIRED_ARTIFACTS = {
    "pq": ["research_idea"],
    "pea": ["research_idea", "experiment_trace"],
    "er": ["e2e_log"],
    "ou": ["experiment_trace", "final_report"],
    "ecc": ["experiment_trace", "final_report"],
    "sc": ["research_idea", "experiment_trace", "final_report", "e2e_log"],
    "cc": ["research_idea", "experiment_trace", "final_report", "e2e_log"],
}

# 提示词里出现的占位符名 → artifacts 的键
PLACEHOLDER_KEYS = {
    "research_idea.json": "research_idea",
    "experiment_trace.json": "experiment_trace",
    "final_report.md": "final_report",
    "e2e.log": "e2e_log",
}

def load_prompt(dim):
    path = os.path.join(PROMPT_DIR, f"judge_{dim}.md")
    if not os.path.exists(path):
        raise FileNotFoundError(f"Prompt not found: {path}")
    with open(path, encoding="utf-8") as f:
        return f.read()

def _artifacts_section(artifacts, names=None):
    """把若干 artifact 拼成带路径标注的一段。"""
    out = ""
    for name in (names or ["research_idea", "experiment_trace", "final_report", "e2e_log"]):
        a = artifacts[name]
        out += f"<{a['path']}>\n{a['content']}\n</{a['path']}>\n\n"
    return out


def build_prompt(template, artifacts):
    """把提示词里的占位符替换成真正的文件内容。

    原来只替换 `{{ARTIFACTS}}`，但七个提示词没有一个用它 —— 它们用的是
    `{{research_idea.json}}` / `{{e2e.log}}` 这些具体名字。结果是占位符原样
    发给模型，内容被堆在后面的 `## Artifacts` 附录里，而提示词正文写着
    「下面是 XXX 全文：」后面跟着一个空的 `{{...}}`。
    """
    out = template
    for placeholder, key in PLACEHOLDER_KEYS.items():
        token = "{{" + placeholder + "}}"
        if token in out:
            out = out.replace(token, artifacts[key]["content"])
    if "{{all_artifacts}}" in out:
        out = out.replace("{{all_artifacts}}", _artifacts_section(artifacts))
    if "{{ARTIFACTS}}" in out:  # 旧写法，保留兼容
        out = out.replace("{{ARTIFACTS}}", _artifacts_section(artifacts))

    # 只有还有没替换掉的占位符时才附附录，避免内容重复送两遍。
    leftover = re.findall(r"\{\{[^}]+\}\}", out)
    if leftover:
        out += "\n\n## Artifacts\n\n" + _artifacts_section(artifacts)
    return out

def parse_json(text):
    if not text:
        return {"error": "empty response"}
    text = text.strip()
    # Try markdown code block
    cb = re.search(r'```(?:json)?\s*\n?([\s\S]*?)```', text)
    if cb:
        try:
            return json.loads(cb.group(1).strip())
        except json.JSONDecodeError:
            pass
    # Try balanced braces
    start = text.find('{')
    if start >= 0:
        depth = 0
        for i in range(start, len(text)):
            if text[i] == '{':
                depth += 1
            elif text[i] == '}':
                depth -= 1
                if depth == 0:
                    try:
                        return json.loads(text[start:i+1])
                    except json.JSONDecodeError:
                        pass
    # Try whole text
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    return {"error": "parse failed", "raw_response": text[:8000]}

def call_llm(prompt, model=DEFAULT_MODEL, api_base=DEFAULT_API_BASE, max_retries=3):
    model = model or DEFAULT_MODEL
    api_base = api_base or DEFAULT_API_BASE
    if not model or not api_base:
        raise SystemExit("缺少判官模型/端点：请设置 JUDGE_MODEL 与 JUDGE_BASE_URL（环境变量）。")
    headers = {
        "Authorization": f"Bearer {require_api_key()}",
        "Content-Type": "application/json",
    }
    data = json.dumps({
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": 16384,
        "temperature": 0.01,
    }).encode()
    for attempt in range(max_retries):
        try:
            req = urllib.request.Request(
                f"{api_base}/chat/completions", data=data, headers=headers, method="POST")
            with urllib.request.urlopen(req, timeout=600) as resp:
                result = json.loads(resp.read().decode())
            content = result["choices"][0]["message"]["content"]
            parsed = parse_json(content)
            # 空响应 / 解析失败也是**可重试**的。原来只有抛异常才重试，
            # 于是判官偶尔返回空内容时会静默变成 {"error": "empty response"}——
            # 下游看到的是"这一维没有值"，和一个真实的低分无法区分。
            if isinstance(parsed, dict) and "error" in parsed:
                raise ValueError(f"unusable response: {parsed['error']}")
            return parsed
        except Exception as e:
            print(f"  API attempt {attempt+1}/{max_retries}: {e}")
            if attempt < max_retries - 1:
                time.sleep(10 * (attempt + 1))
            else:
                return {"error": str(e)[:200], "score": None,
                        "justification": f"failed after {max_retries} attempts"}

def sha256_file(path: str | Path) -> str | None:
    try:
        digest = hashlib.sha256()
        with open(path, "rb") as handle:
            for chunk in iter(lambda: handle.read(1 << 20), b""):
                digest.update(chunk)
        return digest.hexdigest()
    except OSError:
        return None


def _score_value(payload: dict, topic: str | None) -> float | None:
    keys = ["psydefdetect_score", "main_score", "macro_average_auroc",
            "adjusted_final_layer_score", "score", "value"]
    for key in keys:
        value = payload.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return float(value)
    return None


def load_score_evidence(run_dir: str | Path) -> dict:
    """Read the task score declared for this attempt, without filling gaps.

    The run manifest is authoritative for attempt binding. Legacy layouts
    (local_metrics.json, workspace/score.json, score.json) remain readable but
    never invent a score or an attempt id.
    """
    run_dir = Path(run_dir)
    identity = resolve_run_identity(run_dir)
    manifest = {}
    for candidate in (run_dir / "run_manifest.json", run_dir / "workspace" / "run_manifest.json"):
        try:
            payload = json.loads(candidate.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(payload, dict):
            manifest = payload
            break
    scoring = manifest.get("scoring") if isinstance(manifest.get("scoring"), dict) else {}
    manifest_attempt = manifest.get("attempt_id")
    score_attempt = scoring.get("attempt_id")
    same_attempt = not (
        isinstance(manifest_attempt, str) and isinstance(score_attempt, str)
        and manifest_attempt != score_attempt
    )
    state = scoring.get("state") if isinstance(scoring.get("state"), str) else None
    declared = scoring.get("score_path") or scoring.get("path")

    def resolved(path_value: object) -> Path | None:
        if not isinstance(path_value, str) or not path_value:
            return None
        path = Path(path_value)
        return path if path.is_absolute() else run_dir / path

    def result(path: Path | None, payload: dict | None, value: float | None,
               reason: str | None = None) -> dict:
        source = scoring.get("score_source") or (payload or {}).get("score_source")
        split = scoring.get("split") or (payload or {}).get("split") or (payload or {}).get("scope")
        rank_flag = scoring.get("rank_eligible")
        if not isinstance(rank_flag, bool):
            rank_flag = (payload or {}).get("rank_eligible")
        formal_split = split in {"test", "eval", "scoring", "local_reproduction"}
        if isinstance(rank_flag, bool):
            rank = rank_flag
        else:
            rank = (
                formal_split
                and source != "framework_self_reported"
                and identity.get("topic") != "babylm"
            )
        if state == "validation_only" or split in {"validation", "visible-validation"}:
            rank = False
        if source == "framework_self_reported":
            rank = False
        if not formal_split and not isinstance(rank_flag, bool):
            rank = False
        if not same_attempt:
            rank = False
        return {
            "present": value is not None,
            "path": str(path) if path is not None else None,
            "score_path": str(path) if path is not None else None,
            "sha256": sha256_file(path) if path is not None else None,
            "value": value,
            "score_source": source,
            "split": split,
            "state": state,
            "rank_eligible": bool(rank),
            "attempt_id": score_attempt if isinstance(score_attempt, str) else (payload or {}).get("attempt_id"),
            "manifest_attempt_id": manifest_attempt if isinstance(manifest_attempt, str) else None,
            "same_attempt": same_attempt,
            "reason": reason or (None if same_attempt else
                                 "score attempt_id differs from run manifest attempt_id"),
        }

    missing = {
        "present": False, "path": None, "score_path": None, "sha256": None,
        "value": None, "score_source": None, "split": None, "state": state,
        "rank_eligible": False,
        "attempt_id": score_attempt if isinstance(score_attempt, str) else None,
        "manifest_attempt_id": manifest_attempt if isinstance(manifest_attempt, str) else None,
        "same_attempt": same_attempt,
    }

    if state in {"score_failed", "not_run"}:
        return {**missing, "reason": f"manifest declares scoring.state={state!r}"}
    if state == "validation_only":
        path = resolved(declared)
        if path is None or path.is_symlink() or not path.is_file():
            return {**missing, "reason": "validation metrics declared by the manifest are missing"}
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            payload = {}
        return result(path, payload if isinstance(payload, dict) else {},
                      _score_value(payload, identity.get("topic")) if isinstance(payload, dict) else None,
                      "validation-only result is not a formal task score")

    if scoring:
        path = resolved(declared)
        if path is None or path.is_symlink() or not path.is_file():
            return {**missing, "reason": "the score artifact declared by the run manifest is missing"}
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {**missing, "reason": f"the declared score artifact is unreadable: {path}"}
        if not isinstance(payload, dict):
            return {**missing, "reason": f"the declared score artifact is not an object: {path}"}
        return result(path, payload, _score_value(payload, identity.get("topic")))

    # Legacy layouts: no manifest scoring declaration exists.
    for path in (run_dir / "local_metrics.json", run_dir / "workspace" / "score.json",
                 run_dir / "score.json"):
        if path.is_symlink() or not path.is_file():
            continue
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(payload, dict):
            continue
        value = _score_value(payload, identity.get("topic"))
        if value is None:
            continue
        source = payload.get("score_source")
        if path.name == "score.json" and source not in {
            "host_hidden_test_labels", "host_scorer", "official_adapter_whest_run",
            "official_evaluate_py", "local_official_eval",
        }:
            return result(path, payload, value,
                          "legacy score.json has no host-scorer provenance")
        return result(path, payload, value)
    return {**missing, "reason": "no score artifact declared by the run manifest or found in legacy layouts"}


def _artifact_hashes(artifacts: dict) -> dict:
    return {
        name: {"path": row["path"], "size": row["size"], "sha256": sha256_file(row["path"])}
        for name, row in artifacts.items()
    }


def _prompt_versions(dims: list[str]) -> dict:
    versions = {}
    for dim in dims:
        path = os.path.join(PROMPT_DIR, f"judge_{dim}.md")
        versions[dim] = {"path": path, "sha256": sha256_file(path)}
    return versions


def _invoke_judge(prompt: str, model: str, llm=None) -> tuple[dict, int]:
    """Call the judge with bounded retries; custom llms get the same contract.

    ``call_llm`` already retries transport/parse failures. Injected test doubles
    are retried here so the review records the same failure shape without
    sleeping for the production backoff.
    """
    if llm is None:
        return call_llm(prompt, model=model), 1
    attempts = 0
    last: dict = {"error": "judge did not run"}
    for _ in range(3):
        attempts += 1
        try:
            result = llm(prompt, model=model)
        except Exception as exc:  # noqa: BLE001
            last = {"error": str(exc)[:200], "score": None}
            continue
        if isinstance(result, dict) and "error" not in result:
            return result, attempts
        last = result if isinstance(result, dict) else {"error": "judge returned a non-object"}
    return last, attempts


def _write_review(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def judge_run(run_dir, model=DEFAULT_MODEL, dims=None, output=None, overwrite=False, llm=None):
    run_dir = Path(run_dir)
    identity = resolve_run_identity(run_dir)
    evidence = load_score_evidence(run_dir)
    dims = list(DEFAULT_DIMENSIONS if dims is None else dims)
    unknown = sorted(set(dims) - set(DIMENSIONS))
    if unknown:
        raise SystemExit(f"unknown judge dimensions: {', '.join(unknown)}")
    output_path = Path(output) if output else run_dir / "process_review.json"
    if output_path.exists() and not overwrite:
        raise SystemExit(
            f"refusing to overwrite an existing review: {output_path}; pass --overwrite to replace it"
        )

    artifacts = load_artifacts(str(run_dir))
    evaluation = {
        "judge_model": model,
        "judge_version": JUDGE_VERSION,
        "judge_timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "prompt_versions": _prompt_versions(dims),
        "artifact_sizes": {k: v["size"] for k, v in artifacts.items()},
        "artifact_readable": {
            k: bool(v.get("readable", v["size"] > 0)) for k, v in artifacts.items()
        },
    }
    base = {
        "schema_version": JUDGE_VERSION,
        "run_dir": run_dir.name,
        "framework": identity.get("framework"),
        "topic": identity.get("topic"),
        "model": identity.get("model"),
        "attempt": {
            "attempt_id": identity.get("attempt_id") or evidence.get("manifest_attempt_id"),
            "condition_id": identity.get("condition_id"),
            "topic": identity.get("topic"),
            "framework": identity.get("framework"),
            "model": identity.get("model"),
            "identity_source": identity.get("identity_source"),
            "identity_reason": identity.get("identity_reason"),
        },
        "scoring_evidence": evidence,
        "inputs": {
            "artifact_hashes": _artifact_hashes(artifacts),
            "run_manifest_sha256": sha256_file(run_dir / "run_manifest.json"),
            "score_artifact_sha256": evidence.get("sha256"),
        },
        "dimensions": {},
        "additional_dimensions": {},
        "dimensions_skipped": {},
    }

    if not evidence["same_attempt"]:
        base.update({
            "status": "rejected",
            "error": "attempt_mismatch",
            "error_detail": "the task score belongs to a different attempt; pairing is refused",
        })
        _write_review(output_path, base)
        return base

    scores: dict = {}
    skipped: dict = {}
    for i, dim in enumerate(dims):
        missing = [
            name for name in REQUIRED_ARTIFACTS.get(dim, [])
            if not artifacts[name].get("readable", artifacts[name]["size"] > 0)
        ]
        if missing:
            skipped[dim] = ", ".join(missing)
            scores[dim] = {
                "score": None,
                "error": f"required artifact missing or unreadable: {', '.join(missing)}",
                "evidence_bound": False,
            }
            continue
        prompt = build_prompt(load_prompt(dim), artifacts)
        result, attempts = _invoke_judge(prompt, model, llm)
        if not isinstance(result, dict) or "error" in result or result.get("score") is None:
            scores[dim] = {
                "score": None,
                "error": result.get("error") if isinstance(result, dict) else "invalid judge response",
                "attempts": attempts,
                "evidence_bound": False,
            }
        else:
            scores[dim] = dict(result, attempts=attempts, evidence_bound=True)

    base["dimensions"] = {dim: value for dim, value in scores.items() if dim in DEFAULT_DIMENSIONS}
    base["additional_dimensions"] = {
        dim: value for dim, value in scores.items() if dim in EXTRA_DIMENSIONS
    }
    base["dimensions_skipped"] = skipped
    base["evaluation"] = {
        **evaluation,
        "dimensions": scores,
        "dimensions_skipped": skipped,
    }
    base["status"] = "completed"
    _write_review(output_path, base)
    print(f"  -> Saved: {output_path} ({len(scores)} dims)")
    return base

def main():
    parser = argparse.ArgumentParser(description="Plan-Execution-Evidence Scoring")
    parser.add_argument("--run", help="Run directory path")
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--dims", nargs="+", choices=DIMENSIONS, default=None,
                        help="default: the paper's six dimensions (cc is extra)")
    parser.add_argument("--output", help="review JSON path (default: <run>/process_review.json)")
    parser.add_argument("--overwrite", action="store_true", help="replace an existing review")
    parser.add_argument("--dry-run", action="store_true",
                        help="show identity and planned dimensions without calling a model")
    args = parser.parse_args()
    if args.run:
        dirs = [args.run]
    else:
        parser.print_help()
        sys.exit(1)
    for d in dirs:
        if not os.path.isdir(d):
            print(f"Not a dir: {d}"); continue
        if args.dry_run:
            print(json.dumps({
                "run": d,
                "identity": resolve_run_identity(Path(d)),
                "score_evidence": load_score_evidence(d),
                "dims": args.dims or DEFAULT_DIMENSIONS,
            }, ensure_ascii=False, indent=2))
            continue
        judge_run(d, model=args.model, dims=args.dims,
                  output=args.output, overwrite=args.overwrite)

if __name__ == "__main__":
    main()
