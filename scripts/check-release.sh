#!/usr/bin/env bash
# ============================================================================
# check-release.sh — release safety gate for autoresearch-arena
#
# Two engines:
#   1. allowlist: every git-tracked file must appear in scripts/allowlist.txt
#      and vice versa (bi-directional diff is empty).
#   2. pattern scan: forbidden strings, hosts, file names, oversized files,
#      and symlinks across the tree.
#
# Usage:
#   bash scripts/check-release.sh              # full gate (inside a git worktree)
#   bash scripts/check-release.sh --path DIR   # pattern scan only on DIR
#
# Exits non-zero on any finding. The script itself and the shared rule files
# necessarily contain pattern text and are exempted from their own scan.
# ============================================================================
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

MODE="full"
TARGET="$ROOT"
if [[ "${1:-}" == "--path" ]]; then
  MODE="path"
  TARGET="$(cd "${2:?--path requires a directory}" && pwd)"
fi

failed=0

# Files that carry pattern text by construction:
EXEMPT=(
  "scripts/check-release.sh"
  "scripts/gitleaks.toml"
  "scripts/forbidden-hosts.txt"
  "scripts/allowlist.txt"
  "tests/test_release_safety.py"
)

list_files() {
  if [[ "$MODE" == "full" ]]; then
    git ls-files
  else
    find "$TARGET" -type f -not -path '*/.git/*'
  fi
}

is_exempt() {
  # Normalize repository-relative paths before matching exemptions.
  local rel="$1"
  rel="${rel#"$TARGET"/}"
  rel="${rel#./}"
  local e
  for e in "${EXEMPT[@]}"; do
    [[ "$rel" == "$e" ]] && return 0
  done
  # split manifest files are protocol DATA — their record counts are ordinary
  # numbers, not internal matrix statistics
  [[ "$rel" == *_split.canonical.json ]] && return 0
  return 1
}

# ---- allowlist engine (full mode only) -------------------------------------
if [[ "$MODE" == "full" ]]; then
  if ! git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    echo "error: full mode requires a git worktree" >&2
    exit 2
  fi
  local_allow="$TARGET/scripts/allowlist.txt"   # unused: allowlist is repo-relative
  git ls-files | sort > /tmp/rce-tracked.txt
  sort "$TARGET/scripts/allowlist.txt" > /tmp/rce-allow.txt
  if ! comm -23 /tmp/rce-tracked.txt /tmp/rce-allow.txt > /tmp/rce-t-not-a.txt; then :; fi
  if [[ -s /tmp/rce-t-not-a.txt ]]; then
    echo "FINDING: tracked but NOT in allowlist:" >&2
    cat /tmp/rce-t-not-a.txt >&2
    failed=1
  fi
  if ! comm -13 /tmp/rce-tracked.txt /tmp/rce-allow.txt > /tmp/rce-a-not-t.txt; then :; fi
  if [[ -s /tmp/rce-a-not-t.txt ]]; then
    echo "FINDING: in allowlist but NOT tracked (stale entry):" >&2
    cat /tmp/rce-a-not-t.txt >&2
    failed=1
  fi
fi

