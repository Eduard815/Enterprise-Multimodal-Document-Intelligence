# Running on a RunPod GPU pod

The laptop has a 6 GB GPU, which limits the system to Qwen 3.5 4B and small CPU embeddings. On a rented
48 GB GPU (A40 / L40S) the same code runs these models:
- Qwen 3.5 27B;
- larger embedding models;
- a GPU cross-encoder.

Everything (API, UI, SQLite, local index, Ollama) runs inside the pod and listens on `127.0.0.1` only.
You reach it through an SSH tunnel, so nothing is exposed publicly. The laptop setup keeps working
unchanged.

A pod is billed per second while it runs. Stop it when you are done; the volume keeps the model,
environment and data. Prices are on the RunPod console.

## 1. Create the pod (RunPod console)

- **GPU:** A40 or L40S (48 GB).
- **Template:** RunPod PyTorch (Ubuntu, CUDA 12).
- **Disk:** container disk 30 GB, volume 80 GB mounted at `/workspace`. The volume holds Qwen 27B
  (~17 GB), the Python environment, embedding models and data.
- **Ports:** expose TCP port 22 (SSH). No HTTP ports are needed.
- **SSH key:** add your public key under Settings → SSH Public Keys. The scripts default to
  `~/.ssh/runpod_airt`.

The console then shows "SSH over exposed TCP": an IP and a port.

## 2. Copy the project and set it up

From the laptop, in the project folder (Git Bash):

```bash
bash scripts/runpod/push.sh <ip> <port>
```

On the pod:

```bash
ssh root@<ip> -p <port> -i ~/.ssh/runpod_airt
```

```bash
cd /workspace/edi && bash scripts/runpod/setup.sh
```

`setup.sh` takes about 15-25 minutes the first time, mostly the model download. It installs:
- uv and the locked Python environment;
- the GPU build of ONNX Runtime;
- Ollama and `qwen3.5:27b`.

It also writes `.env` from `scripts/runpod/env.runpod.example`, with a random JWT secret, and downloads
the real corpus with its SHA-256 checks. After a pod restart:

```bash
cd /workspace/edi && source scripts/runpod/env.sh
```

### If RunPod migrated the pod

When the machine that holds the volume has no free GPU, RunPod starts the pod on another machine and
copies the volume there, slowly (about 2.5 MB/s on 2 December), so the model, the environment or the
index may not have arrived yet. This happened on 25 and 28 November and twice on 2 December, once in
the middle of a run. Instead of waiting, put everything on the container disk (fast, but lost when the
pod stops). From the laptop:

```bash
REMOTE_DIR=/root/edi bash scripts/runpod/push.sh <ip> <port>
```

Then copy the benchmark index from the laptop (about 270 MB compressed):

```bash
tar -czf bench.tgz .bench/data-real-fastembed .bench/real_corpus
scp -P <port> -i ~/.ssh/runpod_airt bench.tgz root@<ip>:/root/
ssh -p <port> -i ~/.ssh/runpod_airt root@<ip> "cd /root/edi && tar --no-same-owner -xzf /root/bench.tgz && rm /root/bench.tgz"
```

On the pod:

```bash
cd /root/edi && WORKSPACE=/root/work bash scripts/runpod/setup.sh
```

```bash
cd /root/edi && WORKSPACE=/root/work source scripts/runpod/env.sh
```

On 2 December this took about 5 minutes in all (the 17 GB model downloaded at about 650 MB/s).
`pull_reports.sh` and `pull_index.sh` take the same `REMOTE_DIR=/root/edi`.

## 3. Benchmarks

Tag runs with `--tag runpod` so their reports and baselines never overwrite the laptop's. The main
result is the `hybrid+cross-encoder` configuration (`--cross-encoder` adds it; `hybrid+rerank` uses the
lexical reranker), and `--reuse` keeps the index already built (without it the runner deletes the index
and builds it again):

```bash
python -m benchmarks.runners.run_benchmark --corpus real --embedder fastembed --llm ollama --cross-encoder --configs hybrid+cross-encoder --tag runpod --reuse
```

Model choices are tried on the validation split first (`--split validation`). The embedding model is
set with `EMBEDDING_MODEL` and `EMBEDDING_DIM`; each model gets its own benchmark directory, so indexes
never mix.

To copy the reports back to the laptop:

```bash
bash scripts/runpod/pull_reports.sh <ip> <port>
```

To copy a benchmark index built on the pod (for example one whose charts were read by the 27B
model) back to the laptop:

```bash
bash scripts/runpod/pull_index.sh <ip> <port>            # .bench/data-real-fastembed
```

It downloads into a temporary folder, checks the file count against the pod, and only then replaces
the laptop's index, which is kept as `.bench/data-real-fastembed.before-pull-<time>`. The laptop can
then use the chart readings without running the vision model.

## 4. Use the UI from the laptop

On the pod, once:

```bash
DATA_DIR=.data/real_app python -m scripts.seed_demo --real
```

Then start the server:

```bash
DATA_DIR=.data/real_app nohup python -m uvicorn apps.api.main:create_app --factory --host 127.0.0.1 --port 8003 > /workspace/api.log 2>&1 &
```

On the laptop, keep this running:

```bash
ssh -N -L 8004:127.0.0.1:8003 root@<ip> -p <port> -i ~/.ssh/runpod_airt
```

