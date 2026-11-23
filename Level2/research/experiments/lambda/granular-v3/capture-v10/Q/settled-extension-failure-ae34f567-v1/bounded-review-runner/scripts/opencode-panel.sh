#!/bin/bash
# opencode-panel.sh — run N consult models in parallel, then emit a JSON
# summary that Claude can reconcile.
#
# Despite the parent skill name "consult-kiro", this uses OpenCode and, when
# CONSULT_KIRO_USE_CODEX=1, Codex CLI for OpenAI subscription models.
#
# Usage:
#   opencode-panel.sh [options] "<prompt>"
#   opencode-panel.sh [options] --file <path>
#   opencode-panel.sh --models m1,m2,m3 --variant max --timeout 420 "<prompt>"
#
# Defaults: Codex-primary council plus OpenCode/mmx diversity:
#   - codex/gpt-5.6-sol, codex/gpt-5.6-terra, codex/gpt-5.6-luna
#   - mmx/MiniMax-M3
#   - Gemini/Kilo/Cohere/Groq diversity slots
#
# Output: a JSON envelope to stdout:
#   {
#     "models": [..the route-aware panel..],
#     "results": [{"model":.., "answer":.., "key_points":[..], "ok":true,"error":null,"time_s":N,"killed":""},..],
#     "failed": [..model ids that errored..],
#     "meta": {"ok_count": 3, "total": 4, "min_success": 2, "degraded": false}
#   }
# A one-line meta note per model goes to stderr.
#
# Fail-safe behavior:
#   - Each model inherits its wrapper's hard + idle timeout + transient retry.
#   - This script ALWAYS emits the JSON envelope with whatever survived, even
#     if N-1 models failed. Surviving answers are usable; reconcile from them.
#   - `meta.degraded: true` is set when ok_count < min_success (default 2 for
#     panel). Claude should still attempt a partial reconciliation, but flag
#     the degraded coverage in the synthesis.
#
# Reconciliation (consensus / disagreements / recommendation) is Claude's job.
# Pass the JSON envelope to Claude and ask for the merged synthesis.
set -uo pipefail

SK_DIR="${CONSULT_KIRO_DIR:-$HOME/.claude/skills/consult-kiro}"
WRAPPER="$SK_DIR/scripts/consult-kiro.sh"
CODEX_WRAPPER="$SK_DIR/scripts/consult-codex.sh"
[ -x "$WRAPPER" ] || { echo "opencode-panel: wrapper not found at $WRAPPER" >&2; exit 127; }

# ─── Current default council (Codex primary + OpenCode diversity) ─────
# Default after the ChatGPT/Codex subscription landed:
#   - Codex: gpt-5.6-sol   (primary top-tier OpenAI route)
#   - Codex: gpt-5.6-terra (strong second OpenAI route)
#   - Codex: gpt-5.6-luna  (fast/cheaper GPT-5.6 route)
#   - OpenCode/mmx/kilo/gemini/cohere/groq for non-OpenAI diversity
#
# Local smoke tests on Codex CLI 0.153.0:
#   - gpt-5.6-sol, gpt-5.6-terra, gpt-5.6-luna: accepted with ChatGPT account.
#   - gpt-5.6 alias and gpt-5.3-codex: rejected with ChatGPT account.
CODEX_ENABLED_DEFAULT="${CONSULT_KIRO_USE_CODEX:-1}"
CODEX_TIER_DEFAULT="codex/gpt-5.6-sol,codex/gpt-5.6-terra,codex/gpt-5.6-luna"
TIER_A_DEFAULT="${CODEX_TIER_DEFAULT},mmx/MiniMax-M3,google/gemini-3.5-flash-lite,kilo/minimax/minimax-m3:free,kilo/cohere/north-mini-code:free,kilo/kilo-auto/free,groq/openai/gpt-oss-20b,groq/qwen/qwen3.6-27b"

