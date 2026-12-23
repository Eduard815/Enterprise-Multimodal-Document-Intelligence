# Troubleshooting

## Docker Desktop (Windows) crashes at start: "The file cannot be accessed by the system"

Symptom (`%LOCALAPPDATA%\Docker\log\host\com.docker.backend.exe.log`):

```
starting services: initializing Secrets Engine: listening on unix://...\docker-secrets-engine\engine.sock:
remove ...\engine.sock: The file cannot be accessed by the system.
starting services: initializing Inference manager: listening on unix://...\Docker\run\dockerInference: ...
```

Cause: Windows AF_UNIX socket files (reparse points) left behind by a previous Docker Desktop session
cannot be opened or deleted any more (`Remove-Item`, `del` and `fsutil reparsepoint delete` all fail),
so Docker cannot re-create its listeners. Fix without "Reset to factory defaults": quit Docker Desktop,
then move the two runtime folders out of the way (they only hold sockets; Docker re-creates them):

```powershell
Get-Process 'Docker Desktop','com.docker.backend' -ErrorAction SilentlyContinue | Stop-Process -Force
Rename-Item "$env:LOCALAPPDATA\docker-secrets-engine" "docker-secrets-engine.stale-$(Get-Date -f yyyyMMdd-HHmmss)"
Rename-Item "$env:LOCALAPPDATA\Docker\run" "run.stale-$(Get-Date -f yyyyMMdd-HHmmss)"
Start-Process "C:\Program Files\Docker\Docker\Docker Desktop.exe"
```

The renamed folders cannot be deleted either (same reason); they are harmless and can be removed after
a reboot. It happened again on 2 December (Docker Desktop 4.61.0) and the same fix worked. If it repeats on
every start, updating Docker Desktop / WSL is the durable fix.

## `pull access denied for minio/minio`

MinIO no longer publishes community images on Docker Hub. `docker-compose.yml` uses the archived
Bitnami build of the same release (`bitnamilegacy/minio:2024.10.13`, data in `/bitnami/minio/data`).
Any S3-compatible store works: set `STORAGE_BACKEND=s3`, `OBJECT_STORAGE_ENDPOINT`, credentials and
`OBJECT_STORAGE_PUBLIC_ENDPOINT` (the host browsers use for presigned links).

## API refuses to start: "active index ... was built with ..."

`EMBEDDING_PROVIDER` changed after documents were indexed. Rebuild the vectors (no re-parsing, no OCR):
`python -m scripts.rebuild_index --version v2`, or point back to the previous model.

## Answers say "extractive (fallback: ollama unavailable)"

The local LLM is not reachable. Start Ollama (`ollama serve` or the Ollama app), make sure the model
exists (`ollama list` shows `qwen3.5:4b`, otherwise `ollama pull qwen3.5:4b`), and check `/health`
(`"llm": "ok"`). From Docker the API calls `http://host.docker.internal:11434`; override with
`OLLAMA_URL_FROM_DOCKER` if Ollama runs elsewhere. The first answer after a pause takes longer while
Ollama loads the model into GPU memory (`keep_alive` is 30 minutes).

The very first request after Ollama is installed or updated can take minutes: the NVIDIA driver compiles
the GPU code once and caches it (about 2 minutes on an A40, over 3 on an RTX 4050 laptop). A request
longer than `LLM_TIMEOUT_SECONDS` (180) falls back to the extractive answer. Send one throwaway request
first, above all before a benchmark: `ollama run qwen3.5:4b "hi"`.

## "model qwen3.5:4b not found on the Ollama server" although `ollama list` shows it

Two Ollama servers share port 11434: the Ollama app on `127.0.0.1` (which has `qwen3.5:4b`) and a
Docker container of another project (for example one that has only `qwen2.5-coder`) published on all
interfaces, including IPv6. `localhost` can resolve to `::1` and reach
the container. The project therefore uses `OLLAMA_URL=http://127.0.0.1:11434` (default and `.env`);
restart the API after changing `.env`. Check which server answers with
`curl http://127.0.0.1:11434/api/tags` vs `curl http://localhost:11434/api/tags`. If the LLM is still not
reachable, questions are answered by the offline generator and the UI says "Answered without the LLM".

Docker stack of this project: `host.docker.internal:11434` reaches the host's wildcard listener, i.e. the
other project's container while it runs. Either stop that container while using this stack, or run the
Ollama app on another port (`OLLAMA_HOST=0.0.0.0:11435`) and start the stack with
`OLLAMA_URL_FROM_DOCKER=http://host.docker.internal:11435`.

## `fetch_real_corpus`: "SHA-256 ... does not match the recorded ..."

An upstream file of the real corpus changed (or the download was cut). The build stops on purpose: a
silently different file would change the benchmark. Delete the file from `.data/real_corpus/cache/`
and run `python -m scripts.fetch_real_corpus` again. If the source really published a new version,
check the questions that cite it, then update its `sha256` in
`benchmarks/datasets/real_corpus_sources.json`. Without network, `--offline` rebuilds from the cache.

## First query is slow

The first request loads ONNX models (embeddings, OCR). The API warms the embedder at startup; the OCR
model loads on the first scanned page a worker processes.

## Port already in use

The stack publishes 8000 (API/UI), 5432, 6379, 6333, 9000/9001 and, with `--profile observability`,
3300 (Grafana, `GRAFANA_HOST_PORT`), 9090, 16686, 4318. Stop a locally running `uvicorn` before `docker compose up`.
