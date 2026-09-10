# Datasheet Agent Online Evaluation

Generated: 2026-09-10T02:24:01.978875+00:00

| Mode | Cases | Evidence hit@5 | Evidence hit@10 | Evidence hit@50 | Chunk coverage@5 | Chunk coverage@10 | Chunk coverage@50 | MRR | nDCG@10 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| bm25 | 20 | 0.250 | 0.425 | 0.650 | 0.250 | 0.425 | 0.607 | 0.239 | 0.253 |
| vector | 20 | 0.175 | 0.400 | 0.675 | 0.167 | 0.349 | 0.658 | 0.226 | 0.214 |
| hybrid | 20 | 0.250 | 0.400 | 0.875 | 0.217 | 0.367 | 0.844 | 0.237 | 0.222 |

## Latency

| Stage | Count | P50 ms | P95 ms |
| --- | ---: | ---: | ---: |
| bm25 | 20 | 203.45 | 305.07 |
| vector | 20 | 360.47 | 592.26 |
| hybrid | 20 | 456.38 | 670.40 |

## Failures

None