# Parked pre-subscription OpenCode-only Tier A.
#
# Keep this block here rather than deleting it. While CONSULT_KIRO_USE_CODEX=1,
# the active defaults above use Codex CLI for OpenAI subscription models. If the
# Codex subscription/account route becomes unavailable, this is the original
# OpenCode-first council to restore via --opencode-primary or
# CONSULT_KIRO_USE_CODEX=0.
#
# Original OpenCode-first default before Codex subscription:
# TIER_A_DEFAULT="google/gemini-3.5-flash-lite,kilo/minimax/minimax-m3:free,kilo/cohere/north-mini-code:free,kilo/kilo-auto/free,google/gemini-3.5-flash,kilo/inclusionai/ling-3.0-flash-fin:free,kilo/dots-studio/dots-3-note-preview:free,kilo/liquid/lfm-2.5-2.6b:free,groq/openai/gpt-oss-20b,groq/qwen/qwen3.6-27b"
OPENCODE_TIER_A_DEFAULT="google/gemini-3.5-flash-lite,kilo/minimax/minimax-m3:free,kilo/cohere/north-mini-code:free,kilo/kilo-auto/free,google/gemini-3.5-flash,kilo/inclusionai/ling-3.0-flash-fin:free,kilo/dots-studio/dots-3-note-preview:free,kilo/liquid/lfm-2.5-2.6b:free,groq/openai/gpt-oss-20b,groq/qwen/qwen3.6-27b"
if [ "$CODEX_ENABLED_DEFAULT" != "1" ]; then
  TIER_A_DEFAULT="$OPENCODE_TIER_A_DEFAULT"
fi

# ─── Spare pool (auto-fallback when a Tier A model fails) ─────────────
# When a Tier A model returns an empty answer, times out, or errors out, the
# panel automatically fires a spare from this pool to maintain coverage. The
# default behavior is "at least 10 working answers" — if a model fails, a
# spare replaces it in the final envelope.
# Order matters: spares are consumed in listed order.
SPARE_POOL_DEFAULT="codex/gpt-5.6-sol,codex/gpt-5.6-terra,mmx/MiniMax-M3,google/gemini-3.5-flash-lite,kilo/minimax/minimax-m2.7:free,kilo/cohere/north-mini-code:free,kilo/kilo-auto/free,google/gemini-3.5-flash,groq/openai/gpt-oss-20b"
if [ "$CODEX_ENABLED_DEFAULT" != "1" ]; then
  SPARE_POOL_DEFAULT="google/gemini-3.5-flash-lite,kilo/minimax/minimax-m2.7:free,kilo/cohere/north-mini-code:free,kilo/kilo-auto/free,google/gemini-3.5-flash,kilo/inclusionai/ling-3.0-flash-fin:free,kilo/dots-studio/dots-3-note-preview:free,kilo/liquid/lfm-2.5-2.6b:free,groq/openai/gpt-oss-20b"
fi

# ─── Core council (5 always-working models, --core) ──────────────────
# When the 10-model Tier A council is too heavy (timeout on long-running
# reviews, or too many models are flaky), the user can invoke --core for a
# fast 5-model council of always-working models. These are the bedrock —
# keep OpenAI/Codex, MiniMax, Gemini, and a code-specialist slot as the spine.
#
# Use --core when:
# - The full panel is too slow
# - You want guaranteed coverage (these 5 are battle-tested)
# - Cost matters (smaller council = less credit use on paid models)
#
# Do NOT use --core when:
# - You genuinely want 10 different perspectives
# - The artifact is high-stakes and worth the wait
CORE_DEFAULT="codex/gpt-5.6-sol,codex/gpt-5.6-terra,mmx/MiniMax-M3,google/gemini-3.5-flash-lite,kilo/cohere/north-mini-code:free"
if [ "$CODEX_ENABLED_DEFAULT" != "1" ]; then
  CORE_DEFAULT="google/gemini-3.5-flash-lite,kilo/minimax/minimax-m3:free,kilo/cohere/north-mini-code:free,kilo/kilo-auto/free,google/gemini-3.5-flash"
fi

