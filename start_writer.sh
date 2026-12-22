#!/bin/bash
# Fetches the language model that writes the headlines and starts it on 127.0.0.1:8099. Used on GitHub (Linux).
set -euo pipefail
dir="${1:-$HOME/writer}"; mkdir -p "$dir"; cd "$dir"
model=https://huggingface.co/unsloth/Qwen3.5-4B-GGUF/resolve/e87f176479d0855a907a41277aca2f8ee7a09523/Qwen3.5-4B-Q4_K_M.gguf
model_sum=00fe7986ff5f6b463e62455821146049db6f9313603938a70800d1fb69ef11a4
runner=https://github.com/ggml-org/llama.cpp/releases/download/b13588/llama-b13588-bin-ubuntu-x64.tar.gz
runner_sum=9e7aa331e8e1e0469a90d60c7edec0ea3f10e8792da900eab0b1b22b49234887
[ -s model.gguf ] || curl -fsSL --retry 3 "$model" -o model.gguf
[ -s runner.tar.gz ] || curl -fsSL --retry 3 "$runner" -o runner.tar.gz
printf '%s  model.gguf\n%s  runner.tar.gz\n' "$model_sum" "$runner_sum" | sha256sum -c - || { rm -f model.gguf runner.tar.gz; exit 1; }
rm -rf bin; mkdir bin; tar -xzf runner.tar.gz -C bin
server=$(find "$PWD/bin" -name llama-server -type f | head -1)
LD_LIBRARY_PATH=$(dirname "$server") nohup "$server" -m model.gguf --host 127.0.0.1 --port 8099 -c 4096 -np 1 -t "$(nproc)" > server.log 2>&1 &
for _ in $(seq 60); do curl -fs http://127.0.0.1:8099/health > /dev/null && exit 0; sleep 2; done
tail -20 server.log; exit 1
