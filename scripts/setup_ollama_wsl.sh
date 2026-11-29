#!/usr/bin/env bash
# installs ollama inside WSL (CPU) and pulls the two small open models forgeai uses locally:
#   qwen2.5:3b-instruct  -> agent / generator
#   llama3.2:3b          -> judge (different model family, to reduce self-preference bias)
set -e
sudo apt-get install -y zstd >/dev/null
command -v ollama >/dev/null || curl -fsSL https://ollama.com/install.sh | sh
if ! curl -s localhost:11434/api/tags >/dev/null; then
  nohup ollama serve > /tmp/ollama_serve.log 2>&1 &
  sleep 5
fi
ollama pull qwen2.5:3b-instruct
ollama pull llama3.2:3b
ollama list