# ─── Legacy 4-model default (--legacy for back-compat) ─────────────────
# The original 4 free OpenCode Zen models. Smaller council, faster, no
# third-party gateways required. Use --legacy to invoke.
LEGACY_DEFAULT="google/gemini-3.5-flash-lite,kilo/minimax/minimax-m3:free,kilo/cohere/north-mini-code:free,kilo/kilo-auto/free"

# Default = Tier A. Override with --legacy or --models.
MODELS="$TIER_A_DEFAULT"
SPARE_POOL="$SPARE_POOL_DEFAULT"
SPARE_ENABLED=1
VARIANT="max"; TIMEOUT=420; IDLE_TIMEOUT=90; MIN_SUCCESS=2; PURE=1; RETRY=1; FROM_FILE=""; WORKDIR=""

# Friendly model aliases (mirror consult-kiro.sh).
resolve_model() {
  case "$1" in
    pickle|big-pickle) echo "google/gemini-3.5-flash-lite";;
    ds|deepseek|deepseek-free) echo "groq/openai/gpt-oss-20b";;
    hy3) echo "kilo/kilo-auto/free";;
    laguna) echo "kilo/liquid/lfm-2.5-2.6b:free";;
    mimo) echo "kilo/minimax/minimax-m3:free";;
    nemotron|ultra) echo "kilo/cohere/north-mini-code:free";;
    lightning) echo "kilo/inclusionai/ling-3.0-flash-fin:free";;
    m2|m2.1|m2.5) echo "kilo/minimax/minimax-m2.7:free";;
    m2.7|m2.7-highspeed) echo "kilo/minimax/minimax-m2.7:free";;
    m3) echo "kilo/minimax/minimax-m3:free";;
    mmx|mmx-m3|minimax-cli) echo "mmx/MiniMax-M3";;
    sol|gpt56-sol|gpt-5.6-sol) echo "codex/gpt-5.6-sol";;
    terra|gpt56-terra|gpt-5.6-terra) echo "codex/gpt-5.6-terra";;
    luna|gpt56-luna|gpt-5.6-luna) echo "codex/gpt-5.6-luna";;
    gpt56|gpt-5.6) echo "codex/gpt-5.6-sol";;
    codex-sol) echo "codex/gpt-5.6-sol";;
    codex-terra) echo "codex/gpt-5.6-terra";;
    codex-luna) echo "codex/gpt-5.6-luna";;
    gpt4|gpt-4|gpt4o|gpt-4o) echo "opencode/gpt-5.4-mini";;
    gpt5|gpt-5) echo "opencode/gpt-5";;
    gpt5.1|gpt-5.1) echo "opencode/gpt-5.1";;
    gpt5.2|gpt-5.2) echo "opencode/gpt-5.2";;
    qwen|qwen-coder) echo "ollama/qwen2.5-coder:14b-instruct";;
    auto) echo "auto";;
    *) echo "$1";;
  esac
}

