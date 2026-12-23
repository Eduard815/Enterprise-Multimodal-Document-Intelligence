# Enterprise Multimodal Document Intelligence: documentație completă

Stare la 2 decembrie 2026. Cifrele vin din fișierele din `benchmarks/reports/`; unde ceva nu a fost
măsurat sau rulat, scrie explicit.

## 1. Pe scurt

Platformă RAG pentru documente de firmă, pe principiul „întâi dovada, apoi răspunsul”:

- citește PDF nativ, PDF scanat, DOCX, PPTX, PNG, JPEG și TIFF;
- răspunde cu citare la document, versiune, pagină și regiune;
- verifică fiecare afirmație față de dovada citată și refuză când dovezile lipsesc;
- aplică drepturile de acces și versiunea valabilă **înainte** de căutare;
- compară versiuni și documente și semnalează conflicte;
- rulează numai cu modele găzduite propriu (OCR, embeddings, reranker, Qwen 3.5 prin Ollama).

**Rezultatul principal** (documente reale, GPU închiriat, 22 decembrie): **0.907**
răspunsuri corecte, 88 din 97 de întrebări punctate. Pe test 0.923 (72/78), pe validare 0.842 (16/19).
Este un rezultat pe setul de dezvoltare: aceleași 125 de întrebări au fost folosite pentru a găsi și repara
greșelile (runda 6 a pornit de la cele 23 greșite la 0.763). Detalii și limite în secțiunile 12 și 15.

## 2. Arhitectură

```
Browser (apps/web) ──► API FastAPI (apps/api) ──► PostgreSQL / SQLite   metadate, drepturi, joburi, audit
                          │        │
                          │        ├─► Qdrant / index local              vectori densi + BM25
                          │        ├─► MinIO / S3 / disc                originale, pagini, figuri, model normalizat
                          │        └─► Ollama (Qwen 3.5)                 generare, citirea graficelor
                          └─► coadă (Redis / în proces) ──► worker (apps/worker) ──► pipeline de ingestie
```

Fiecare furnizor se alege din configurare; `packages/runtime/container.py` este singurul loc care știe
implementarea concretă.

| mod | embeddings | reranker | generator | folosit pentru |
|---|---|---|---|---|
| offline | `hash` (determinist, nu e semantic) | lexical | extractiv | teste, fără descărcări |
| semantic | BGE-small (ONNX) | lexical | extractiv | fără LLM |
| laptop | BGE-small | lexical | Qwen 3.5 4B | configurația din `.env.example` |
| GPU închiriat | BGE-small pe GPU | bge-reranker-v2-m3 | Qwen 3.5 27B, citește și graficele | rezultatul principal |

## 3. Structura proiectului

| cale | conținut |
|---|---|
| `apps/api`, `apps/worker`, `apps/web` | API, proces worker, interfață (HTML/JS fără build) |
| `packages/ingestion`, `parsing`, `ocr`, `normalization`, `figures` | încărcare, stări, parsere, OCR, model normalizat, citirea graficelor |
| `packages/chunking`, `embeddings`, `indexing` | fragmentare, vectori, index cu alias |
| `packages/query_intelligence`, `retrieval`, `reranking` | plan de interogare, căutare hibridă, reordonare |
| `packages/evidence`, `generation`, `citations`, `answering` | dovezi și refuz, generatoare, verificator, orchestrare |
| `packages/security`, `storage`, `db`, `observability`, `core`, `runtime` | drepturi, stocare, schemă, metrici, configurare |
| `packages/evaluation`, `benchmarks` | corpusuri, metrici, rulare, rapoarte |
| `scripts`, `infra` | comenzi, Docker, monitorizare |
| `tests` | 168 de teste |

## 4. Modelul de date

PostgreSQL este sursa de adevăr (SQLite în modul local). Migrări cu Alembic.

| grup | tabele |
|---|---|
| identitate | `tenants`, `users`, `roles`, `groups`, `user_roles`, `user_groups` |
| documente | `documents`, `document_versions`, `document_acl`, `pages`, `elements`, `chunks` |
| ingestie | `ingestion_jobs`, `job_events`, `stage_runs`, `embedding_cache` |
| index și experimente | `index_versions`, `experiments`, `experiment_results` |
| interogări | `queries`, `query_evidence`, `feedback`, `audit_events` |

