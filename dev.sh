#!/bin/sh
# Starts the backend and the browser version of the app. Ctrl+C stops both.
cd "$(dirname "$0")" || exit 1
OCRLLM_TOKEN=$(openssl rand -hex 32)
export OCRLLM_TOKEN
port=${OCRLLM_PORT:-8765}
export OCRLLM_BACKEND="http://127.0.0.1:$port"

backend/.venv/bin/python -m ocrllm --port "$port" ${OCRLLM_DATA:+--data "$OCRLLM_DATA"} &
backend=$!
(cd frontend && exec node node_modules/vite/bin/vite.js --clearScreen false) &
frontend=$!

stop() {
  trap - INT TERM
  kill $backend $frontend 2>/dev/null
  wait $backend $frontend 2>/dev/null
  exit
}
trap stop INT TERM

# If one of the two ends, the other is of no use.
while kill -0 $backend 2>/dev/null && kill -0 $frontend 2>/dev/null; do
  sleep 1 &
  wait $!
done
stop
