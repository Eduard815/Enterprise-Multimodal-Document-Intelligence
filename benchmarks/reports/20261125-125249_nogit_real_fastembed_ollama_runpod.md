# Benchmark report - 2026-11-25T12:52:49+00:00

git `None` | dataset `golden_real_v1:67df306366d9` | 125 questions | embedder `fastembed:BAAI/bge-small-en-v1.5` | generator `ollama`

## Configurations (same golden dataset)

| config | recall@1 | recall@5 | recall@10 | mrr | ndcg@10 | exact_source | answer_correct | citation_precision | page_accuracy | abstention_f1 | acl_leaks | latency_p95_ms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| hybrid+cross-encoder | 0.606 | 0.819 | 0.863 | 0.715 | 0.746 | 1.000 | 0.742 | 0.805 | 0.924 | 0.647 | 0 | 22330.180 |
