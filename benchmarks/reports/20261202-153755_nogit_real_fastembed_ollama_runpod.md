# Benchmark report - 2026-12-02T15:37:55+00:00

git `None` | dataset `golden_real_v1:67df306366d9` | 125 questions | embedder `fastembed:BAAI/bge-small-en-v1.5` | generator `ollama`

## Configurations (same golden dataset)

| config | recall@1 | recall@5 | recall@10 | mrr | ndcg@10 | exact_source | answer_correct | citation_precision | page_accuracy | abstention_f1 | acl_leaks | latency_p95_ms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| hybrid+cross-encoder | 0.665 | 0.873 | 0.917 | 0.776 | 0.805 | 1.000 | 0.835 | 0.832 | 0.944 | 0.759 | 0 | 18410.460 |
