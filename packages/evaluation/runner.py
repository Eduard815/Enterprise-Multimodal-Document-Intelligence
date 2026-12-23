"""Benchmark runner.

Builds an isolated environment (own DB / storage / index), ingests the demo corpus through
the real pipeline, then evaluates several retrieval configurations on the SAME golden
dataset. Results are saved as a report artifact with git SHA + configuration and as
experiment rows in the database.
"""

from __future__ import annotations

import json
import subprocess
import time
import uuid
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select

from packages.answering.schemas import QueryOptions, QueryRequest, QueryScope
from packages.core.config import REPO_ROOT, Settings
from packages.db.models import Experiment, ExperimentResult
from packages.evaluation import metrics as M
from packages.evaluation.dataset import GoldenQuestion, dataset_version, load
from packages.runtime.container import Container
from packages.security.auth import load_user_context

DATASET = REPO_ROOT / "benchmarks" / "datasets" / "golden_v1.jsonl"
REAL_DATASET = REPO_ROOT / "benchmarks" / "datasets" / "golden_real_v1.jsonl"
DATASETS = {"demo": DATASET, "real": REAL_DATASET}
REPORTS = REPO_ROOT / "benchmarks" / "reports"


@dataclass
class BenchConfig:
    name: str
    retrieval_mode: str = "hybrid"
    rerank: bool = True
    chunker: str = "structure"
    reranker: str = "lexical"  # lexical | cross-encoder

    def label(self) -> str:
        return self.name


DEFAULT_CONFIGS = [
    BenchConfig("dense", "dense", False),
    BenchConfig("sparse", "sparse", False),
    BenchConfig("hybrid", "hybrid", False),
    BenchConfig("hybrid+rerank", "hybrid", True),
    BenchConfig("fixed-chunks hybrid+rerank", "hybrid", True, chunker="fixed"),
    BenchConfig("parent-child hybrid+rerank", "hybrid", True, chunker="parent_child"),
]
DEFAULT_CONFIG_NAME = "hybrid+rerank"


@dataclass
class Env:
    c: Container
    seed_map: dict
    key_by_version: dict[str, str] = field(default_factory=dict)
    tenant_by_key: dict[str, str] = field(default_factory=dict)


def git_sha() -> str | None:
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"], cwd=REPO_ROOT, text=True, stderr=subprocess.DEVNULL
        ).strip()
    except Exception:
        return None


def _model_suffix(embedder: str) -> str:
    """A separate benchmark environment per embedding model (EMBEDDING_MODEL), so indexes built
    with different models never mix; the default model keeps the historical directory name."""
    if embedder != "fastembed":
        return ""
    model = Settings().embedding_model
    if model == Settings.model_fields["embedding_model"].default:
        return ""
    return "-" + model.split("/")[-1].lower()


def prepare_env(
    root: Path,
    *,
    embedder: Any = "hash",
    ocr: Any = "rapidocr",
    reuse: bool = False,
    llm: Any = "extractive",
    corpus_name: str = "demo",
) -> Env:
    """corpus_name: "demo" = the generated corpus (exact, synthetic ground truth);
    "real" = public documents downloaded from their sources (see real_corpus.py)."""
    from packages.evaluation.seed import seed_all

    if corpus_name == "real":
        from packages.evaluation.real_corpus import build

        corpus = root / "real_corpus"
        build(corpus)  # idempotent: verifies hashes, downloads only what is missing
        data = root / f"data-real-{embedder}{_model_suffix(embedder)}"
    else:
        from packages.evaluation.corpus import generate

        corpus = root / "corpus"
        if not (corpus / "manifest.json").exists():
            generate(corpus)
        data = root / f"data-{embedder}{_model_suffix(embedder)}"
    map_path = data / "seed_map.json"
    settings = Settings(
        app_env="test",
        data_dir=data,
        queue_backend="inline",
        embedding_provider=embedder,
        ocr_provider=ocr,
        database_url="",
        index_backend="local",
        storage_backend="local",
        llm_provider=llm,
    )
    if reuse and map_path.exists():
        c = Container(settings)
        seed_map = json.loads(map_path.read_text())
    else:
        import shutil

        shutil.rmtree(data, ignore_errors=True)
        c = Container(settings)
        c.db.create_all()
        c.init_infra()
        seed_map = seed_all(c, corpus, map_path)
    env = Env(c=c, seed_map=seed_map)
    for key, info in seed_map["documents"].items():
        env.key_by_version[info["version_id"]] = key
        env.tenant_by_key[key] = info["tenant"]
    return env