Chei în stocare, generate doar pe server:
`tenants/{tenant}/documents/{document}/versions/{version}/` cu `original/`, `pages/`, `figures/`,
`tables/`, `normalized/document.json`.

## 5. Ingestia

**Încărcare:** autentificare → validare (extensie, tip, semnătură binară, maximum 100 MB) → SHA-256 în
flux → fișier identic în același tenant = versiunea existentă → document, versiune, drepturi și audit
într-o tranzacție → original imuabil în stocare → job `QUEUED` → răspuns 202.

**Stări:** `QUEUED → PARSING → NORMALIZING → CHUNKING → EMBEDDING → INDEXING → READY`; la eroare
`FAILED`, apoi reîncercare sau `DEAD_LETTER`. Fiecare tranziție se salvează, iar reluarea pornește de la
ultima etapă terminată.

| etapă | ce face |
|---|---|
| PARSING | rute: `LOCAL_PARSE` (PDF nativ), `FORMAT_PARSER` (DOCX/PPTX), `OCR_LAYOUT` (scanat), `HYBRID_PARSE` (OCR doar pe paginile care cer). OCR primește și paginile cu sub 80 de caractere și cel puțin 300 de contururi vectoriale (text desenat ca contur). Tabele cu celule, figuri raster, grafice vectoriale |
| NORMALIZING | secțiuni, legende, id-uri, chei finale; opțional citirea graficelor |
| CHUNKING | `fixed`, `recursive`, `structure` (implicit, versiunea 3), `parent_child`; un fragment nu trece peste pagină la `structure`, iar o pagină făcută doar din titluri (o copertă) devine un fragment |
| EMBEDDING | în loturi, cu cache pe conținut și model |
| INDEXING | puncte cu id determinist (upsert), cu tenant, versiune și subiecții cu drept; apoi schimbarea fragmentelor |

**Erori:** tranzitorii → cel mult 3 reîncercări, așteptare exponențială cu jitter (bază 2 s, plafon 60 s);
ieșire de parser invalidă → o reîncercare; permanente → `DEAD_LETTER`. Livrarea dublă nu repetă o etapă.

**Reindexare sigură:** fragmentele noi se pregătesc în stocare și le înlocuiesc pe cele vechi abia după ce
indexul a primit punctele noi; punctele vechi se șterg ultimele. O reindexare eșuată ajunge în
`DEAD_LETTER`, dar versiunea rămâne `READY`, cu fragmentele de dinainte. Doar prima ingestie eșuată
marchează versiunea `FAILED`.

**Grafice:**
- un grup de desene pe 2–90% din pagină, cu umpluturi în cel puțin 2 culori sau cel puțin 8 curbe, în afara
  tabelelor și figurilor, devine figură;
- cu `FIGURE_READER=ollama`, un model cu `vision` citește o dată fiecare figură și fiecare pagină OCR;
- citirea devine textul figurii, marcată `read_by=<model>`; o regiune vectorială care nu e grafic se elimină;
- fără cititor, o figură fără text nu intră în căutare.

## 6. Răspunsul la o întrebare

1. **Plan** (`router.py`): tipuri `semantic_fact`, `exact_lookup`, `filtered`, `table`, `visual`,
   `comparison`, `version`, `multi_document`. Reguli; LLM doar pentru ambigue, cu `QUERY_ROUTER=rules+llm`.
   Paginile numite în întrebare („first / cover / title page”, „page 14”, „page fourteen”) intră în plan.
   Planul nu poate seta tenant sau drepturi.
2. **Autorizare:** baza de date calculează versiunile pe care utilizatorul le poate citi și care sunt
   valabile la dată. O dată explicită (`as_of`) e strictă; una dedusă din text alege doar între versiuni.
3. **Căutare hibridă:** dens (60) + BM25 (60) pe aceleași filtre → fuziune RRF (k=60) → reverificare în
   baza de date → eliminarea duplicatelor (similaritate 0.9) → primii 40 (`FUSION_CANDIDATES`; 80 pe GPU).
   Documentele numite în întrebare se caută și separat și primesc +0.2; paginile numite primesc tot +0.2;
   niciunul nu e filtru.
