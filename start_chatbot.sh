#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export FRONTEND_SERVER_HOST="${FRONTEND_SERVER_HOST:-0.0.0.0}"
exec "${SCRIPT_DIR}/api/run_chatbot.sh"