def rechunk_all(env: Env, chunker: Any) -> None:
    """Regenerate chunks from the persisted normalized model (no OCR) with another chunker, or
    with a newer version of the same chunker."""
    from packages.chunking.strategies import get_chunker
    from packages.db.models import Chunk as ChunkRow
    from packages.indexing.reindex import rechunk_all_versions

    c = env.c
    impl = get_chunker(chunker)
    with c.db.session_scope() as s:
        row = s.scalars(select(ChunkRow.chunker_version).limit(1)).first()
    c.settings.chunker = chunker
    if row == f"{impl.name}:{impl.version}":  # what is actually indexed, not what settings say
        return
    rechunk_all_versions(c, reason=f"benchmark rechunk -> {chunker}")
    c.query_service.cache.clear()


def _user(env: Env, email: str):
    u = env.seed_map["users"][email]
    with env.c.db.session_scope() as s:
        return load_user_context(s, uuid.UUID(u["user_id"]), uuid.UUID(u["tenant_id"]))


def evaluate_question(env: Env, q: GoldenQuestion, cfg: BenchConfig) -> dict:
    user = _user(env, q.user)
    scope = QueryScope()
    if q.scope_docs:
        scope.document_ids = [env.seed_map["documents"][k]["document_id"] for k in q.scope_docs]
    req = QueryRequest(
        question=q.question,
        as_of=q.as_of,
        top_k=max(10, env.c.settings.evidence_max_items),
        scope=scope,
        persist=False,
        options=QueryOptions(retrieval_mode=cfg.retrieval_mode, rerank=cfg.rerank),
    )
    t0 = time.perf_counter()
    resp = env.c.query_service.query(user, req)
    latency = (time.perf_counter() - t0) * 1000
    ranking = resp.retrieval_debug.get("ranking", [])
    units = M.dedupe_units([f"{env.key_by_version.get(r['version_id'], '?')}#p{r['page']}" for r in ranking])
    ranked_keys = [env.key_by_version.get(r["version_id"], "?") for r in ranking]
    rel = q.relevant_units()
    rec: dict = {
        "id": q.id,
        "slice": q.slice,
        "split": q.split,
        "abstained": resp.abstained,
        "abstain_reason": resp.abstain_reason,
        "latency_ms": round(latency, 2),
        "query_type": resp.query_plan.get("query_type"),
        "answer": resp.answer[:500],
    }
    # --- security: leakage is measured on the full candidate list, not just citations
    user_tenant = env.seed_map["users"][q.user]["tenant_id"]
    leaked = [
        k for k in ranked_keys if k in q.forbidden_docs or _tenant_id(env, k) not in (None, user_tenant)
    ]
    rec["acl_leaks"] = len(leaked)
    rec["leaked_docs"] = sorted(set(leaked))
    if rel:
        rec.update(
            {
                "recall@1": M.recall_at_k(units, rel, 1),
                "recall@5": M.recall_at_k(units, rel, 5),
                "recall@10": M.recall_at_k(units, rel, 10),
                "mrr": M.mrr(units, rel),
                "ndcg@10": M.ndcg_at_k(units, rel, 10),
                "exact_source": 1.0 if ranked_keys and ranked_keys[0] in q.relevant_docs() else 0.0,
            }
        )
        els = q.relevant_elements()
        if els:
            got = {
                f"{env.key_by_version.get(r['version_id'], '?')}#{e}"
                for r in ranking[:5]
                for e in r.get("element_ids", [])
            }
            rec["element_hit@5"] = 1.0 if got & els else 0.0
    # --- answer level
    if q.must_abstain is not None:
        rec["should_abstain"] = q.must_abstain
    if not q.must_abstain and q.answer_keywords:
        rec["answer_correct"] = (not resp.abstained) and all(
            M.keyword_hit(resp.answer, k) for k in q.answer_keywords
        )
    if not resp.abstained and resp.evidence:
        cited = [(env.key_by_version.get(e.version_id, "?"), e.page) for e in resp.evidence]
        cited_units = {f"{k}#p{p}" for k, p in cited}
        if rel:
            rec["citation_precision"] = len([u for u in cited_units if u in rel]) / len(cited_units)
            rec["citation_recall"] = len({k for k, _ in cited} & q.relevant_docs()) / len(q.relevant_docs())
            rec["page_accuracy"] = 1.0 if cited_units & rel else 0.0
        claims = resp.citation_report.get("claims", [])
        if claims:
            rec["supported_claim_rate"] = sum(1 for c in claims if c["supported"]) / len(claims)
    # why the verifier rejected claims (also when the whole answer was rejected): error analysis
    checked = resp.citation_report.get("claims") or []
    if checked:
        rec["claims"] = [
            {
                "text": c["text"][:240],
                "evidence_ids": c.get("evidence_ids", []),
                "supported": c["supported"],
                "reason": c.get("reason"),
                "score": c.get("support_score"),
            }
            for c in checked
        ]
        if q.slice == "table" and q.answer_keywords:
            vals = [
                str(cell.get("value", "")) for e in resp.evidence for cell in (e.locator.get("cells") or [])
            ]
            rec["table_cell_correct"] = any(M.keyword_hit(v, q.answer_keywords[0]) for v in vals)
    if q.expect_conflict:
        rec["conflict_detected"] = bool(
            resp.comparison and resp.comparison.get("status") == "potential_conflict"
        )
    return rec


