# Datasheet Agent Atomic Online Evaluation

Generated: 2026-09-21T12:45:47.710280+00:00
Candidate limit: 50
Index version: datasheet-agent-chunks-v2@datasheet-agent-chunks-current
Failures: 0

## Experiment

Label: hybrid-80-20
Modes: hybrid
Weights: requested bm25=8.0 / vector=2.0; effective bm25=1.6 / vector=0.4 (applied to hybrid RRF)
BM25 top_k: 50
Vector top_k: 50
kNN num_candidates: 300
RRF window: 60
RRF rank constant: 60
Rerank top_n: 50
Rerank raw-rank weight: 0.4
Elasticsearch index: datasheet-agent-chunks-v2
Elasticsearch index alias: datasheet-agent-chunks-current

## Stages

### hybrid — overall (28 cases)

| Metric | Value |
| --- | ---: |
| Evidence hit@5 | 0.696 |
| Evidence hit@10 | 0.839 |
| Evidence hit@20 | 0.875 |
| Requirement success@5 | 0.679 |
| Requirement success@10 | 0.821 |
| Requirement success@20 | 0.857 |
| Chunk recall@5 | 0.696 |
| Chunk recall@10 | 0.819 |
| Chunk recall@20 | 0.875 |
| MRR | 0.516 |
| nDCG@10 | 0.584 |

| Group | Cases | Evidence hit@5/10/20 | Requirement success@5/10/20 | Chunk recall@5/10/20 | MRR | nDCG@10 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| category:calculation | 7 | 0.571/0.857/0.857 | 0.571/0.857/0.857 | 0.571/0.857/0.857 | 0.408 | 0.515 |
| category:condition_lookup | 14 | 0.857/0.857/0.929 | 0.857/0.857/0.929 | 0.857/0.857/0.929 | 0.573 | 0.634 |
| category:device_type | 4 | 0.375/0.625/0.625 | 0.250/0.500/0.500 | 0.375/0.625/0.625 | 0.365 | 0.406 |
| category:parameter_lookup | 1 | 1.000/1.000/1.000 | 1.000/1.000/1.000 | 1.000/1.000/1.000 | 1.000 | 1.000 |
| category:pinout | 1 | 0.000/1.000/1.000 | 0.000/1.000/1.000 | 0.000/0.429/1.000 | 0.125 | 0.249 |
| category:refusal | 1 | 1.000/1.000/1.000 | 1.000/1.000/1.000 | 1.000/1.000/1.000 | 1.000 | 1.000 |
| format:table | 19 | 0.789/0.895/0.947 | 0.789/0.895/0.947 | 0.789/0.865/0.947 | 0.543 | 0.618 |
| format:text | 9 | 0.500/0.722/0.722 | 0.444/0.667/0.667 | 0.500/0.722/0.722 | 0.461 | 0.512 |
| scope:local | 28 | 0.696/0.839/0.875 | 0.679/0.821/0.857 | 0.696/0.819/0.875 | 0.516 | 0.584 |
| split:test | 0 | 0.000/0.000/0.000 | 0.000/0.000/0.000 | 0.000/0.000/0.000 | 0.000 | 0.000 |
| split:tuning | 28 | 0.696/0.839/0.875 | 0.679/0.821/0.857 | 0.696/0.819/0.875 | 0.516 | 0.584 |

### hybrid+rerank — overall (28 cases)

| Metric | Value |
| --- | ---: |
| Evidence hit@5 | 0.875 |
| Evidence hit@10 | 0.929 |
| Evidence hit@20 | 0.964 |
| Requirement success@5 | 0.857 |
| Requirement success@10 | 0.929 |
| Requirement success@20 | 0.964 |
| Chunk recall@5 | 0.857 |
| Chunk recall@10 | 0.911 |
| Chunk recall@20 | 0.926 |
| MRR | 0.614 |
| nDCG@10 | 0.683 |

| Group | Cases | Evidence hit@5/10/20 | Requirement success@5/10/20 | Chunk recall@5/10/20 | MRR | nDCG@10 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| category:calculation | 7 | 0.857/1.000/1.000 | 0.857/1.000/1.000 | 0.786/0.929/0.929 | 0.449 | 0.557 |
| category:condition_lookup | 14 | 1.000/1.000/1.000 | 1.000/1.000/1.000 | 1.000/1.000/1.000 | 0.788 | 0.839 |
| category:device_type | 4 | 0.625/0.750/0.750 | 0.500/0.750/0.750 | 0.625/0.750/0.750 | 0.362 | 0.464 |
| category:parameter_lookup | 1 | 1.000/1.000/1.000 | 1.000/1.000/1.000 | 1.000/1.000/1.000 | 0.500 | 0.693 |
| category:pinout | 1 | 0.000/0.000/1.000 | 0.000/0.000/1.000 | 0.000/0.000/0.429 | 0.071 | 0.000 |
| category:refusal | 1 | 1.000/1.000/1.000 | 1.000/1.000/1.000 | 1.000/1.000/1.000 | 1.000 | 0.920 |
| format:table | 19 | 0.895/0.947/1.000 | 0.895/0.947/1.000 | 0.895/0.947/0.970 | 0.675 | 0.738 |
| format:text | 9 | 0.833/0.889/0.889 | 0.778/0.889/0.889 | 0.778/0.833/0.833 | 0.485 | 0.566 |
| scope:local | 28 | 0.875/0.929/0.964 | 0.857/0.929/0.964 | 0.857/0.911/0.926 | 0.614 | 0.683 |
| split:test | 0 | 0.000/0.000/0.000 | 0.000/0.000/0.000 | 0.000/0.000/0.000 | 0.000 | 0.000 |
| split:tuning | 28 | 0.875/0.929/0.964 | 0.857/0.929/0.964 | 0.857/0.911/0.926 | 0.614 | 0.683 |