4. **Reordonare:** lexicală sau cross-encoder, scor 0–1; apoi cel mult 2 fragmente pe pagină în față. Un
   tabel mare e indexat pe grupuri de rânduri; când un grup ajunge în primele rezultate, dovada devine tot
   tabelul (până la 6.000 de caractere), iar celelalte grupuri ies din listă.
5. **Pachet de dovezi:** S1…Sn (implicit 8), cu celulele relevante din tabele.
6. **Refuz înainte de generare:** `no_candidates`, `low_relevance` (<0.20), `required_term_not_grounded`
   (perioadă fiscală sau identificator), `year_not_in_evidence`, `low_coverage` (<0.34),
   `no_table_evidence`, `no_figure_evidence`. Trec peste cele două praguri lexicale: o similaritate densă
   ≥0.64 (doar cu embeddings semantice), un scor ≥0.3 al cross-encoder-ului și un fragment de pe pagina
   numită în întrebare. Un document al cărui titlu numește perioada („FY2022”, „Q2 2023”) o acoperă pe
   toate paginile lui.
7. **Generare:** extractiv sau Qwen, cu ieșire JSON pe schemă. Un model cu `vision` primește figurile la
   întrebările despre grafice și, la orice întrebare, imaginea paginilor scanate din spatele primelor 3
   dovezi (cel mult 2 pagini), pentru aranjarea pe care OCR-ul o pierde. Dacă Ollama nu răspunde, răspunde
   generatorul extractiv și răspunsul o spune.
8. **Verificarea citărilor:** id existent; suport lexical ≥0.6; numerele comparate ca valori; numerele din
   întrebare permise; o valoare calculată trece doar din două numere declarate și confirmate. Cuvintele de
   clasament („highest”) și cele care arată spre document („cover page”) nu se cer în dovadă; formele unui
   cuvânt se compară după rădăcină; „1981-82” numește și anul 1982. O afirmație citită de pe o pagină
   scanată se verifică pe textul OCR al întregii pagini. Marcaje: `lexical`, `computed`, `chart_reading`,
   `visual`. Peste 50% nesusținute → o regenerare strictă → altfel refuz (`citations_unsupported`).
9. **Salvare:** audit, trace cu latența pe etape, cache 120 s (256 de intrări) cu cheie pe tenant,
   utilizator, roluri și grupuri.

## 7. Securitate

- Token JWT HS256, 8 ore, doar cu identitatea; rolurile și grupurile se citesc din bază la fiecare cerere.
- Fără drept explicit nu există acces; `deny` câștigă; drepturile pe versiune le înlocuiesc pe cele pe document.
- Subiecți: `tenant:*`, `role:…`, `group:…`, `user:…`. Cine încarcă își păstrează accesul.
- Dovezile și fișierele trec prin aceeași verificare; linkurile semnate expiră în 300 s.
- În afara `local`/`test`: autentificarea demo e oprită, iar API-ul nu pornește cu secret slab.

| permisiune | cine |
|---|---|
| `query`, `compare`, `feedback`, `document:list`, `document:read`, `benchmark:read` | orice utilizator |
| `document:upload`, `document:reindex` | `editor`, `admin` |
| `audit:read` | `auditor`, `admin` |
| `acl:manage`, `admin:users` | `admin` |

Utilizatori demo: `alice` (admin, security, editor; it), `bob` (viewer; engineering), `fiona` (finance,
editor), `sam` (security, editor; it), `lena` (viewer; legal), `hana` (hr, editor), `audrey` (auditor),
toți `@acme.test`, și `gary@globex.test` (admin, editor, alt tenant).

## 8. API

Antet `Authorization: Bearer <token>`, în afară de `/health`, `/metrics`, autentificarea demo și
`/v1/files/{token}`. Schema interactivă: `/docs`. Interfața: `/ui/`.