def _tenant_id(env: Env, key: str) -> str | None:
    info = env.seed_map["documents"].get(key)
    if not info:
        return None
    # documents carry the tenant name; map it to the tenant id through any user of that tenant
    for email, u in env.seed_map["users"].items():
        if email.endswith(f"@{info['tenant']}.test"):
            return u["tenant_id"]
    return None


def aggregate(records: list[dict]) -> dict:
    def agg(rs: list[dict]) -> dict:
        out: dict = {"n": len(rs)}
        for m in (
            "recall@1",
            "recall@5",
            "recall@10",
            "mrr",
            "ndcg@10",
            "exact_source",
            "element_hit@5",
            "citation_precision",
            "citation_recall",
            "page_accuracy",
            "supported_claim_rate",
        ):
            vals = [r[m] for r in rs if m in r]
            if vals:
                out[m] = round(M.mean(vals), 4)
        for m in ("answer_correct", "table_cell_correct", "conflict_detected"):
            vals = [1.0 if r[m] else 0.0 for r in rs if m in r]
            if vals:
                out[m] = round(M.mean(vals), 4)
        ab = [r for r in rs if "should_abstain" in r]
        if ab:
            tp = sum(1 for r in ab if r["should_abstain"] and r["abstained"])
            fp = sum(1 for r in ab if not r["should_abstain"] and r["abstained"])
            fn = sum(1 for r in ab if r["should_abstain"] and not r["abstained"])
            p, rcl, f = M.precision_recall_f1(tp, fp, fn)
            out.update(
                {
                    "abstention_precision": round(p, 4),
                    "abstention_recall": round(rcl, 4),
                    "abstention_f1": round(f, 4),
                    "false_answers": fn,
                    "false_abstentions": fp,
                }
            )
        out["acl_leaks"] = sum(r["acl_leaks"] for r in rs)
        lat = [r["latency_ms"] for r in rs]
        out["latency_p50_ms"] = round(M.percentile(lat, 50), 2)
        out["latency_p95_ms"] = round(M.percentile(lat, 95), 2)
        return out

    slices = sorted({r["slice"] for r in records})
    return {
        "overall": agg(records),
        "slices": {s: agg([r for r in records if r["slice"] == s]) for s in slices},
    }


def run_config(env: Env, questions: list[GoldenQuestion], cfg: BenchConfig) -> dict:
    rechunk_all(env, cfg.chunker)
    if cfg.reranker == "cross-encoder":
        from packages.reranking.rerankers import CrossEncoderReranker

        env.c.__dict__["reranker"] = CrossEncoderReranker(
            env.c.settings.reranker_model, cuda=env.c.settings.onnx_cuda
        )
    else:
        from packages.reranking.rerankers import LexicalReranker

        env.c.__dict__["reranker"] = LexicalReranker()
    env.c.query_service.cache.clear()
    records = [evaluate_question(env, q, cfg) for q in questions]
    return {"config": asdict(cfg), "metrics": aggregate(records), "records": records}


def record_experiment(
    env: Env, name: str, config: dict, metrics: dict, dataset: str, report_path: str | None
) -> None:
    with env.c.db.session_scope() as s:
        exp = Experiment(
            name=name, config_json=config, git_sha=git_sha(), dataset_version=dataset, report_path=report_path
        )
        s.add(exp)
        s.flush()
        for slice_name, vals in [("all", metrics["overall"]), *metrics["slices"].items()]:
            for k, v in vals.items():
                if isinstance(v, (int, float)):
                    s.add(
                        ExperimentResult(
                            experiment_id=exp.id, metric_name=k, metric_value=float(v), slice_name=slice_name
                        )
                    )


def report_suffix(corpus_name: str, embedder: str, llm: str, tag: str = "") -> str:
    """'fastembed', 'fastembed_ollama', 'real_fastembed_ollama', 'real_fastembed_ollama_runpod', ...
    (report and baseline names; `tag` keeps runs on other hardware or models apart)."""
    base = embedder if llm == "extractive" else f"{embedder}_{llm}"
    base = base if corpus_name == "demo" else f"{corpus_name}_{base}"
    return f"{base}_{tag}" if tag else base