resolve_csv() {
  # Split on commas; trim whitespace; resolve each through resolve_model.
  # The ${arr[@]+"${arr[@]}"} pattern dodges bash 3.2 `set -u` errors on empty arrays.
  local input="$1"
  local IFS=',' parts
  parts=()
  # Use here-string with `read -ra` for canonical CSV splitting.
  local line
  for line in $input; do
    IFS=',' read -r -a line_parts <<< "$line"
    local lp
    for lp in "${line_parts[@]+"${line_parts[@]}"}"; do
      lp="$(echo "$lp" | tr -d ' ')"
      [ -z "$lp" ] && continue
      parts+=("$lp")
    done
  done
  local out=()
  local m_trim
  for m_trim in ${parts[@]+"${parts[@]}"}; do
    out+=("$(resolve_model "$m_trim")")
  done
  local IFS=','
  if [ ${#out[@]} -gt 0 ]; then
    echo "${out[*]}"
  else
    echo ""
  fi
}

while [ $# -gt 0 ]; do
  case "$1" in
    --models)        MODELS="$(resolve_csv "$2")"; shift 2;;
    --variant)       VARIANT="$2"; shift 2;;
    --timeout)       TIMEOUT="$2"; shift 2;;
    --idle-timeout)  IDLE_TIMEOUT="$2"; shift 2;;
    --min-success)   MIN_SUCCESS="$2"; shift 2;;
    --dir|--cd|-C)   WORKDIR="$2"; shift 2;;
    --pure)          PURE=1; shift;;
    --no-pure)       PURE=0; shift;;
    --no-retry)      RETRY=0; shift;;
    --file)          FROM_FILE="$2"; shift 2;;
    --spare-pool)     SPARE_POOL="$(resolve_csv "$2")"; shift 2;;
    --strict-no-spare) SPARE_ENABLED=0; shift;;
    --legacy)        MODELS="$LEGACY_DEFAULT"; shift;;
    --core)          MODELS="$CORE_DEFAULT"; shift;;
    --codex-primary) MODELS="${CODEX_TIER_DEFAULT},mmx/MiniMax-M3,google/gemini-3.5-flash-lite,kilo/cohere/north-mini-code:free"; shift;;
    --opencode-primary) MODELS="$OPENCODE_TIER_A_DEFAULT"; shift;;
    --solo)          MODELS="codex/gpt-5.6-terra"; MIN_SUCCESS=1; SPARE_ENABLED=0; shift;;
    --quick)         MODELS="codex/gpt-5.6-luna"; VARIANT="low"; MIN_SUCCESS=1; SPARE_ENABLED=0; shift;;
    -h|--help)       sed -n '2,32p' "$0" | sed 's/^# \{0,1\}//'; exit 0;;
    *)               PROMPT="$1"; shift;;
  esac
done
[ -n "$FROM_FILE" ] && PROMPT="$(cat "$FROM_FILE")"
if [ -z "$(printf '%s' "$PROMPT" | tr -d '[:space:]')" ]; then
  echo "opencode-panel: no prompt given" >&2; exit 2
fi

# Validate variant AFTER arg parsing (OpenCode silently accepts invalid values).
# Same logic as consult-kiro.sh — warn on non-standard values, --strict-variant
# to error. Use tr for lowercasing (portable across bash 3.2 on macOS).
VARIANT_LC="$(printf '%s' "$VARIANT" | tr '[:upper:]' '[:lower:]')"
case "$VARIANT_LC" in
  minimal|low|medium|high|max) : ;;  # standard
  *)
    if [ "${STRICT_VARIANT:-0}" = "1" ]; then
      echo "opencode-panel: invalid --variant '$VARIANT' (allowed: minimal|low|medium|high|max)" >&2
      exit 2
    else
      echo "[opencode-panel] note: non-standard --variant '$VARIANT' (typical: minimal|low|medium|high|max); passing through to opencode" >&2
    fi
    ;;
esac

PURE_FLAG=""; [ "$PURE" -eq 1 ] && PURE_FLAG="--pure"
RETRY_FLAG=""; [ "$RETRY" -eq 1 ] || RETRY_FLAG="--no-retry"

# Check MODELS is non-empty BEFORE the IFS read to avoid the unbound-variable
# noise from `parts[@]` under `set -u`.
if [ -z "${MODELS//[[:space:],]/}" ]; then
  echo "opencode-panel: no models specified (--models was empty or only whitespace)" >&2
  exit 2
