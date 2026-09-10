# Datasheet Agent Online Evaluation

Generated: 2026-09-10T07:50:00.494425+00:00

| Mode | Cases | Evidence hit@5 | Evidence hit@10 | Evidence hit@50 | Chunk coverage@5 | Chunk coverage@10 | Chunk coverage@50 | MRR | nDCG@10 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| hybrid+rerank | 12 | 0.333 | 0.458 | 0.458 | 0.267 | 0.339 | 0.339 | 0.319 | 0.282 |

## Latency

| Stage | Count | P50 ms | P95 ms |
| --- | ---: | ---: | ---: |
| hybrid | 12 | 400.82 | 712.47 |
| hybrid+rerank | 12 | 642.79 | 967.84 |
| answer | 12 | 20027.31 | 31076.71 |

## Failures

None
