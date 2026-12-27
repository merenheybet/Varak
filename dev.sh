#!/bin/sh
# Starts the backend and the browser version of the app. Ctrl+C stops both.
set -e
cd "$(dirname "$0")"
OCRLLM_TOKEN=$(openssl rand -hex 32)
export OCRLLM_TOKEN
port=${OCRLLM_PORT:-8765}
export OCRLLM_BACKEND="http://127.0.0.1:$port"
backend/.venv/bin/python -m ocrllm --port "$port" ${OCRLLM_DATA:+--data "$OCRLLM_DATA"} &
backend=$!
trap 'kill $backend 2>/dev/null; wait $backend 2>/dev/null' EXIT INT TERM
echo "Open http://127.0.0.1:5173"
(cd frontend && npx vite --clearScreen false)