fi
IFS=',' read -r -a MODEL_ARR <<< "$MODELS"
NMODELS=${#MODEL_ARR[@]}
if [ "$NMODELS" -eq 0 ]; then
  echo "opencode-panel: no models specified (--models was empty or only whitespace)" >&2
  exit 2
fi
echo "opencode-panel: launching $NMODELS models in parallel · codex=${CODEX_ENABLED_DEFAULT} · variant=$VARIANT · timeout=${TIMEOUT}s · idle=${IDLE_TIMEOUT}s · min_success=$MIN_SUCCESS" >&2
if [ "$SPARE_ENABLED" -eq 1 ] && [ -n "$SPARE_POOL" ]; then
  IFS=',' read -r -a SPARE_ARR <<< "$SPARE_POOL"
  echo "opencode-panel: spare pool enabled (${#SPARE_ARR[@]} backups available for auto-fallback)" >&2
else
  SPARE_ARR=()
fi

# Per-model temp dir for parallel output.
WORK="$(mktemp -d -t ocpanel.XXXXXX)"
trap 'rm -rf "$WORK"' EXIT

# launch_one runs a single model via the wrapper. Slot naming:
#   primary:  p${i}.{out,err,time,killed}
#   spare:    s${j}.{out,err,time,killed}  (j = index in failed list, NOT spare pool index)
launch_one() {
  local phase=$1 slot=$2 model=$3
  local out_file="$WORK/${phase}${slot}.out" err_file="$WORK/${phase}${slot}.err" time_file="$WORK/${phase}${slot}.time" killed_file="$WORK/${phase}${slot}.killed"
  local start end rc
  start=$(date +%s 2>/dev/null || echo 0)
  set +e
  case "$model" in
    codex/*)
      if [ ! -x "$CODEX_WRAPPER" ]; then
        echo "opencode-panel: Codex wrapper not found at $CODEX_WRAPPER" >"$err_file"
        rc=127
      else
        if [ -n "$WORKDIR" ]; then
          bash "$CODEX_WRAPPER" --model "${model#codex/}" --timeout "$TIMEOUT" \
            --idle-timeout "$IDLE_TIMEOUT" --cd "$WORKDIR" $RETRY_FLAG \
            "$PROMPT" >"$out_file" 2>"$err_file"
        else
          bash "$CODEX_WRAPPER" --model "${model#codex/}" --timeout "$TIMEOUT" \
            --idle-timeout "$IDLE_TIMEOUT" $RETRY_FLAG \
            "$PROMPT" >"$out_file" 2>"$err_file"
        fi
        rc=$?
      fi
      ;;
    mmx/*)
      bash "$SK_DIR/scripts/consult-mmx.sh" --model "${model#mmx/}" --timeout "$TIMEOUT" \
        --idle-timeout "$IDLE_TIMEOUT" $RETRY_FLAG \
        "$PROMPT" >"$out_file" 2>"$err_file"
      rc=$?
      ;;
    *)
      if [ -n "$WORKDIR" ]; then
        bash "$WRAPPER" --model "$model" --variant "$VARIANT" --timeout "$TIMEOUT" \
          --idle-timeout "$IDLE_TIMEOUT" --dir "$WORKDIR" $RETRY_FLAG $PURE_FLAG \
          "$PROMPT" >"$out_file" 2>"$err_file"
      else
        bash "$WRAPPER" --model "$model" --variant "$VARIANT" --timeout "$TIMEOUT" \
          --idle-timeout "$IDLE_TIMEOUT" $RETRY_FLAG $PURE_FLAG \
          "$PROMPT" >"$out_file" 2>"$err_file"
      fi
      rc=$?
      ;;
  esac
  set -e
  end=$(date +%s 2>/dev/null || echo 0)
  echo $(( end - start )) > "$time_file"
  # Extract killed= field from stderr meta line if present.
  if [ -f "$err_file" ]; then
    killed="$(grep -oE 'KILLED=(hard|idle)' "$err_file" | tail -1 | cut -d= -f2 || true)"
    echo "${killed:-}" > "$killed_file"
  fi
  return $rc
}

# Phase 1: primary council. Spawn all in parallel.
for i in "${!MODEL_ARR[@]}"; do
  launch_one "p" "$i" "${MODEL_ARR[$i]}" &
done
wait

# Identify failed primary slots (empty answer, non-zero rc, or killed).
# A slot is "ok" if the output file has non-empty content AND no killed marker.
failed_primary_slots=()
primary_ok_count=0
for i in "${!MODEL_ARR[@]}"; do
  out_file="$WORK/p${i}.out"
  err_file="$WORK/p${i}.err"
  answer="$(cat "$out_file" 2>/dev/null || true)"
  if [ -n "$(printf '%s' "$answer" | tr -d '[:space:]')" ]; then
    primary_ok_count=$((primary_ok_count + 1))
  else
    failed_primary_slots+=("$i")
  fi
done

# Phase 2: auto-fallback. For each failed primary slot, fire a spare in
# parallel. Cap at the number of spares available.
spare_used=0
spare_ok_count=0
spare_assigned_to=()  # parallel to failed_primary_slots, holds spare model used
if [ "$SPARE_ENABLED" -eq 1 ] && [ ${#failed_primary_slots[@]} -gt 0 ] && [ ${#SPARE_ARR[@]} -gt 0 ]; then
  n_fail=${#failed_primary_slots[@]}
  n_spare=${#SPARE_ARR[@]}
  n_fire=$n_fail
  [ $n_fire -gt $n_spare ] && n_fire=$n_spare
  echo "opencode-panel: $n_fail primary failed, firing $n_fire spare(s) in parallel" >&2
  for j in $(seq 0 $((n_fire - 1))); do
    launch_one "s" "$j" "${SPARE_ARR[$j]}" &
    spare_assigned_to+=("${SPARE_ARR[$j]}")
  done
  wait
  # Count successful spares.
  for j in $(seq 0 $((n_fire - 1))); do
    out_file="$WORK/s${j}.out"
    answer="$(cat "$out_file" 2>/dev/null || true)"
    if [ -n "$(printf '%s' "$answer" | tr -d '[:space:]')" ]; then
      spare_ok_count=$((spare_ok_count + 1))
    fi
  done
  spare_used=$n_fire
fi

# Phase 3: build JSON envelope. For each primary slot, the result is the
# primary's output, OR the corresponding spare's output if the primary failed.
echo "{"
echo '  "models": ['
first=1
for m in "${MODEL_ARR[@]}"; do
  if [ $first -eq 1 ]; then first=0; else echo ","; fi
  printf '    %s' "$(printf '%s' "$m" | python3 -c 'import json,sys; print(json.dumps(sys.stdin.read()))')"
done
echo ""
echo "  ],"
echo '  "results": ['

first=1
failed_models=()
ok_count=0
spare_idx=0
for i in "${!MODEL_ARR[@]}"; do
  model="${MODEL_ARR[$i]}"
  # Decide which phase/slot to read for this primary slot.
  primary_out="$WORK/p${i}.out"
  primary_err="$WORK/p${i}.err"
  primary_time="$WORK/p${i}.time"
  primary_killed="$WORK/p${i}.killed"
  if [ -s "$primary_out" ] && [ -n "$(cat "$primary_out" | tr -d '[:space:]')" ]; then
    phase="p"; slot="$i"; used_model="$model"
  else
    # This primary failed; if we have a spare for it, use the spare.
    if [ "$spare_idx" -lt "$spare_used" ]; then
      phase="s"; slot="$spare_idx"; used_model="${spare_assigned_to[$spare_idx]}"
      spare_idx=$((spare_idx + 1))
    else
      # No spare (spare pool exhausted or disabled); keep the empty primary.
      phase="p"; slot="$i"; used_model="$model"
    fi
  fi
  out_file="$WORK/${phase}${slot}.out"
  err_file="$WORK/${phase}${slot}.err"
  time_file="$WORK/${phase}${slot}.time"
  killed_file="$WORK/${phase}${slot}.killed"
  answer="$(cat "$out_file" 2>/dev/null || true)"
  err="$(cat "$err_file" 2>/dev/null || true)"
  time_s="$(cat "$time_file" 2>/dev/null || echo 0)"
  killed="$(cat "$killed_file" 2>/dev/null || true)"
  # ok = non-empty trimmed answer
  if [ -n "$(printf '%s' "$answer" | tr -d '[:space:]')" ]; then ok=1; else ok=0; fi
  # Track the actual model that supplied this slot when it failed.
  if [ "$ok" -eq 0 ]; then
    failed_models+=("$used_model")
  fi
  if [ "$ok" -eq 1 ]; then ok_count=$((ok_count + 1)); fi
  # Build key_points: first 5 non-trivial lines (>= 12 chars), strip leading whitespace.
  if [ "$first" -eq 1 ]; then first=0; else echo ","; fi
  echo "    {"
  printf '      "model": %s,\n' "$(printf '%s' "$used_model" | python3 -c 'import json,sys; print(json.dumps(sys.stdin.read()))')"
  printf '      "answer": %s,\n' "$(printf '%s' "$answer" | python3 -c 'import json,sys; print(json.dumps(sys.stdin.read()))')"
  # Drop the trailing truncation marker from key_points (it's noise for a summary).
  answer_for_kp="$(printf '%s' "$answer" | sed -E '/^\[truncated:.*$/d')"
  key_points_json="$(printf '%s' "$answer_for_kp" | awk 'length($0) >= 12' | head -5 | awk '{ gsub(/^[[:space:]]+/, ""); print }' \
    | python3 -c 'import json,sys; print(json.dumps([l for l in sys.stdin if l.strip()]))')"
  printf '      "key_points": %s,\n' "$key_points_json"
  printf '      "ok": %s,\n' "$([ "$ok" -eq 1 ] && echo true || echo false)"
  # error: only meaningful on failure. On success, set null. On failure, take
  # the first non-meta stderr line (the meta line is just bookkeeping).
  if [ "$ok" -eq 1 ]; then
    printf '      "error": null,\n'
  else
    error_text="$(printf '%s' "$err" \
      | sed -E $'s/\x1b\\[[0-9;?]*[a-zA-Z]//g; s/\x1b\\][^\x07]*\x07//g' \
      | grep -v 'Terminated: 15' \
      | grep -v '^\[consult-kiro\]' \
      | grep -E 'AI_APICallError|Error:|error.error=|Unauthorized|No payment method|Rate limit|quota exceeded|too many requests|consult-kiro: no usable answer' \
      | tail -3)"
    if [ -z "$(printf '%s' "$error_text" | tr -d '[:space:]')" ]; then
      error_text="$(printf '%s' "$err" | grep -v '^\[consult-kiro\]' | grep -v 'Terminated: 15' | grep -v '^$' | head -3)"
    fi
    error_json="$(printf '%s' "$error_text" | python3 -c 'import json,sys; e=sys.stdin.read().strip(); print(json.dumps(e if e else None))')"
    printf '      "error": %s,\n' "$error_json"
  fi
  printf '      "time_s": %s,\n' "$time_s"
  printf '      "killed": %s\n' "$(printf '%s' "$killed" | python3 -c 'import json,sys; v=sys.stdin.read().strip(); print(json.dumps(v if v else None))')"
  # Tag the slot source so consumers can tell which results are spares.
  if [ "$phase" = "s" ]; then
    printf '      ,"source": "spare"\n'
  fi
  echo -n "    }"
done
echo ""
echo "  ],"

# failed list — build cleanly via Python to avoid newline-in-string bugs.
failed_json="$(printf '%s\n' "${failed_models[@]+"${failed_models[@]}"}" | python3 -c '
import json, sys
lines = [l.strip() for l in sys.stdin if l.strip()]
print(json.dumps(lines))
')"
printf '  "failed": %s,\n' "$failed_json"

# meta block — always emit. degraded: ok_count < min_success.
degraded=0
[ "$ok_count" -lt "$MIN_SUCCESS" ] && degraded=1
if [ "$degraded" -eq 1 ]; then
  printf '%s\n' "opencode-panel WARNING: ok_count=$ok_count < min_success=$MIN_SUCCESS - partial coverage, reconcile with care" >&2
fi
printf '  "meta": {"ok_count": %s, "total": %s, "min_success": %s, "degraded": %s, "primary_ok": %s, "spare_used": %s, "spare_ok": %s}\n' \
  "$ok_count" "$NMODELS" "$MIN_SUCCESS" "$([ "$degraded" -eq 1 ] && echo true || echo false)" \
  "$primary_ok_count" "$spare_used" "$spare_ok_count"
echo "}"