# ---- pattern scan engine ----------------------------------------------------
declare -a P
P=(
  # G1 — token shapes
  'sk-[A-Za-z0-9_-]{20,}'
  'gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{30,}'
  'AIza[0-9A-Za-z_-]{20,}|AKIA[0-9A-Z]{16}|ASIA[0-9A-Z]{16}'
  'xox[baprs]-[A-Za-z0-9-]{10,}'
  'glpat-[A-Za-z0-9_-]{20,}'
  '-----BEGIN (RSA |OPENSSH |EC |DSA |ENCRYPTED )?PRIVATE KEY-----'
  'eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}'
  "(api[_-]?key|token|secret|password|bearer)[[:space:]]*[:=][[:space:]]*[\"'][^\"']{12,}[\"']"
  # G4 — absolute machine paths and identities. Standard image paths under
  # /opt/framework and /opt/venv are legal container paths.
  '(^|[[:space:]"])/((home|Users|root|mnt|data)/[A-Za-z0-9_./-]+|opt/(?!framework(?:/|[^A-Za-z0-9_-]|$)|venv(?:/|[^A-Za-z0-9_-]|$))[A-Za-z0-9_./-]+)'
  'jianbiao|guanghao|betterrrrr'
  # G5 — names (word-bounded)
  '\b(babylm|BabyLM|mountaincar|MountainCar|topic2|Topic2|gave2|GAVE2|Task2)\b'
  '\b(AI-?Researcher|AI-?Scientist|AutoResearchClaw|DeepScientist|dr-?claw|EvoScientist)\b'
  '(^|[^A-Za-z0-9])aris($|[^A-Za-z0-9])'
  '\b(HKUDS|SakanaAI|aiming-lab|wanshuiyin)\b'
  # G5 — organizer-internal model lineage (gpt-5/6 · deepseek · kimi · luna);
  # generic public product names (claude, codex, llama, qwen, ...) are NOT
  # banned — they legitimately appear in tool dirs and participant docs.
  '\b(gpt-?5|gpt-?6|kimi|luna)\b'
  '\b(fullpipe|intake_0102|judge_0102|admission_probe|candidate-run)\b'
  # semantic leakage patterns surfaced by the independent review
  '\bFramework 0[0-9]\b'
  '/tmp/whest'
  'framework[[:space:]]*=[[:space:]]*"[0-9]{2}"'
  # domains / endpoints
  '\bparatera\b|\bmoonshot\b|\bhost\.docker\.internal\b|\bresearchclaweval\.dev\b'
  # internal result/run vocabulary
  '\b(140 ?格|140 ?cell|1574|1680|1542)\b'
)
# Patterns that legitimately appear only in the docs they describe:
declare -a P_DOC_EXEMPT
P_DOC_EXEMPT=()
# 'codex' appears only inside docs/rules.md §8 (the forbidden-entrypoint token
# rule text). Scan for it everywhere else.
COOEX_TARGET=docs/rules.md
CODEX_EXEMPT=("docs/rules.md")

