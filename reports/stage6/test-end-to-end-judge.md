# Datasheet Agent Online Evaluation

Generated: 2026-09-10T13:56:35.257559+00:00

| Mode | Cases | Evidence hit@5 | Evidence hit@10 | Evidence hit@50 | Chunk coverage@5 | Chunk coverage@10 | Chunk coverage@50 | MRR | nDCG@10 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| hybrid+rerank | 12 | 0.333 | 0.458 | 0.583 | 0.267 | 0.339 | 0.514 | 0.328 | 0.282 |

## Answer Metrics

Judge: `yjq-minimax-m3-openai`; rubric: `datasheet-answer-judge-v1`

| Metric | Value |
| --- | ---: |
| judge_attempted_cases | 12 |
| evaluated_cases | 10 |
| judge_failed_cases | 2 |
| passed_cases | 0 |
| partial_cases | 0 |
| failed_cases | 10 |
| completion_rate | 0.833 |
| pass_rate | 0.000 |
| response_accuracy | 0.000 |
| semantic_correctness | 0.000 |
| numeric_correctness | 0.000 |
| unit_correctness | None |
| qualifier_correctness | None |
| condition_completeness | 0.000 |
| citation_groundedness | 0.000 |

## Latency

| Stage | Count | P50 ms | P95 ms |
| --- | ---: | ---: | ---: |
| hybrid | 12 | 399.65 | 507.05 |
| hybrid+rerank | 12 | 556.75 | 676.71 |
| answer | 12 | 8815.12 | 41065.05 |
| judge | 12 | 7115.04 | 29285.77 |

## Failures

- case `12` `judge`: RuntimeError: judge failed after 3 attempt(s): ValidationError; candidates=[]
- case `51` `judge`: RuntimeError: judge failed after 3 attempt(s): ValidationError; candidates=[]
