# Datasheet Agent Online Evaluation

Generated: 2026-09-10T02:24:48.126808+00:00

| Mode | Cases | Evidence hit@5 | Evidence hit@10 | Evidence hit@50 | Chunk coverage@5 | Chunk coverage@10 | Chunk coverage@50 | MRR | nDCG@10 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| bm25+rerank | 20 | 0.425 | 0.450 | 0.450 | 0.425 | 0.450 | 0.450 | 0.331 | 0.321 |
| vector+rerank | 20 | 0.450 | 0.475 | 0.475 | 0.450 | 0.475 | 0.475 | 0.356 | 0.347 |
| hybrid+rerank | 20 | 0.500 | 0.575 | 0.575 | 0.500 | 0.575 | 0.575 | 0.380 | 0.389 |

## Latency

| Stage | Count | P50 ms | P95 ms |
| --- | ---: | ---: | ---: |
| bm25 | 20 | 113.19 | 225.43 |
| bm25+rerank | 20 | 319.48 | 596.57 |
| vector | 20 | 243.05 | 376.25 |
| vector+rerank | 20 | 516.08 | 824.59 |
| hybrid | 20 | 383.62 | 605.57 |
| hybrid+rerank | 20 | 668.93 | 1080.67 |

## Failures

None
