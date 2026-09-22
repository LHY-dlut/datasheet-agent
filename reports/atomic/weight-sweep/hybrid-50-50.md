# Datasheet Agent Atomic Online Evaluation

Generated: 2026-09-21T12:44:59.455010+00:00
Candidate limit: 50
Index version: datasheet-agent-chunks-v2@datasheet-agent-chunks-current
Failures: 0

## Experiment

Label: hybrid-50-50
Modes: hybrid
Weights: requested bm25=1.0 / vector=1.0; effective bm25=1.0 / vector=1.0 (applied to hybrid RRF)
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
| Evidence hit@5 | 0.750 |
| Evidence hit@10 | 0.839 |
| Evidence hit@20 | 0.946 |
| Requirement success@5 | 0.750 |
| Requirement success@10 | 0.821 |
| Requirement success@20 | 0.929 |
| Chunk recall@5 | 0.750 |
| Chunk recall@10 | 0.814 |
| Chunk recall@20 | 0.923 |
| MRR | 0.472 |
| nDCG@10 | 0.549 |

| Group | Cases | Evidence hit@5/10/20 | Requirement success@5/10/20 | Chunk recall@5/10/20 | MRR | nDCG@10 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| category:calculation | 7 | 0.857/0.857/1.000 | 0.857/0.857/1.000 | 0.857/0.857/0.929 | 0.488 | 0.574 |
| category:condition_lookup | 14 | 0.786/0.857/1.000 | 0.786/0.857/1.000 | 0.786/0.857/1.000 | 0.440 | 0.534 |
| category:device_type | 4 | 0.500/0.625/0.625 | 0.500/0.500/0.500 | 0.500/0.625/0.625 | 0.381 | 0.430 |
| category:parameter_lookup | 1 | 1.000/1.000/1.000 | 1.000/1.000/1.000 | 1.000/1.000/1.000 | 1.000 | 1.000 |
| category:pinout | 1 | 0.000/1.000/1.000 | 0.000/1.000/1.000 | 0.000/0.286/0.857 | 0.125 | 0.166 |
| category:refusal | 1 | 1.000/1.000/1.000 | 1.000/1.000/1.000 | 1.000/1.000/1.000 | 1.000 | 1.000 |
| format:table | 19 | 0.789/0.895/1.000 | 0.789/0.895/1.000 | 0.789/0.857/0.992 | 0.484 | 0.571 |
| format:text | 9 | 0.667/0.722/0.833 | 0.667/0.667/0.778 | 0.667/0.722/0.778 | 0.447 | 0.504 |
| scope:local | 28 | 0.750/0.839/0.946 | 0.750/0.821/0.929 | 0.750/0.814/0.923 | 0.472 | 0.549 |
| split:test | 0 | 0.000/0.000/0.000 | 0.000/0.000/0.000 | 0.000/0.000/0.000 | 0.000 | 0.000 |
| split:tuning | 28 | 0.750/0.839/0.946 | 0.750/0.821/0.929 | 0.750/0.814/0.923 | 0.472 | 0.549 |

### hybrid+rerank — overall (28 cases)

| Metric | Value |
| --- | ---: |
| Evidence hit@5 | 0.804 |
| Evidence hit@10 | 0.964 |
| Evidence hit@20 | 1.000 |
| Requirement success@5 | 0.786 |
| Requirement success@10 | 0.964 |
| Requirement success@20 | 1.000 |
| Chunk recall@5 | 0.786 |
| Chunk recall@10 | 0.923 |
| Chunk recall@20 | 0.957 |
| MRR | 0.573 |
| nDCG@10 | 0.651 |

| Group | Cases | Evidence hit@5/10/20 | Requirement success@5/10/20 | Chunk recall@5/10/20 | MRR | nDCG@10 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| category:calculation | 7 | 1.000/1.000/1.000 | 1.000/1.000/1.000 | 0.929/0.929/0.929 | 0.457 | 0.565 |
| category:condition_lookup | 14 | 0.786/1.000/1.000 | 0.786/1.000/1.000 | 0.786/1.000/1.000 | 0.689 | 0.757 |
| category:device_type | 4 | 0.625/1.000/1.000 | 0.500/1.000/1.000 | 0.625/0.833/1.000 | 0.411 | 0.516 |
| category:parameter_lookup | 1 | 1.000/1.000/1.000 | 1.000/1.000/1.000 | 1.000/1.000/1.000 | 0.500 | 0.693 |
| category:pinout | 1 | 0.000/0.000/1.000 | 0.000/0.000/1.000 | 0.000/0.000/0.286 | 0.053 | 0.000 |
| category:refusal | 1 | 1.000/1.000/1.000 | 1.000/1.000/1.000 | 1.000/1.000/1.000 | 1.000 | 0.920 |
| format:table | 19 | 0.842/0.947/1.000 | 0.842/0.947/1.000 | 0.842/0.947/0.962 | 0.609 | 0.684 |
| format:text | 9 | 0.722/1.000/1.000 | 0.667/1.000/1.000 | 0.667/0.870/0.944 | 0.498 | 0.581 |
| scope:local | 28 | 0.804/0.964/1.000 | 0.786/0.964/1.000 | 0.786/0.923/0.957 | 0.573 | 0.651 |
| split:test | 0 | 0.000/0.000/0.000 | 0.000/0.000/0.000 | 0.000/0.000/0.000 | 0.000 | 0.000 |
| split:tuning | 28 | 0.804/0.964/1.000 | 0.786/0.964/1.000 | 0.786/0.923/0.957 | 0.573 | 0.651 |