| metodă | cale | rol |
|---|---|---|
| GET | `/health` | starea dependențelor (200 sau 503) și furnizorii |
| GET | `/metrics` | metrici Prometheus |
| GET | `/v1/auth/dev-users` | utilizatori demo |
| POST | `/v1/auth/dev-login` | token demo, doar `local`/`test` |
| GET | `/v1/auth/me` | utilizatorul curent |
| POST | `/v1/documents` | încărcare (`file`, `title`, `document_family_id`, `effective_from`, `acl`, `doc_type`) |
| GET | `/v1/documents` | listă (`status`, `q`, `doc_type`) |
| GET | `/v1/documents/{document_id}` | detalii |
| GET | `/v1/documents/{document_id}/versions` | versiuni |
| POST | `/v1/documents/{document_id}/reindex` | reindexare |
| GET | `/v1/jobs/{job_id}` | starea unui job |
| POST | `/v1/query` | întrebare (`question`, `scope`, `as_of`, `top_k` 1–30, `options`, `persist`) |
| POST | `/v1/compare` | comparație de versiuni sau documente |
| GET | `/v1/evidence/{chunk_id}` | dovada, cu linkuri semnate |
| GET | `/v1/files/{token}` | fișier prin link semnat (stocare locală) |
| POST | `/v1/feedback` | evaluare −1…1 |
| POST | `/v1/admin/acl` | schimbă drepturi |
| GET | `/v1/admin/users` | utilizatori |
| PUT | `/v1/admin/users/{user_id}/roles` | roluri |
| GET | `/v1/audit` | jurnal |
| GET | `/v1/benchmarks` | rapoarte |

Erori: 401 token, 403 permisiune, 404 inexistent sau inaccesibil, 409 conflict, 422 document invalid,
503 dependență indisponibilă, 400 restul. Interfața are filele Ask, Library, Compare, Benchmarks, Admin.

## 9. Configurare

Variabile de mediu sau `.env` (model: `.env.example`; pentru GPU: `scripts/runpod/env.runpod.example`).

