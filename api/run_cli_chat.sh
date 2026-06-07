#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CONFIG_FILE="${CONFIG_FILE:-${SCRIPT_DIR}/config/config.json}"

if [[ -f /home/jihyunlee/anaconda3/bin/activate ]]; then
  source /home/jihyunlee/anaconda3/bin/activate mirror
fi

PORT="$(jq -r '.frontend_server_port' "${CONFIG_FILE}")"
BASE_URL="${BASE_URL:-http://127.0.0.1:${PORT}}"

export CONFIG_PATH="${CONFIG_FILE}"

exec python "${SCRIPT_DIR}/cli_chat.py" --base-url "${BASE_URL}" "$@"
