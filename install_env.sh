#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CONDA_ENV_NAME="${CONDA_ENV_NAME:-mirror}"

if command -v conda >/dev/null 2>&1 && [[ -f "${SCRIPT_DIR}/environment.yml" ]]; then
  conda env create -n "${CONDA_ENV_NAME}" -f "${SCRIPT_DIR}/environment.yml" || \
    conda env update -n "${CONDA_ENV_NAME}" -f "${SCRIPT_DIR}/environment.yml"
else
  PYTHON_BIN="${PYTHON_BIN:-$(command -v python3 || command -v python)}"
  "${PYTHON_BIN}" -m pip install -r "${SCRIPT_DIR}/requirements.txt"
  "${PYTHON_BIN}" -m pip install vllm
fi