| variabilă | implicit | rol |
|---|---|---|
| `APP_ENV` | `local` | `local`, `test`, `staging`, `production` |
| `APP_NAME` | `enterprise-document-intelligence` | nume |
| `DATA_DIR` | `.data` | date locale |
| `DATABASE_URL` | gol | gol = SQLite în `DATA_DIR` |
| `DB_ECHO` | `False` | afișează SQL |
| `JWT_SECRET` | valoare de dezvoltare | obligatoriu schimbat în afara `local`/`test` |
| `JWT_TTL_SECONDS` | `28800` | durata tokenului |
| `DEV_LOGIN_ENABLED` | `True` | autentificare demo |
| `STORAGE_BACKEND` | `local` | `local`, `s3` |
| `OBJECT_STORAGE_ENDPOINT` | `http://minio:9000` | adresa S3 |
| `OBJECT_STORAGE_BUCKET` | `documents` | bucket |
| `OBJECT_STORAGE_ACCESS_KEY`, `OBJECT_STORAGE_SECRET_KEY` | gol | credențiale |
| `OBJECT_STORAGE_SECURE` | `False` | TLS |
| `OBJECT_STORAGE_PUBLIC_ENDPOINT` | gol | gazda din linkurile semnate |
| `SIGNED_URL_TTL_SECONDS` | `300` | durata linkurilor |
| `PUBLIC_BASE_URL` | gol | gol = linkuri de descărcare relative, valabile pe orice port; altfel adresa publică |
| `QUEUE_BACKEND` | `inline` | `inline`, `memory`, `redis` |
| `REDIS_URL` | `redis://redis:6379/0` | coadă |
| `MAX_JOB_RETRIES` | `3` | reîncercări |
| `RETRY_BASE_DELAY_SECONDS`, `RETRY_MAX_DELAY_SECONDS` | `2.0`, `60.0` | așteptare |
| `INDEX_BACKEND` | `local` | `local`, `qdrant` |
| `QDRANT_URL`, `QDRANT_API_KEY` | `http://qdrant:6333`, gol | Qdrant |
| `INDEX_ALIAS`, `INDEX_VERSION` | `chunks`, `v1` | alias și versiune |
| `EMBEDDING_PROVIDER` | `hash` | `hash`, `fastembed` |
| `EMBEDDING_MODEL`, `EMBEDDING_DIM` | `BAAI/bge-small-en-v1.5`, `384` | model |
| `EMBEDDING_BATCH_SIZE` | `32` | lot |
| `RERANKER_PROVIDER` | `lexical` | `none`, `lexical`, `cross-encoder` |
| `RERANKER_MODEL` | `Xenova/ms-marco-MiniLM-L-6-v2` | cross-encoder |
| `ONNX_CUDA` | `False` | ONNX pe GPU |
| `OCR_PROVIDER` | `rapidocr` | `none`, `rapidocr`, `fake` |
| `LLM_PROVIDER` | `extractive` | `extractive`, `ollama` |
| `OLLAMA_URL`, `OLLAMA_MODEL` | `http://127.0.0.1:11434`, `qwen3.5:4b` | LLM |
| `OLLAMA_NUM_CTX`, `OLLAMA_THINK` | `8192`, `False` | context, raționament |
| `LLM_TIMEOUT_SECONDS` | `180.0` | limită de timp |
| `QUERY_ROUTER` | `rules` | `rules`, `rules+llm` |
| `MAX_UPLOAD_BYTES` | `104857600` | mărime maximă |
| `CHUNKER` | `structure` | strategia de fragmentare |
| `CHUNK_MAX_TOKENS`, `CHUNK_OVERLAP_TOKENS` | `220`, `40` | mărime, suprapunere |
| `OCR_MIN_CHARS_PER_PAGE` | `80` | sub prag, pagina poate merge la OCR |
| `PIPELINE_VERSION` | `p4` | versiunea pipeline-ului |
| `FIGURE_READER`, `FIGURE_READER_MODEL` | `none`, gol | citirea graficelor |
| `RETRIEVAL_MODE` | `hybrid` | `dense`, `sparse`, `hybrid` |
| `DENSE_K`, `SPARSE_K` | `60`, `60` | candidați |
| `FUSION_CANDIDATES`, `RRF_K` | `40`, `60` | fuziune |
| `NAMED_DOC_BOOST` | `0.2` | preferință pentru documentul numit |
| `TOP_K`, `EVIDENCE_MAX_ITEMS` | `8`, `8` | rezultate, dovezi |
| `QUERY_CACHE_TTL_SECONDS` | `120.0` | 0 oprește cache-ul |
| `ABSTAIN_MIN_RERANK`, `ABSTAIN_MIN_COVERAGE`, `ABSTAIN_MIN_DENSE` | `0.2`, `0.34`, `0.64` | praguri de refuz |
| `CITATION_MAX_UNSUPPORTED_RATE` | `0.5` | prag de respingere |
| `OTEL_EXPORTER_OTLP_ENDPOINT`, `OTEL_SERVICE_NAME` | gol, `edi-api` | trace-uri |
| `LOG_LEVEL` | `INFO` | jurnal |

În Docker, `docker-compose.yml` trimite containerelor setările de mai sus, cu aceleași valori implicite
(excepție: `LLM_PROVIDER=ollama`). Nu se pot schimba de acolo adresele serviciilor și cele din lista
`NOT_IN_COMPOSE` din `tests/unit/test_compose_settings.py`, între care `ONNX_CUDA`: imaginea are ONNX pe
procesor, deci configurația de pe GPU-ul închiriat rulează fără Docker.

Doar pentru Docker Compose: `API_HOST_PORT` (8000), `GRAFANA_HOST_PORT` (3300),
`OLLAMA_URL_FROM_DOCKER`, `OTEL_ENDPOINT_FROM_DOCKER`.

## 10. Instalare și rulare

Cerințe: Python 3.12, `uv`; opțional Ollama și Docker. Pe Windows: `powershell -ExecutionPolicy Bypass -File .\scripts\dev.ps1 <comandă>`
(Windows blochează implicit scripturile locale; ocolirea este valabilă doar pentru acea comandă); în rest
`make <comandă>`. Dacă portul 8000 este ocupat, pornește API-ul direct:
`uv run uvicorn apps.api.main:create_app --factory --port 8001`.

| scop | comandă |
|---|---|
| instalare | `uv sync --frozen --extra ocr --extra ml` |
| date demo, apoi API + interfață (8000) | `seed`, `run` |
| corpus real: descărcare, încărcare, rulare (8003) | `fetch-real`, `seed-real`, `run-real` |
| calitate și teste | `lint`, `typecheck`, `test-fast`, `test` |
| evaluare | `benchmark`, `benchmark-semantic`, `benchmark-real` (refolosește indexul din `.bench`), `load-test`, `calibrate` |