## Per-case rerank changes

| Case | Mode | Classification | Raw success@10 | Rerank success@10 | Raw hit@10 | Rerank hit@10 | Raw first rank | Rerank first rank |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `1:supply_current` | hybrid | unchanged | 1.000 | 1.000 | 1.000 | 1.000 | 1 | 1 |
| `4:quiescent_current` | hybrid | unchanged | 1.000 | 1.000 | 1.000 | 1.000 | 1 | 1 |
| `4:power_fet_rdson` | hybrid | unchanged | 1.000 | 1.000 | 1.000 | 1.000 | 3 | 3 |
| `7:temperature_derating` | hybrid | unchanged | 1.000 | 1.000 | 1.000 | 1.000 | 1 | 1 |
| `8:high_side_rdson` | hybrid | unchanged | 1.000 | 1.000 | 1.000 | 1.000 | 1 | 1 |
| `8:low_side_rdson` | hybrid | improved | 1.000 | 1.000 | 1.000 | 1.000 | 2 | 1 |
| `13:propagation_delay` | hybrid | improved | 0.000 | 1.000 | 0.000 | 1.000 | 24 | 1 |
| `14:device_type` | hybrid | improved | 0.000 | 1.000 | 0.500 | 1.000 | 3 | 4 |
| `16:read_current` | hybrid | regressed | 1.000 | 1.000 | 1.000 | 1.000 | 6 | 7 |
| `16:supply_voltage` | hybrid | improved | 0.000 | 1.000 | 0.000 | 1.000 | 49 | 3 |
| `22:shutdown_current` | hybrid | regressed | 1.000 | 1.000 | 1.000 | 1.000 | 2 | 4 |
| `23:maximum_power_dissipation` | hybrid | improved | 1.000 | 1.000 | 1.000 | 1.000 | 6 | 3 |
| `29:thermal_resistance` | hybrid | regressed | 1.000 | 1.000 | 1.000 | 1.000 | 1 | 2 |
| `30:overvoltage_clamp` | hybrid | unchanged | 1.000 | 1.000 | 1.000 | 1.000 | 1 | 1 |
| `30:maximum_input_voltage` | hybrid | regressed | 1.000 | 1.000 | 1.000 | 1.000 | 2 | 4 |
| `32:pwm_input_resistors` | hybrid | unchanged | 1.000 | 1.000 | 1.000 | 1.000 | 1 | 1 |
| `42:supply_current_5v` | hybrid | improved | 1.000 | 1.000 | 1.000 | 1.000 | 2 | 1 |
| `46:overload_current_limit` | hybrid | unchanged | 1.000 | 1.000 | 1.000 | 1.000 | 2 | 2 |
| `46:fast_trip_threshold` | hybrid | unchanged | 1.000 | 1.000 | 1.000 | 1.000 | 2 | 2 |
| `49:dropout_voltage` | hybrid | improved | 1.000 | 1.000 | 1.000 | 1.000 | 4 | 1 |
| `49:output_noise` | hybrid | improved | 0.000 | 1.000 | 0.000 | 1.000 | 16 | 1 |
| `70:device_type` | hybrid | unchanged | 1.000 | 1.000 | 1.000 | 1.000 | 1 | 1 |
| `70:output_capacitance` | hybrid | unchanged | 0.000 | 0.000 | 0.000 | 0.000 | — | — |
| `76:fuse_material_and_rating` | hybrid | improved | 1.000 | 1.000 | 1.000 | 1.000 | 8 | 5 |
| `33:current_sense_gain` | hybrid | regressed | 1.000 | 1.000 | 1.000 | 1.000 | 2 | 3 |
| `64:reset_io_characteristics` | hybrid | regressed | 1.000 | 0.000 | 1.000 | 0.000 | 8 | 14 |
| `78:fault_flag_delay` | hybrid | regressed | 1.000 | 1.000 | 1.000 | 1.000 | 3 | 5 |
| `78:fault_flag_clear` | hybrid | unchanged | 1.000 | 1.000 | 1.000 | 1.000 | 1 | 1 |

Total comparisons: 28 (improved=9, regressed=7, unchanged=12)
