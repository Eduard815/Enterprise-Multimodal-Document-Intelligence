# Benchmark report - 2026-11-24T19:56:47+00:00

git `None` | dataset `golden_real_v1:67df306366d9` | 125 questions | embedder `fastembed:BAAI/bge-small-en-v1.5` | generator `ollama`

## Configurations (same golden dataset)

| config | recall@1 | recall@5 | recall@10 | mrr | ndcg@10 | exact_source | answer_correct | citation_precision | page_accuracy | abstention_f1 | acl_leaks | latency_p95_ms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| hybrid+cross-encoder | 0.606 | 0.819 | 0.863 | 0.715 | 0.746 | 1.000 | 0.649 | 0.829 | 0.941 | 0.557 | 0 | 23060.210 |
