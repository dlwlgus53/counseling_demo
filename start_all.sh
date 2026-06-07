#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

PYTHON_BIN="${PYTHON_BIN:-$(command -v python3 || command -v python)}"

export VLLM_SERVER_HOST="${VLLM_SERVER_HOST:-0.0.0.0}"
"${SCRIPT_DIR}/api/run_model_server.sh" &
MODEL_PID="$!"
trap 'kill "${MODEL_PID}" 2>/dev/null || true' EXIT

"${PYTHON_BIN}" - "${SCRIPT_DIR}/api/config/config.json" <<'PY'
import json
import sys
import time
import urllib.request
from pathlib import Path

config = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
port = config.get("vllm_server_port", 8001)
url = f"http://127.0.0.1:{port}/v1/models"
print(f"Waiting for vLLM at {url}")
for _ in range(180):
    try:
        with urllib.request.urlopen(url, timeout=2) as res:
            if 200 <= res.status < 300:
                print("vLLM is ready.")
                raise SystemExit(0)
    except Exception:
        time.sleep(2)
raise SystemExit("Timed out waiting for vLLM.")
PY

export FRONTEND_SERVER_HOST="${FRONTEND_SERVER_HOST:-0.0.0.0}"
exec "${SCRIPT_DIR}/api/run_chatbot.sh"
