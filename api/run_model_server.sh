#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PACKAGE_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
CONFIG_FILE="${CONFIG_FILE:-${SCRIPT_DIR}/config/config.json}"
CONDA_ENV_NAME="${CONDA_ENV_NAME:-mirror}"
REQUESTED_PYTHON_BIN="${PYTHON_BIN:-}"

if [[ -f /home/jihyunlee/anaconda3/bin/activate ]]; then
  source /home/jihyunlee/anaconda3/bin/activate "${CONDA_ENV_NAME}" || true
elif [[ -f "${HOME}/anaconda3/bin/activate" ]]; then
  source "${HOME}/anaconda3/bin/activate" "${CONDA_ENV_NAME}" || true
elif [[ -f "${HOME}/miniconda3/bin/activate" ]]; then
  source "${HOME}/miniconda3/bin/activate" "${CONDA_ENV_NAME}" || true
fi
PYTHON_BIN="${REQUESTED_PYTHON_BIN:-$(command -v python || command -v python3)}"

if [[ -n "${CONDA_PREFIX:-}" ]]; then
  export LD_LIBRARY_PATH="${CONDA_PREFIX}/lib:${CONDA_PREFIX}/targets/x86_64-linux/lib:${LD_LIBRARY_PATH:-}"
  export LIBRARY_PATH="${CONDA_PREFIX}/lib:${CONDA_PREFIX}/targets/x86_64-linux/lib:${LIBRARY_PATH:-}"
fi

json_get() {
  "${PYTHON_BIN}" - "$CONFIG_FILE" "$1" <<'PY'
import json
import sys
from pathlib import Path
data = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
cur = data
for part in sys.argv[2].split("."):
    if not part:
        continue
    cur = cur.get(part) if isinstance(cur, dict) else None
    if cur is None:
        break
print("" if cur is None else cur)
PY
}

resolve_path() {
  local candidate="$1"
  if [[ "${candidate}" = /* ]]; then
    printf '%s\n' "${candidate}"
  else
    printf '%s\n' "${PACKAGE_ROOT}/${candidate}"
  fi
}

resolve_lora_path() {
  local candidate
  candidate="$(resolve_path "$1")"
  if [[ -f "${candidate}/adapter_config.json" ]]; then
    printf '%s\n' "${candidate}"
    return 0
  fi
  local latest_checkpoint=""
  latest_checkpoint="$(
    find "${candidate}" -maxdepth 1 -type d -name 'checkpoint-*' -printf '%f\t%p\n' 2>/dev/null \
      | awk -F'\t' '$1 ~ /^checkpoint-[0-9]+$/ { sub("checkpoint-", "", $1); print $1 "\t" $2 }' \
      | sort -n \
      | tail -n 1 \
      | cut -f2-
  )"
  if [[ -n "${latest_checkpoint}" && -f "${latest_checkpoint}/adapter_config.json" ]]; then
    printf '%s\n' "${latest_checkpoint}"
    return 0
  fi
  printf '%s\n' "${candidate}"
}

PORT="$(json_get vllm_server_port)"
MODEL_PATH="$(json_get vllm_model_path)"
MODEL_NAME="$(json_get vllm_base_model_name)"
[[ -n "${MODEL_NAME}" ]] || MODEL_NAME="$(json_get vllm_model_name)"
MAX_MODEL_LEN="$(json_get max_model_length)"

DTYPE="${DTYPE:-bfloat16}"
TP_SIZE="${TP_SIZE:-2}"
CUDA_VISIBLE_DEVICES="${CUDA_VISIBLE_DEVICES:-0,1}"
GPU_MEMORY_UTILIZATION="${GPU_MEMORY_UTILIZATION:-0.95}"
KV_CACHE_DTYPE="${KV_CACHE_DTYPE:-}"
ENFORCE_EAGER="${ENFORCE_EAGER:-1}"
VLLM_SERVER_HOST="${VLLM_SERVER_HOST:-0.0.0.0}"

export CUDA_VISIBLE_DEVICES

mapfile -t LORA_MODULES < <("${PYTHON_BIN}" - "$CONFIG_FILE" "$PACKAGE_ROOT" <<'PY'
import json
import sys
from pathlib import Path
config = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
for _, mode in (config.get("modes") or {}).items():
    model_name = mode.get("model_name")
    lora_path = mode.get("lora_path")
    if model_name and lora_path:
        print(f"{model_name}\t{lora_path}")
PY
)

ARGS=(
  "${PYTHON_BIN}" -m vllm.entrypoints.openai.api_server
  --model "${MODEL_PATH}"
  --served-model-name "${MODEL_NAME}"
  --host "${VLLM_SERVER_HOST}"
  --port "${PORT}"
  --dtype "${DTYPE}"
  --tensor-parallel-size "${TP_SIZE}"
  --max-model-len "${MAX_MODEL_LEN}"
  --gpu-memory-utilization "${GPU_MEMORY_UTILIZATION}"
  --trust-remote-code
)

if [[ -n "${KV_CACHE_DTYPE}" ]]; then
  ARGS+=(--kv-cache-dtype "${KV_CACHE_DTYPE}")
fi

if [[ "${ENFORCE_EAGER}" != "0" ]]; then
  ARGS+=(--enforce-eager)
fi

RESOLVED_LORAS=()
for row in "${LORA_MODULES[@]}"; do
  name="${row%%$'\t'*}"
  lora="${row#*$'\t'}"
  resolved="$(resolve_lora_path "${lora}")"
  if [[ ! -f "${resolved}/adapter_config.json" ]]; then
    echo "Invalid LoRA adapter for ${name}: ${resolved}" >&2
    exit 1
  fi
  RESOLVED_LORAS+=("${name}=${resolved}")
done

if [[ "${#RESOLVED_LORAS[@]}" -gt 0 ]]; then
  ARGS+=(--enable-lora --max-loras "${#RESOLVED_LORAS[@]}" --lora-modules "${RESOLVED_LORAS[@]}")
fi

echo "Starting vLLM server on ${VLLM_SERVER_HOST}:${PORT}"
echo "Base model: ${MODEL_PATH}"
printf 'LoRA module: %s\n' "${RESOLVED_LORAS[@]}"
exec "${ARGS[@]}"