Atenție: `uv remove`/`uv sync` fără `--extra` dezinstalează pachetele pentru OCR și embeddings.

**Docker:**

```bash
docker compose up -d --build
docker compose run --rm api python -m scripts.seed_demo
uv run python -m scripts.smoke_stack --url http://localhost:8000
```

Porturi: API 8000, PostgreSQL 5432, Redis 6379, Qdrant 6333, MinIO 9000/9001. Cu
`--profile observability`: Jaeger 16686, Prometheus 9090, Grafana 3300. Pentru trace-uri în Jaeger:
`OTEL_ENDPOINT_FROM_DOCKER=http://jaeger:4318`.

**GPU închiriat:** pașii sunt în [RUNPOD.md](RUNPOD.md). Scripturi în `scripts/runpod/`: `push.sh`,
`setup.sh`, `env.sh`, `pull_reports.sh`, `pull_index.sh`.

| script | rol |
|---|---|
| `scripts/seed_demo.py` | utilizatori și corpus (`--real` pentru cel real) |
| `scripts/fetch_real_corpus.py` | descarcă și verifică SHA-256 |
| `scripts/rebuild_index.py` | index nou și comutare; `--rechunk`; `--reparse`; `--rollback` |
| `scripts/calibrate_abstention.py` | praguri pe validare |
| `scripts/smoke_stack.py` | verificare HTTP a unui stack pornit |

## 11. Observabilitate

- `/metrics` pe API, portul 9101 pe worker: latență, interogări, refuzuri, citări respinse, tokeni, joburi,
  reîncercări, dead-letter, adâncimea cozii, `edi_acl_postfilter_drops_total` (trebuie să rămână 0).
- Fiecare răspuns are `trace_id` și latența pe etape; export OTLP doar dacă e configurat.
- Jurnal de audit pentru încărcare, interogare, vizualizare, drepturi, roluri, reindexare, acces refuzat.

## 12. Evaluare

| | corpus demo | corpus real |
|---|---|---|
| conținut | 13 fișiere sintetice despre o firmă fictivă (`packages/evaluation/corpus.py`) | 31 de documente publice, verificate cu SHA-256 |
| întrebări | 51 | 125, din care 97 punctate ca răspuns |
| rol | teste și regresie | cifrele principale |

Corpusul real: FinanceBench 8, MMLongBench-Doc 8, FUNSD 7, CUAD 6, NIST 2. Întrebări: 88 scrise de
adnotatorii seturilor (MMLongBench-Doc 35, FinanceBench 32, CUAD 21); 14 pe formulare FUNSD, cu răspunsul
luat din câmpurile adnotate; 15 pe NIST și 8 de drepturi de acces, scrise pentru proiect. Cele 28
nepunctate: 17 fără răspuns și 6 de acces (corect = refuz) și 5 care cer calcule. Împărțire: 31 validare, 94 test.

**Corpus real:**

