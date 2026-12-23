# Benchmark report - 2026-11-28T21:34:43+00:00

git `None` | dataset `golden_real_v1:67df306366d9` | 125 questions | embedder `fastembed:BAAI/bge-small-en-v1.5` | generator `ollama`

## Configurations (same golden dataset)

| config | recall@1 | recall@5 | recall@10 | mrr | ndcg@10 | exact_source | answer_correct | citation_precision | page_accuracy | abstention_f1 | acl_leaks | latency_p95_ms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| hybrid+cross-encoder | 0.616 | 0.828 | 0.873 | 0.725 | 0.756 | 1.000 | 0.763 | 0.811 | 0.928 | 0.688 | 0 | 17448.080 |
