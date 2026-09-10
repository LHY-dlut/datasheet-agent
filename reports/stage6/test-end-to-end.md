# Datasheet Agent Online Evaluation

Generated: 2026-09-10T02:31:06.212881+00:00

| Mode | Cases | Evidence hit@5 | Evidence hit@10 | Evidence hit@50 | Chunk coverage@5 | Chunk coverage@10 | Chunk coverage@50 | MRR | nDCG@10 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| hybrid+rerank | 12 | 0.333 | 0.458 | 0.458 | 0.267 | 0.339 | 0.339 | 0.319 | 0.282 |

## Latency

| Stage | Count | P50 ms | P95 ms |
| --- | ---: | ---: | ---: |
| hybrid | 12 | 408.26 | 521.13 |
| hybrid+rerank | 12 | 525.62 | 740.52 |
| answer | 12 | 18087.08 | 71332.79 |

## Failures

- case `45` `answer`: ReadTimeout: ; candidates=[]