| configurație | corecte | validare / test | Recall@5 | precizia citărilor | pagină | răspunsuri false | scurgeri | p95 | raport |
|---|---|---|---|---|---|---|---|---|---|
| **GPU: 27B + reranker neural + grafice + runda 6, prompturi neutre** | **0.907** | 16/19, 72/78 | 0.873 | 0.849 | 0.946 | 1 | 0 | 18.9 s | `20261222-160200` |
| GPU, runda 6, prompturile vechi | 0.907 | 16/19, 72/78 | 0.873 | 0.845 | 0.946 | 1 | 0 | 18.5 s | `20261202-173401` |
| GPU, runda 6, prompturile vechi, încă două rulări (aceleași răspunsuri) | 0.907 | 16/19, 72/78 | 0.873 | 0.845 | 0.946 | 1 | 0 | 18.7 s, 18.5 s | `20261202-162225`, `-165636` |
| GPU, runda 6, pașii 1 și 2 | 0.835, 0.897 | 16/19, 65/78 și 71/78 | 0.873 | 0.832, 0.844 | 0.944, 0.945 | 1 | 0 | 18.4 s, 18.5 s | `20261202-153755`, `-160139` |
| GPU: 27B + reranker neural + grafice (runda 5) | 0.763 | 16/19, 58/78 | 0.828 | 0.812 | 0.927 | 1 | 0 | 29.9 s | `20261125-165120` |
| GPU, runda 5, a doua rulare (28 nov.) | 0.763 | 16/19, 58/78 | 0.828 | 0.811 | 0.928 | 1 | 0 | 17.4 s | `20261128-213443` |
| GPU, fără grafice | 0.742 | 16/19, 56/78 | 0.819 | 0.805 | 0.924 | 1 | 0 | 23.8 s | `20261125-131843` |
| GPU, înaintea verificatorului nou | 0.649 | 13/19, 50/78 | 0.819 | 0.829 | 0.941 | 1 | 0 | 23.1 s | `20261124-195647` |
| GPU: 27B + reranker lexical | 0.526 | 9/19, 42/78 | 0.658 | 0.840 | 0.912 | 1 | 0 | 22.0 s | `20261124-185353` |
| laptop: 4B + reranker lexical | 0.567 | 8/19, 47/78 | 0.658 | 0.779 | 0.847 | 5 | 0 | necomparabil | `20261125-125550` |