is_public_catalog_file() {
  case "$1" in
    README.md|README.zh-CN.md|.env.example|THIRD_PARTY_NOTICES.md|CONTRIBUTING.md|adapters/README.md|.github/ISSUE_TEMPLATE/*.yml|docs/*.md|contracts/*|adapters/*/*|\
    scripts/arena.py|scripts/preflight.py|scripts/run_matrix.py|scripts/setup_datasets.sh|scripts/render_leaderboard.py|\
    scoring/*|tests/*.py|judge/*.py|templates/example-adapter/*|\
    results/*|assets/leaderboard-snapshot.svg|assets/process-profiles.svg|website/*) return 0 ;;
  esac
  return 1
}

is_historical_model_file() {
  case "$1" in
    results/historical-evidence.json|results/leaderboard.csv|results/leaderboard.md|results/leaderboard.zh-CN.md|assets/leaderboard-snapshot.svg|assets/process-profiles.svg|\
    website/data/*.json|website/components/leaderboard*.tsx|website/lib/data.ts|\
    website/scripts/*.mjs|scripts/render_leaderboard.py) return 0 ;;
  esac
  return 1
}

scan_text() {
  local pattern="$1"; shift
  local found=0
  local f rel
  while IFS= read -r f; do
    [[ -n "$f" ]] || continue
    rel="${f#"$ROOT"/}"
    rel="${rel#./}"
    if is_exempt "$rel"; then continue; fi
    case "$pattern" in
      'jianbiao|guanghao|betterrrrr')
        case "$rel" in README.md|README.zh-CN.md|website/README.md|website/lib/participation.ts) continue ;; esac
        ;;
      '\b(babylm|BabyLM|mountaincar|MountainCar|topic2|Topic2|gave2|GAVE2|Task2)\b'|\
      '\b(AI-?Researcher|AI-?Scientist|AutoResearchClaw|DeepScientist|dr-?claw|EvoScientist)\b'|\
      '(^|[^A-Za-z0-9])aris($|[^A-Za-z0-9])'|\
      '\b(HKUDS|SakanaAI|aiming-lab|wanshuiyin)\b')
        is_public_catalog_file "$rel" && continue
        ;;
      '\b(gpt-?5|gpt-?6|kimi|luna)\b')
        is_historical_model_file "$rel" && continue
        ;;
    esac
    if grep -qP "$pattern" "$f" 2>/dev/null; then
      echo "  ${rel#./}" >&2
      found=1
    fi
  done
  if [[ "$found" == "1" ]]; then
    echo "FINDING: pattern /$pattern/" >&2
    failed=1
  fi
}

pipeline_files() { list_files; }

for p in "${P[@]}"; do
  scan_text "$p" < <(pipeline_files)
done

# codex — everywhere except the rules document that must quote it, and
# .gitignore where '.codex/' is a legitimate local-tool dir rule
for f in $(list_files); do
  [[ -n "$f" ]] || continue
  rel="${f#"$ROOT"/}"; rel="${rel#./}"
  if is_exempt "$rel"; then continue; fi
  case "$rel" in docs/rules.md|.gitignore) continue ;; esac
  if grep -q 'codex' "$f" 2>/dev/null; then echo "  $rel"; fi
done | tee /tmp/rce-codex-hits.txt
if [[ -s /tmp/rce-codex-hits.txt ]]; then
  echo "FINDING: 'codex' outside docs/rules.md and .gitignore:" >&2
  cat /tmp/rce-codex-hits.txt >&2
  failed=1
fi

# Reviewed historical exports can contain historical model labels. Participant
# docs may also mention the exact model recommended for optional self-testing.
found_ds=$(list_files | while IFS= read -r f; do
  [[ -n "$f" ]] || continue
  rel="${f#"$ROOT"/}"; rel="${rel#./}"
  if is_exempt "$rel"; then continue; fi
  is_historical_model_file "$rel" && continue
  case "$rel" in
    README.md|README.zh-CN.md|docs/FAQ.md|docs/FAQ.zh-CN.md|docs/announcement.md|\
    docs/participant_quickstart.md|docs/participant_quickstart.zh-CN.md|docs/rules.md)
      # Accept the exact inline identifier in a single paragraph of prose.
      # A shorter fence inside a longer code block does not close it.
      source_file="$f"
      if [[ "$rel" == "README.md" || "$rel" == "README.zh-CN.md" ]]; then
        # These public summaries may carry the reviewed historical label.
        # Strip that exact token before applying the self-test rule.
        source_file=$(mktemp)
        sed 's/DeepSeek-V4//g' "$f" > "$source_file"
      fi
      if awk '
        function standalone_recommendation(line, parts) {
          return line ~ /^[^[:blank:]`>]/ && split(line, parts, "`") == 3 &&
            parts[1] ~ /[[:blank:]]$/ && parts[2] == "deepseek-v4.1-flash" &&
            parts[3] ~ /^($|[[:blank:]，。]|[,.]([[:blank:]]|$))/ &&
            tolower(parts[1] parts[3]) !~ /deepseek/
        }
        BEGIN { previous_blank = 1 }
        /^ ? ? ?(```|~~~)/ {
          marker = $0
          sub(/^ */, "", marker)
          match(marker, /^(`+|~+)/)
          marker_width = RLENGTH
          marker_char = substr(marker, 1, 1)
          info = substr(marker, marker_width + 1)
          if (!fence_width && (marker_char == "~" || info !~ /`/)) {
            fence_width = marker_width
            fence_char = marker_char
          } else if (fence_width && marker_char == fence_char &&
                     marker_width >= fence_width && info ~ /^[[:space:]]*$/) {
            fence_width = 0
          }
        }
        {
          blank = ($0 ~ /^[[:space:]]*$/)
          if (pending_recommendation && !blank) found = 1
          pending_recommendation = 0
          if (tolower($0) ~ /deepseek/) {
            if (!fence_width && previous_blank && standalone_recommendation($0)) {
              pending_recommendation = 1
            } else {
              found = 1
            }
          }
          previous_blank = blank
        }
        END { exit !found }
      ' "$source_file"; then
        echo "  $rel"
      fi
      [[ "$source_file" == "$f" ]] || rm -f "$source_file"
      ;;
    *)
      if grep -qiF 'deepseek' "$f" 2>/dev/null; then echo "  $rel"; fi
      ;;
  esac
