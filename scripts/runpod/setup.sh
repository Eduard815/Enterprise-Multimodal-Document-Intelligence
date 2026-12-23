#!/usr/bin/env bash
# One-time setup of the project on a RunPod GPU pod (Ubuntu image with CUDA 12, e.g. the RunPod PyTorch template).
# Run on the pod, from the project directory (push.sh copies it to /workspace/edi):
#     bash scripts/runpod/setup.sh
# Idempotent: re-running skips what is already installed. Everything large lives on the /workspace volume,
# so a pod restart keeps the model, the Python environment and the corpus.
set -euo pipefail
cd "$(dirname "$0")/../.."
WORK="${WORKSPACE:-/workspace}"
MODEL="${OLLAMA_MODEL:-qwen3.5:27b}"
export OLLAMA_MODELS="$WORK/ollama-models" UV_CACHE_DIR="$WORK/.uv-cache" FASTEMBED_CACHE_PATH="$WORK/.fastembed"
export UV_NO_SYNC=1 PATH="$HOME/.local/bin:$PATH"

echo "== system packages"
if ! command -v curl >/dev/null || ! command -v zstd >/dev/null; then
  apt-get update -y && apt-get install -y --no-install-recommends curl ca-certificates zstd libgl1 libglib2.0-0
fi
nvidia-smi --query-gpu=name,memory.total --format=csv,noheader

echo "== uv + Python environment"
command -v uv >/dev/null || curl -LsSf https://astral.sh/uv/install.sh | sh
uv sync --frozen --extra ocr --extra ml
# GPU build of ONNX Runtime for fastembed (embeddings, cross-encoder). Same Python module name, so the CPU
# build is removed first; scripts then call .venv/bin/python directly (UV_NO_SYNC) so uv does not put it back.
if ! .venv/bin/python -c "import onnxruntime as o, sys; sys.exit('CUDAExecutionProvider' not in o.get_available_providers())" 2>/dev/null; then
  uv pip uninstall onnxruntime || true
  uv pip install "onnxruntime-gpu[cuda,cudnn]>=1.21"
fi
.venv/bin/python - <<'EOF'
import onnxruntime as o
try:
    o.preload_dlls()  # CUDA / cuDNN shipped as pip wheels
except Exception as exc:  # older builds: rely on the system libraries
    print("preload_dlls:", exc)
print("ONNX providers:", o.get_available_providers())
EOF

echo "== Ollama + $MODEL"
command -v ollama >/dev/null || curl -fsSL https://ollama.com/install.sh | sh
if ! curl -sf http://127.0.0.1:11434/api/tags >/dev/null; then
  nohup ollama serve >"$WORK/ollama.log" 2>&1 &
  for _ in $(seq 30); do curl -sf http://127.0.0.1:11434/api/tags >/dev/null && break; sleep 1; done
fi
ollama pull "$MODEL"

echo "== configuration"
if [ ! -f .env ]; then
  cp scripts/runpod/env.runpod.example .env
  sed -i "s/^JWT_SECRET=.*/JWT_SECRET=$(.venv/bin/python -c 'import secrets; print(secrets.token_urlsafe(48))')/" .env
fi

echo "== real corpus (downloaded from the original sources, SHA-256 verified)"
.venv/bin/python -m scripts.fetch_real_corpus

echo
echo "Setup done. Next: see docs/RUNPOD.md (benchmarks, UI through an SSH tunnel)."
