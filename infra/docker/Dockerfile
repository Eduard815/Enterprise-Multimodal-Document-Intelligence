# One image, two processes (api / worker) - selected by the container command.
# Reproducible: dependencies come from uv.lock (`uv sync --frozen`); the semantic embedding model is
# downloaded at build time, so containers never fetch models at runtime.
FROM python:3.12-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv PATH="/opt/venv/bin:$PATH" FASTEMBED_CACHE_PATH=/opt/models

RUN apt-get update && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 curl \
    && rm -rf /var/lib/apt/lists/*
COPY --from=ghcr.io/astral-sh/uv:0.10.6 /uv /usr/local/bin/uv

WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --extra ocr --extra ml --no-install-project
RUN python -c "from fastembed import TextEmbedding; TextEmbedding('BAAI/bge-small-en-v1.5', cache_dir='/opt/models')"

COPY packages ./packages
COPY apps ./apps
COPY scripts ./scripts
COPY benchmarks ./benchmarks
COPY alembic.ini ./
RUN uv sync --frozen --no-dev --extra ocr --extra ml

RUN useradd --create-home --uid 10001 edi && mkdir -p /data && chown -R edi /data /app /opt/models
USER edi
ENV APP_ENV=production DATA_DIR=/data
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --retries=5 CMD curl -fsS http://localhost:8000/health || exit 1
# one process per container: Prometheus metrics stay consistent; scale with replicas, not --workers
CMD ["uvicorn", "apps.api.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
