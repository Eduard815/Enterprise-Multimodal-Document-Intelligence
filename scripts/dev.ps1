# Windows equivalent of the Makefile:  .\scripts\dev.ps1 <target>
# Windows blocks local scripts by default; the bypass below applies to this one command only:
#   powershell -ExecutionPolicy Bypass -File .\scripts\dev.ps1 <target>
param([Parameter(Position = 0)][string]$Target = "help")
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)

switch ($Target) {
    "install"   { uv sync --frozen --extra ocr --extra ml }
    "up"        { docker compose up -d --build }
    "down"      { docker compose down }
    "logs"      { docker compose logs -f api worker }
    "migrate"   { uv run alembic upgrade head }
    "seed"      { uv run python -m scripts.seed_demo }
    "run"       { uv run uvicorn apps.api.main:create_app --factory --reload --port 8000 }
    # real public documents in their own data directory (the demo database stays untouched)
    "fetch-real" { uv run python -m scripts.fetch_real_corpus }
    "seed-real" { $env:DATA_DIR = ".data/real_app"; uv run python -m scripts.seed_demo --real }
    "run-real"  { $env:DATA_DIR = ".data/real_app"; uv run uvicorn apps.api.main:create_app --factory --port 8003 }
    "benchmark-real" { uv run python -m benchmarks.runners.run_benchmark --corpus real --embedder fastembed --configs hybrid+rerank --reuse }
    "worker"    { uv run python -m apps.worker.main }
    "lint"      { uv run ruff check .; if ($?) { uv run ruff format --check . } }
    "typecheck" { uv run mypy }
    "test-fast" { uv run pytest tests/unit -q }
    "test"      { uv run pytest -q }
    "benchmark" { uv run python -m benchmarks.runners.run_benchmark }
    "benchmark-semantic" { uv run python -m benchmarks.runners.run_benchmark --embedder fastembed --cross-encoder }
    "load-test" { uv run python -m benchmarks.runners.load_test --concurrency 8 --seconds 20 --ingest }
    "baseline"  { uv run python -m benchmarks.runners.run_benchmark --configs hybrid+rerank --save-baseline }
    "calibrate" { uv run python -m scripts.calibrate_abstention --reuse }
    default     { Write-Host "targets: install up down logs migrate seed run fetch-real seed-real run-real worker lint typecheck test-fast test benchmark benchmark-semantic benchmark-real load-test baseline calibrate" }
}
