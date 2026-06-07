#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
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

PORT="$("${PYTHON_BIN}" - "$CONFIG_FILE" <<'PY'
import json
import sys
from pathlib import Path
print(json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")).get("frontend_server_port", 8000))
PY
)"

export CONFIG_PATH="${CONFIG_FILE}"
export FRONTEND_SERVER_PORT="${PORT}"
export FRONTEND_SERVER_HOST="${FRONTEND_SERVER_HOST:-0.0.0.0}"

exec "${PYTHON_BIN}" "${SCRIPT_DIR}/src/app.py"