Then open http://localhost:8004. Port 8003 on the laptop is the local real-corpus UI, so the tunnel
uses 8004. The demo login (`APP_ENV=local`) is reachable only through this tunnel.

RunPod's network sometimes resets idle SSH connections. If the page stops loading, run the tunnel
command again. The `ServerAliveInterval` option, as in `ssh -o ServerAliveInterval=10 -N -L ...`, makes
resets rarer.

## Results (A40)

| | laptop (Qwen 4B, lexical reranker) | pod, 24 Nov (Qwen 27B, bge-reranker-v2-m3 on GPU) | pod, round 4 | pod, round 5 (charts read) | **pod, round 6** | pod, round 6, neutral prompts (22 Dec) |
|---|---|---|---|---|---|---|
| answer accuracy, 125 real questions | 0.505 (0.567 after round 4) | 0.649 | 0.742 | 0.763 | **0.907** | **0.907** |
| validation / test | 0.368 / 0.538 | 0.684 / 0.641 | 0.842 / 0.718 | 0.842 / 0.744 | **0.842 / 0.923** | **0.842 / 0.923** |
| chart questions (4) | 1/4 | 1/4 | 1/4 | 2/4 | 2/4 | 2/4 |
| Recall@5 | 0.649 | 0.819 | 0.819 | 0.828 | **0.873** | **0.873** |
| page accuracy of citations | 0.898 | 0.941 | 0.924 | 0.927 | **0.946** | **0.946** |
| answers that should have been refusals | 4 | 1 | 1 | 1 | 1 | 1 |
| ACL leaks | 0 | 0 | 0 | 0 | 0 | 0 |
| latency p50 / p95 | 1.9 s / 5.7 s | 7.1 s / 23.1 s | 7.0 s / 23.8 s | 7.3 s / 29.9 s | 6.9 s / 18.7 s | 6.9 s / 18.9 s |

Round 4 changed the citation verifier and how the question is read, not the models or the retrieval
(see [EVALUATION.md](EVALUATION.md#round-4-fixing-what-was-still-wrong-25-november-2026)). Round 5
reads charts at indexing time
([EVALUATION.md](EVALUATION.md#round-5-charts-25-november-2026-pod)). Round 6 went through the 23
questions round 5 got wrong and fixed their causes with general rules (whole tables, cover pages,
outlined text, scanned page images for the vision model, the citation verifier, page references, a
reranker pool of 80); it was measured three times with identical answers
([EVALUATION.md](EVALUATION.md#round-6-the-23-remaining-errors-2-december-2026-pod)), and once more on 22
December with neutral prompts, with the same score ([EVALUATION.md](EVALUATION.md#neutral-prompts-measured-again-22-december-2026-pod)). Like every round,
it was tuned on these 125 questions: it is a development-set result.

## Chart reading on the pod

`scripts/runpod/env.runpod.example` sets `FIGURE_READER=ollama`: while a document is indexed, the
same Qwen 3.5 27B (it has the `vision` capability) reads every figure crop and every OCR page once,
and a chart's reading becomes searchable, citable text labelled with the model's name. Documents
uploaded after that are read automatically. An index built before has to be rebuilt:

```bash
cd /workspace/edi && source scripts/runpod/env.sh
python -m scripts.rebuild_index --reparse
```

This re-processes every document from its original file (parsing and OCR included) and resumes after
an interruption. For the 31 real documents it took 58 minutes on the A40. When a parser change affects
only some documents, `--only <version id> ...` re-processes just those (round 6: one document, 3
minutes, the chart readings reused from their cache). Readings are cached per image, model and prompt.

The 25 November runs were made on a pod migrated by RunPod to another machine. A migration copies only
`/workspace`, so `setup.sh` had to be run again to reinstall uv, its Python and Ollama; the models, the code and the indexed corpus on the volume were kept.

On 28 November another migration was still copying the volume when the pod started (the model and the
code had not arrived yet). Everything was then installed on the container disk instead, as described in
[If RunPod migrated the pod](#if-runpod-migrated-the-pod). The container disk is lost when the pod stops.

Repeat run on that pod, current code (`benchmarks/reports/20261128-213443_nogit_real_fastembed_ollama_runpod.json`): 0.763 again (74/97), identical retrieval for all
125 questions, 14 answers worded differently, one unscored question changed; p50 / p95 4.8 s / 17.4 s.

Details, the validation choices and what did not help are in [EVALUATION.md](EVALUATION.md#round-3-a-rented-gpu-runpod-nvidia-a40-48-gb).
The settings used are in `scripts/runpod/env.runpod.example`, and a copy of the pod's `.env` is in
`benchmarks/reports/runpod_validation/` (without the JWT secret).

Setup notes from the first run:
- **Re-indexing:** parsing runs on one core, so re-indexing on the pod is as slow as on the laptop.
  Copying an already indexed `.bench/` or `.data/real_app` from the laptop takes seconds instead.
- **Starting the server:** `pgrep -f uvicorn` inside an SSH command matches the command itself. Start
  the server unconditionally, as shown above.

## 5. Stop

Stop the pod in the console. To also stop paying for storage, delete the pod and its volume; this
deletes the model, environment and data, which `setup.sh` can rebuild.