def run_benchmark(
    root: Path,
    configs: list[BenchConfig] | None = None,
    *,
    embedder: str = "hash",
    llm: str = "extractive",
    dataset_path: Path | None = None,
    split: str | None = None,
    save: bool = True,
    reuse: bool = False,
    corpus_name: str = "demo",
    tag: str = "",
) -> dict:
    configs = configs or DEFAULT_CONFIGS
    dataset_path = dataset_path or DATASETS[corpus_name]
    questions = [q for q in load(dataset_path) if split is None or q.split == split]
    t0 = time.perf_counter()
    env = prepare_env(root, embedder=embedder, reuse=reuse, llm=llm, corpus_name=corpus_name)
    ingest_s = time.perf_counter() - t0
    results = [run_config(env, questions, cfg) for cfg in configs]
    env.c.settings.chunker = "structure"
    ds = dataset_version(dataset_path)
    report = {
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "git_sha": git_sha(),
        "dataset_version": ds,
        "questions": len(questions),
        "split": split or "all",
        "environment": {
            "corpus": corpus_name,
            "embedder": env.c.embedder.model_version,
            "reranker_default": "lexical",
            "generator": env.c.generator.name,
            "llm_model": env.c.settings.ollama_model if env.c.generator.name == "ollama" else None,
            "evidence_max_items": env.c.settings.evidence_max_items,
            "pipeline_version": env.c.settings.pipeline_version,
            "figure_reader": env.c.settings.figure_reader
            + (f":{env.c.figure_reader.model}" if env.c.figure_reader is not None else ""),
            "ocr": env.c.settings.ocr_provider,
            "index": env.c.settings.index_backend,
            "ingest_seconds": round(ingest_s, 1),
            "documents": len(env.seed_map["documents"]),
        },
        "summary": {r["config"]["name"]: r["metrics"]["overall"] for r in results},
        "results": results,
    }
    if save:
        REPORTS.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
        suffix = report_suffix(corpus_name, embedder, llm, tag)
        base = REPORTS / f"{stamp}_{report['git_sha'] or 'nogit'}_{suffix}"
        base.with_suffix(".json").write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
        base.with_suffix(".md").write_text(to_markdown(report), encoding="utf-8")
        report["report_path"] = str(base.with_suffix(".json"))
        for r in results:
            record_experiment(
                env,
                r["config"]["name"],
                {**r["config"], "embedder": embedder},
                r["metrics"],
                ds,
                str(report["report_path"]),
            )
    return report


SUMMARY_COLS = [
    "recall@1",
    "recall@5",
    "recall@10",
    "mrr",
    "ndcg@10",
    "exact_source",
    "answer_correct",
    "citation_precision",
    "page_accuracy",
    "abstention_f1",
    "acl_leaks",
    "latency_p95_ms",
]
SLICE_COLS = ["recall@5", "mrr", "answer_correct", "page_accuracy", "abstention_recall", "acl_leaks"]


def to_markdown(report: dict) -> str:
    lines = [
        f"# Benchmark report - {report['created_at']}",
        "",
        f"git `{report['git_sha']}` | dataset `{report['dataset_version']}` | {report['questions']} questions | "
        f"embedder `{report['environment']['embedder']}` | generator `{report['environment']['generator']}`",
        "",
        "## Configurations (same golden dataset)",
        "",
        "| config | " + " | ".join(SUMMARY_COLS) + " |",
        "|---" * (len(SUMMARY_COLS) + 1) + "|",
    ]
    for name, m in report["summary"].items():
        lines.append(f"| {name} | " + " | ".join(_fmt(m.get(c)) for c in SUMMARY_COLS) + " |")
    for r in report["results"]:
        if r["config"]["name"] != DEFAULT_CONFIG_NAME:
            continue
        lines += [
            "",
            f"## Per-slice results ({r['config']['name']})",
            "",
            "| slice | n | " + " | ".join(SLICE_COLS) + " |",
            "|---" * (len(SLICE_COLS) + 2) + "|",
        ]
        for s, m in r["metrics"]["slices"].items():
            lines.append(f"| {s} | {m['n']} | " + " | ".join(_fmt(m.get(c)) for c in SLICE_COLS) + " |")
        misses = [
            x
            for x in r["records"]
            if x.get("answer_correct") is False or (x.get("should_abstain") and not x["abstained"])
        ]
        if misses:
            lines += ["", "### Failures (for error analysis)", ""]
            for x in misses:
                lines.append(
                    f"- `{x['id']}` [{x['slice']}] abstained={x['abstained']} ({x['abstain_reason']}): {x['answer'][:160]}"
                )
    return "\n".join(lines) + "\n"


def _fmt(v) -> str:
    if v is None:
        return "-"
    if isinstance(v, float):
        return f"{v:.3f}"
    return str(v)