Rularea principală: 93 de răspunsuri (88 corecte, 2 greșite, 1 care trebuia refuzat, 2 nepunctate); 10
refuzuri greșite (model 6, citări 4); refuzuri corecte 16/17 și 6/6. Pe categorii: versiuni 9/9, acces
2/2, metadate 1/1, identificator 17/17, OCR 16/17, parafrază 27/30, comparații 2/3, tabele 12/14,
grafice 2/4. Runda 6 (cauzele celor 23 de greșeli de la 0.763 și reparațiile lor):
[EVALUATION.md](EVALUATION.md#round-6-the-23-remaining-errors-2-december-2026-pod).

La rularea de pe laptop placa video era ocupată de alt program, deci latența nu descrie sistemul, iar
codul nu avea încă verificarea anului, corecturile de acoperire și citirea graficelor.

**Corpus demo** (hibrid + reranker lexical): Qwen 4B 0.875–0.90 în 5 rulări din 24 noiembrie și 0.875 pe
2 decembrie, cu promptul din runda 6 (`20261202-171809`; câștigă `q_039`, pierde `q_033`), precizia
citărilor 0.974, 0 răspunsuri false; extractiv cu BGE-small 0.875; extractiv cu `hash` 0.825 (ambele
neschimbate de runda 6). Testul de regresie (`hash`, extractiv) trece. O notă dintr-o întrebare demo a fost
reformulată ulterior, deci hash-ul setului din rapoartele demo mai vechi de 2 decembrie diferă de cel actual.

**Încărcare** (8 cereri simultane, 16–17 noiembrie, cache oprit): în proces 67.9 interogări/s (p95 130 ms),
24.3 cu ingestie în paralel (p95 389 ms); pe Docker 13.8/s (p95 729 ms), 8.2 cu încărcări (p95 1370 ms).

Reproducere: `python -m benchmarks.runners.run_benchmark --corpus real --embedder fastembed --llm ollama
--cross-encoder --configs hybrid+cross-encoder --tag runpod --reuse`, cu setările din
`scripts/runpod/env.runpod.example` și un GPU de 48 GB. Istoricul rundelor: [EVALUATION.md](EVALUATION.md).

## 13. Testare și verificări

168 de teste: 121 unitare, 36 de integrare, 9 de securitate, 1 end-to-end, 1 de regresie. Local, 3 sunt
sărite pentru că cer PostgreSQL, Redis și MinIO. ruff rulează pe tot codul; mypy doar pe `packages` (fără migrări) și nu verifică corpul funcțiilor fără tipuri.

Pe 28 noiembrie 2026 (și din nou pe 29, după scoaterea Azure), stack-ul Docker a fost pornit de la zero cu
codul de atunci: smoke test 17/17, testele pe
servicii reale 6/6, trace-uri în Jaeger, API și worker colectate de Prometheus. Tot acolo: o reindexare cu
alt `CHUNKER`; o reindexare cu Qdrant oprit, după care documentul răspunde la fel; un grafic citit de
Qwen 3.5 4B prin `FIGURE_READER=ollama`. Verificările pe Docker au găsit și reparat: pornirea simultană a
API-ului și worker-ului pe un Qdrant gol și exportul trace-urilor (27 noiembrie). Recitirea codului a găsit:
setări ignorate în Docker și reindexarea eșuată care ascundea documentul (28 noiembrie).

Pe 3 decembrie, după runda 6, stack-ul a fost construit și pornit din nou de la zero, cu codul de atunci
(de atunci s-au schimbat prompturile și cheia de cache a citirilor de grafice; proiect
Compose separat, pe alte porturi): 9 servicii pornite și migrarea încheiată normal, smoke test 17/17 cu răspunsurile date de
`qwen3.5:4b`, testele pe servicii reale 6/6, trace-uri în Jaeger de la API și worker, ambele ținte
Prometheus active.

## 14. Livrare

Proiectul rulează local și în Docker Compose; nu are pipeline CI și nici instalare în cloud.

| element | stare |
|---|---|
| imagine Docker unică pentru API și worker, Compose | rulat |

## 15. Limite

- **Nu există un set de test neatins.** Eșecurile din validare și din test au fost citite la reparații;
  runda 6 a pornit de la cele 23 de greșeli ale rulării de 0.763, iar toate cele 14 câștiguri sunt pe
  test. 0.907 descrie sistemul pe aceste documente după reparații, nu pe întrebări noi. Un set neatins
  ar putea veni din cele 77 de întrebări adnotate de MMLongBench-Doc (71) și FinanceBench (6) pe aceleași
  documente, nefolosite.
- **Prompturile din 2 decembrie citau documentele de evaluare.** Un exemplu era chiar răspunsul la `r_104`,
  altele țineau de `r_114` și `r_096`, notate oricum ca greșite. Pe 21 decembrie au primit formulări neutre și un
  test care le păzește, iar pe 22 decembrie corpusul a fost remăsurat o singură dată: tot 0.907, cu aceleași 88 de
  întrebări corecte (și `r_104`) și aceleași 9 greșite. Unele citiri de grafice sunt mai slabe cu promptul nou.
- Cele trei rulări din 2 decembrie au dat aceeași căutare și aceleași răspunsuri la toate cele 125 de
  întrebări; cea din 22 decembrie formulează altfel 20 de răspunsuri, cu același punctaj. Rundele anterioare (25 și 28 noiembrie,
  poduri diferite) au dat și ele același rezultat punctat. Patru rulări nu sunt o estimare a variației.
- Validarea are 19 întrebări punctate, graficele 4.
- Runda 6 crește latența mediană de la 4,8 s la 6,9 s (imaginile paginilor scanate, mai multe răspunsuri).
- O reparsare care eșuează după `NORMALIZING` păstrează fragmentele vechi, dar modelul normalizat, paginile
  și decupajele de figuri sunt deja cele noi, până la reluarea jobului.
- Citirile de grafice sunt transcrieri ale modelului, verificate ca text, nu față de pixeli. Doar indexul de
  evaluare le are, nu și datele interfeței (care au fost refragmentate în runda 6, fără citirea graficelor).
- Două întrebări despre grafice sunt punctate greșit deși răspunsul urmează graficul (`r_096`, după citirea
  noastră a imaginii; `r_114`, din cauza formatului). Etichetele și evaluatorul nu au fost schimbate.
- Verificatorul controlează cuvinte și numere, nu raționamentul: o concluzie greșită din cifre corecte trece.
- Tabelele scanate se citesc ca text. Corpusul real nu are DOCX sau PPTX.
- Regulile de întrebare sunt pentru engleză.

## 16. Alte documente

[README](../README.md) · [arhitectură](ARCHITECTURE.md) ·
[căutare](RETRIEVAL_DESIGN.md) · [securitate](SECURITY.md) · [defecte](FAILURE_MODES.md) ·
[evaluare](EVALUATION.md) · [seturi de date](DATASETS.md) · [GPU](RUNPOD.md) ·
[depanare](TROUBLESHOOTING.md) · decizii în `docs/adr/`
