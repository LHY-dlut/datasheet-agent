# Datasheet Agent Online Evaluation

Generated: 2026-09-10T14:19:26.322933+00:00

| Mode | Cases | Evidence hit@5 | Evidence hit@10 | Evidence hit@50 | Chunk coverage@5 | Chunk coverage@10 | Chunk coverage@50 | MRR | nDCG@10 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| hybrid+rerank | 12 | 0.333 | 0.458 | 0.583 | 0.267 | 0.339 | 0.514 | 0.328 | 0.282 |

## Answer Metrics

Judge: `yjq-minimax-m3-openai`; rubric: `datasheet-answer-judge-v1`

| Metric | Value |
| --- | ---: |
| judge_attempted_cases | 12 |
| evaluated_cases | 12 |
| judge_failed_cases | 0 |
| passed_cases | 4 |
| partial_cases | 0 |
| failed_cases | 8 |
| completion_rate | 1.000 |
| pass_rate | 0.333 |
| response_accuracy | 0.333 |
| semantic_correctness | 0.396 |
| numeric_correctness | 0.464 |
| unit_correctness | 1.000 |
| qualifier_correctness | 0.750 |
| condition_completeness | 0.531 |
| citation_groundedness | 0.375 |

## Latency

| Stage | Count | P50 ms | P95 ms |
| --- | ---: | ---: | ---: |
| hybrid | 12 | 387.49 | 473.32 |
| hybrid+rerank | 12 | 515.33 | 743.62 |
| answer | 12 | 9370.92 | 71823.49 |
| judge | 12 | 7965.25 | 17670.88 |

## Failures

None