## Per-case rerank changes

| Case | Mode | Classification | Raw success@10 | Rerank success@10 | Raw hit@10 | Rerank hit@10 | Raw first rank | Rerank first rank |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `1:supply_current` | hybrid | improved | 1.000 | 1.000 | 1.000 | 1.000 | 2 | 1 |
| `4:quiescent_current` | hybrid | regressed | 1.000 | 1.000 | 1.000 | 1.000 | 2 | 3 |
| `4:power_fet_rdson` | hybrid | improved | 1.000 | 1.000 | 1.000 | 1.000 | 5 | 2 |
| `7:temperature_derating` | hybrid | unchanged | 1.000 | 1.000 | 1.000 | 1.000 | 1 | 1 |
| `8:high_side_rdson` | hybrid | unchanged | 1.000 | 1.000 | 1.000 | 1.000 | 1 | 1 |
| `8:low_side_rdson` | hybrid | improved | 1.000 | 1.000 | 1.000 | 1.000 | 2 | 1 |
| `13:propagation_delay` | hybrid | improved | 0.000 | 1.000 | 0.000 | 1.000 | 12 | 3 |
| `14:device_type` | hybrid | improved | 0.000 | 1.000 | 0.500 | 1.000 | 6 | 5 |
| `16:read_current` | hybrid | regressed | 1.000 | 1.000 | 1.000 | 1.000 | 2 | 3 |
| `16:supply_voltage` | hybrid | improved | 0.000 | 1.000 | 0.000 | 1.000 | 19 | 3 |
| `22:shutdown_current` | hybrid | regressed | 1.000 | 1.000 | 1.000 | 1.000 | 3 | 6 |
| `23:maximum_power_dissipation` | hybrid | improved | 1.000 | 1.000 | 1.000 | 1.000 | 5 | 3 |
| `29:thermal_resistance` | hybrid | regressed | 1.000 | 1.000 | 1.000 | 1.000 | 1 | 2 |
| `30:overvoltage_clamp` | hybrid | unchanged | 1.000 | 1.000 | 1.000 | 1.000 | 1 | 1 |
| `30:maximum_input_voltage` | hybrid | regressed | 1.000 | 1.000 | 1.000 | 1.000 | 4 | 6 |
| `32:pwm_input_resistors` | hybrid | unchanged | 1.000 | 1.000 | 1.000 | 1.000 | 1 | 1 |
| `42:supply_current_5v` | hybrid | improved | 1.000 | 1.000 | 1.000 | 1.000 | 4 | 1 |
| `46:overload_current_limit` | hybrid | regressed | 1.000 | 1.000 | 1.000 | 1.000 | 1 | 2 |
| `46:fast_trip_threshold` | hybrid | improved | 1.000 | 1.000 | 1.000 | 1.000 | 3 | 2 |
| `49:dropout_voltage` | hybrid | improved | 1.000 | 1.000 | 1.000 | 1.000 | 3 | 1 |
| `49:output_noise` | hybrid | improved | 0.000 | 1.000 | 0.000 | 1.000 | 12 | 1 |
| `70:device_type` | hybrid | unchanged | 1.000 | 1.000 | 1.000 | 1.000 | 1 | 1 |
| `70:output_capacitance` | hybrid | improved | 0.000 | 1.000 | 0.000 | 1.000 | 42 | 9 |
| `76:fuse_material_and_rating` | hybrid | unchanged | 1.000 | 1.000 | 1.000 | 1.000 | 3 | 3 |
| `33:current_sense_gain` | hybrid | regressed | 1.000 | 1.000 | 1.000 | 1.000 | 3 | 5 |
| `64:reset_io_characteristics` | hybrid | regressed | 1.000 | 0.000 | 1.000 | 0.000 | 8 | 19 |
| `78:fault_flag_delay` | hybrid | improved | 1.000 | 1.000 | 1.000 | 1.000 | 8 | 7 |
| `78:fault_flag_clear` | hybrid | unchanged | 1.000 | 1.000 | 1.000 | 1.000 | 1 | 1 |

Total comparisons: 28 (improved=13, regressed=8, unchanged=7)
