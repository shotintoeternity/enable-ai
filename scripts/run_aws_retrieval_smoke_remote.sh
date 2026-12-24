#!/usr/bin/env bash
set -euo pipefail

LLAMA_CPP_COMMIT="${LLAMA_CPP_COMMIT:-15586e2d7165570fb3aa7c26e0d442e289ef69de}"
MODEL_URL="${MODEL_URL:-https://huggingface.co/Qwen/Qwen3-4B-GGUF/resolve/main/Qwen3-4B-Q4_K_M.gguf}"
MODEL_LABEL="${MODEL_LABEL:-qwen3-4b-quick}"
MODEL_FILE="${MODEL_FILE:-$HOME/models/Qwen3-4B-Q4_K_M.gguf}"
PORT="${PORT:-8081}"
QUERY="${QUERY:-what should I ask a fever patient?}"
OUT="${OUT:-$HOME/enable-ai/measurements/aws-c6i-xlarge/retrieval-grounded-answer-smoke.json}"

cd "$HOME/enable-ai"
mkdir -p "$HOME/models" "$HOME/measurements" measurements/aws-c6i-xlarge

sudo apt-get update
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y \
  build-essential \
  ca-certificates \
  cmake \
  curl \
  git \
  python3-venv

make test

if [ ! -d "$HOME/llama.cpp/.git" ]; then
  git clone https://github.com/ggml-org/llama.cpp.git "$HOME/llama.cpp"
fi

cd "$HOME/llama.cpp"
git fetch --quiet origin "$LLAMA_CPP_COMMIT"
git checkout --quiet "$LLAMA_CPP_COMMIT"
cmake -B build -DCMAKE_BUILD_TYPE=Release -DLLAMA_CURL=OFF
cmake --build build --config Release -j "$(nproc)" --target llama-server llama-cli

if [ ! -f "$MODEL_FILE" ]; then
  curl -L --fail --output "$MODEL_FILE" "$MODEL_URL"
fi
sha256sum "$MODEL_FILE"

cd "$HOME/enable-ai"
PYTHONPATH=tools .venv/bin/python -m villagewell_content.cli index \
  examples/content-packs/demo-public-domain \
  --output examples/content-packs/demo-public-domain/index.sqlite3 \
  --built-at 2026-08-07T00:00:00+00:00

SERVER_COMMAND="$HOME/llama.cpp/build/bin/llama-server -m $MODEL_FILE --host 127.0.0.1 --port $PORT -c 4096 -ngl 0 --no-webui"
nohup $SERVER_COMMAND > "$HOME/measurements/retrieval-smoke-llama-server.log" 2>&1 &
SERVER_PID=$!
trap 'kill "$SERVER_PID" 2>/dev/null || true' EXIT

for _ in $(seq 1 180); do
  if curl -fsS "http://127.0.0.1:$PORT/health" >/dev/null; then
    break
  fi
  sleep 1
done

PYTHONPATH=tools .venv/bin/python -m villagewell_content.cli answer \
  examples/content-packs/demo-public-domain/index.sqlite3 \
  "$QUERY" \
  --model "$MODEL_LABEL" \
  --mode quick \
  --endpoint "http://127.0.0.1:$PORT" \
  --limit 1 \
  > "$OUT"

echo "$OUT"
