# Developer commands (Linux/macOS). Windows: scripts/dev.ps1 has the same targets.
.PHONY: install up down logs test test-fast lint typecheck migrate seed benchmark benchmark-semantic baseline calibrate load-test run worker fetch-real seed-real run-real benchmark-real

install:      ## dependencies from the lockfile
	uv sync --frozen --extra ocr --extra ml

up:           ## full local stack (postgres, redis, qdrant, minio, api, worker)
	docker compose up -d --build

down:
	docker compose down

logs:
	docker compose logs -f api worker

migrate:
	uv run alembic upgrade head

seed:         ## demo tenants, users and mixed corpus
	uv run python -m scripts.seed_demo

run:          ## API + UI on http://localhost:8000 (inline queue, offline providers)
	uv run uvicorn apps.api.main:create_app --factory --reload --port 8000

fetch-real:   ## download + SHA-256-verify the real public-document corpus (.data/real_corpus)
	uv run python -m scripts.fetch_real_corpus

seed-real:    ## real corpus in its own data dir (.data/real_app); the demo database stays untouched
	DATA_DIR=.data/real_app uv run python -m scripts.seed_demo --real

run-real:     ## API + UI on http://localhost:8003 over the real corpus
	DATA_DIR=.data/real_app uv run uvicorn apps.api.main:create_app --factory --port 8003

benchmark-real:  ## golden_real_v1 on the real corpus (BGE-small, hybrid + rerank); reuses the index in .bench
	uv run python -m benchmarks.runners.run_benchmark --corpus real --embedder fastembed --configs hybrid+rerank --reuse

worker:
	uv run python -m apps.worker.main

lint:
	uv run ruff check . && uv run ruff format --check .

typecheck:
	uv run mypy

test-fast:    ## unit tests only
	uv run pytest tests/unit -q

test:         ## everything (integration tests needing services skip without TEST_*_URL)
	uv run pytest -q

benchmark:    ## golden dataset: dense vs sparse vs hybrid vs reranker vs chunkers
	uv run python -m benchmarks.runners.run_benchmark

benchmark-semantic:  ## fastembed embeddings + cross-encoder config (downloads ONNX models once)
	uv run python -m benchmarks.runners.run_benchmark --embedder fastembed --cross-encoder

load-test:    ## concurrent queries + concurrent ingestion, p50/p95/p99 + QPS
	uv run python -m benchmarks.runners.load_test --concurrency 8 --seconds 20 --ingest

baseline:
	uv run python -m benchmarks.runners.run_benchmark --configs hybrid+rerank --save-baseline

calibrate:
	uv run python -m scripts.calibrate_abstention --reuse
