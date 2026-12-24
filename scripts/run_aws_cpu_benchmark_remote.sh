#!/usr/bin/env bash
set -euo pipefail

LLAMA_CPP_COMMIT="${LLAMA_CPP_COMMIT:-15586e2d7165570fb3aa7c26e0d442e289ef69de}"
MODEL_URL="${MODEL_URL:-https://huggingface.co/Qwen/Qwen3-4B-GGUF/resolve/main/Qwen3-4B-Q4_K_M.gguf}"
MODEL_LABEL="${MODEL_LABEL:-qwen3-4b-q4_k_m}"
MODEL_FILE="${MODEL_FILE:-$HOME/models/Qwen3-4B-Q4_K_M.gguf}"
PORT="${PORT:-8081}"
OUT="${OUT:-$HOME/enable-ai/measurements/qwen3-4b-c6i-xlarge-cpu.jsonl}"

cd "$HOME/enable-ai"
mkdir -p "$HOME/models" "$HOME/measurements" measurements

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
.venv/bin/villagewell-detect --probe-only > measurements/aws_c6i_xlarge_probe.json

SERVER_COMMAND="$HOME/llama.cpp/build/bin/llama-server -m $MODEL_FILE --host 127.0.0.1 --port $PORT -c 4096 -ngl 0 --no-webui"
nohup $SERVER_COMMAND > "$HOME/measurements/llama-server.log" 2>&1 &
SERVER_PID=$!
trap 'kill "$SERVER_PID" 2>/dev/null || true' EXIT

for _ in $(seq 1 120); do
  if curl -fsS "http://127.0.0.1:$PORT/health" >/dev/null; then
    break
  fi
  sleep 1
done

.venv/bin/python scripts/benchmark_endpoint.py "$PORT" \
  --from measurements/aws_c6i_xlarge_probe.json \
  --model "$MODEL_LABEL" \
  --model-file "$MODEL_FILE" \
  --server-command "$SERVER_COMMAND" \
  --output "$OUT" \
  --notes "AWS c6i.xlarge CPU-only control run; real EC2 VM, not target donated hardware."

echo "$OUT"
