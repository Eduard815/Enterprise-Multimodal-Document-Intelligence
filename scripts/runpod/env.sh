# Source after every pod (re)start, from /workspace/edi:   source scripts/runpod/env.sh
# Puts the tools on PATH, points caches at the persistent volume and makes sure Ollama is running.
WORK="${WORKSPACE:-/workspace}"
export OLLAMA_MODELS="$WORK/ollama-models" UV_CACHE_DIR="$WORK/.uv-cache" FASTEMBED_CACHE_PATH="$WORK/.fastembed"
export UV_NO_SYNC=1 PYTHONIOENCODING=utf-8 PATH="$PWD/.venv/bin:$HOME/.local/bin:$PATH"
if ! curl -sf http://127.0.0.1:11434/api/tags >/dev/null; then
  nohup ollama serve >"$WORK/ollama.log" 2>&1 &
  for _ in $(seq 30); do curl -sf http://127.0.0.1:11434/api/tags >/dev/null && break; sleep 1; done
fi
echo "python: $(command -v python) | ollama: $(curl -s http://127.0.0.1:11434/api/tags | python -c 'import json,sys; print([m["name"] for m in json.load(sys.stdin)["models"]])')"
