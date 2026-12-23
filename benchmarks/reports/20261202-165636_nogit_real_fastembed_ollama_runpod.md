# Benchmark report - 2026-12-02T16:56:36+00:00

git `None` | dataset `golden_real_v1:67df306366d9` | 125 questions | embedder `fastembed:BAAI/bge-small-en-v1.5` | generator `ollama`

## Configurations (same golden dataset)

| config | recall@1 | recall@5 | recall@10 | mrr | ndcg@10 | exact_source | answer_correct | citation_precision | page_accuracy | abstention_f1 | acl_leaks | latency_p95_ms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| hybrid+cross-encoder | 0.675 | 0.873 | 0.917 | 0.781 | 0.808 | 1.000 | 0.907 | 0.845 | 0.946 | 0.800 | 0 | 18470.790 |