done)
if [[ -n "$found_ds" ]]; then
  echo "FINDING: unapproved DeepSeek model reference:" >&2
  echo "$found_ds" >&2
  failed=1
fi

# forbidden hosts (case-insensitive substring, from the shared list)
if [[ -f "$TARGET/scripts/forbidden-hosts.txt" ]]; then
  while IFS= read -r host; do
    [[ -n "$host" ]] || continue
    hits=$(list_files | while IFS= read -r f; do
      [[ -n "$f" ]] || continue
      rel="${f#"$ROOT"/}"; rel="${rel#./}"
      if is_exempt "$rel"; then continue; fi
      if grep -qi "$host" "$f" 2>/dev/null; then echo "  $rel"; fi
    done)
    if [[ -n "$hits" ]]; then
      echo "FINDING: forbidden host marker '$host':" >&2
      echo "$hits" >&2
      failed=1
    fi
  done < "$TARGET/scripts/forbidden-hosts.txt"
fi

# judge/ directory — the judge pipeline must not name any provider API var
if [[ -d "$TARGET/judge" ]]; then
  jhits=$(find "$TARGET/judge" -name '*.py' -type f 2>/dev/null | while IFS= read -r f; do
    [[ -n "$f" ]] || continue
    if grep -qE 'OPENAI_API_KEY|OPENAI_MODEL|OPENAI_BASE_URL|ANTHROPIC_API_KEY|ANTHROPIC_MODEL' "$f" 2>/dev/null; then echo "  $f"; fi
  done)
  if [[ -n "$jhits" ]]; then
    echo "FINDING: judge/ must use JUDGE_* env naming only:" >&2
    echo "$jhits" >&2
    failed=1
  fi
fi

# ---- file-name checks (results artifacts must not be tracked) ---------------
name_hits=$(list_files | grep -E '(^|/)(score|results)\.json$|run[-_][0-9]|tracked_run|score_exclusions' || true)
if [[ -n "$name_hits" ]]; then
  echo "FINDING: result/run artifacts tracked in the tree:" >&2
  echo "$name_hits" >&2
  failed=1
fi

# ---- size / symlink checks --------------------------------------------------
big=$(list_files | while IFS= read -r f; do
  [[ -n "$f" ]] || continue
  if [[ -f "$f" ]] && (( $(stat -c%s "$f") > 5242880 )); then echo "  $f"; fi
done)
if [[ -n "$big" ]]; then
  echo "FINDING: tracked file exceeds 5 MiB:" >&2
  echo "$big" >&2
  failed=1
fi

syms=$(list_files | while IFS= read -r f; do
  [[ -n "$f" ]] || continue
  if [[ -L "$f" ]]; then echo "  $f"; fi
done)
if [[ -n "$syms" ]]; then
  echo "FINDING: tracked symlinks must not be published:" >&2
  echo "$syms" >&2
  failed=1
fi

if [[ "$failed" == "0" ]]; then
  echo "check-release.sh: PASS"
  exit 0
fi
echo "check-release.sh: FAIL" >&2
exit 1
