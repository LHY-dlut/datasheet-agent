# Datasheet Agent Atomic Online Evaluation

Generated: 2026-09-21T12:44:36.448345+00:00
Candidate limit: 50
Index version: datasheet-agent-chunks-v2@datasheet-agent-chunks-current
Failures: 0

## Experiment

Label: bm25-only
Modes: bm25
Weights: requested bm25=1.0 / vector=1.0; N/A — ignored for a single-channel run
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

### bm25 — overall (28 cases)

| Metric | Value |
| --- | ---: |
| Evidence hit@5 | 0.714 |
| Evidence hit@10 | 0.839 |
| Evidence hit@20 | 0.839 |
| Requirement success@5 | 0.714 |
| Requirement success@10 | 0.821 |
| Requirement success@20 | 0.821 |
| Chunk recall@5 | 0.684 |
| Chunk recall@10 | 0.824 |
| Chunk recall@20 | 0.839 |
| MRR | 0.556 |
| nDCG@10 | 0.621 |

| Group | Cases | Evidence hit@5/10/20 | Requirement success@5/10/20 | Chunk recall@5/10/20 | MRR | nDCG@10 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| category:calculation | 7 | 0.571/0.857/0.857 | 0.571/0.857/0.857 | 0.571/0.857/0.857 | 0.473 | 0.562 |
| category:condition_lookup | 14 | 0.857/0.857/0.857 | 0.857/0.857/0.857 | 0.857/0.857/0.857 | 0.666 | 0.711 |
| category:device_type | 4 | 0.250/0.625/0.625 | 0.250/0.500/0.500 | 0.250/0.625/0.625 | 0.186 | 0.281 |
| category:parameter_lookup | 1 | 1.000/1.000/1.000 | 1.000/1.000/1.000 | 1.000/1.000/1.000 | 1.000 | 1.000 |
| category:pinout | 1 | 1.000/1.000/1.000 | 1.000/1.000/1.000 | 0.143/0.571/1.000 | 0.200 | 0.379 |
| category:refusal | 1 | 1.000/1.000/1.000 | 1.000/1.000/1.000 | 1.000/1.000/1.000 | 1.000 | 1.000 |
| format:table | 19 | 0.842/0.895/0.895 | 0.842/0.895/0.895 | 0.797/0.872/0.895 | 0.639 | 0.699 |
| format:text | 9 | 0.444/0.722/0.722 | 0.444/0.667/0.667 | 0.444/0.722/0.722 | 0.381 | 0.457 |
| scope:local | 28 | 0.714/0.839/0.839 | 0.714/0.821/0.821 | 0.684/0.824/0.839 | 0.556 | 0.621 |
| split:test | 0 | 0.000/0.000/0.000 | 0.000/0.000/0.000 | 0.000/0.000/0.000 | 0.000 | 0.000 |
| split:tuning | 28 | 0.714/0.839/0.839 | 0.714/0.821/0.821 | 0.684/0.824/0.839 | 0.556 | 0.621 |

### bm25+rerank — overall (28 cases)

| Metric | Value |
| --- | ---: |
| Evidence hit@5 | 0.857 |
| Evidence hit@10 | 0.911 |
| Evidence hit@20 | 0.911 |
| Requirement success@5 | 0.857 |
| Requirement success@10 | 0.893 |
| Requirement success@20 | 0.893 |
| Chunk recall@5 | 0.857 |
| Chunk recall@10 | 0.880 |
| Chunk recall@20 | 0.895 |
| MRR | 0.645 |
| nDCG@10 | 0.699 |

| Group | Cases | Evidence hit@5/10/20 | Requirement success@5/10/20 | Chunk recall@5/10/20 | MRR | nDCG@10 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| category:calculation | 7 | 0.857/0.857/0.857 | 0.857/0.857/0.857 | 0.857/0.857/0.857 | 0.423 | 0.528 |
| category:condition_lookup | 14 | 1.000/1.000/1.000 | 1.000/1.000/1.000 | 1.000/1.000/1.000 | 0.863 | 0.897 |
| category:device_type | 4 | 0.500/0.625/0.625 | 0.500/0.500/0.500 | 0.500/0.625/0.625 | 0.348 | 0.409 |
| category:parameter_lookup | 1 | 1.000/1.000/1.000 | 1.000/1.000/1.000 | 1.000/1.000/1.000 | 0.500 | 0.693 |
| category:pinout | 1 | 0.000/1.000/1.000 | 0.000/1.000/1.000 | 0.000/0.143/0.571 | 0.111 | 0.083 |
| category:refusal | 1 | 1.000/1.000/1.000 | 1.000/1.000/1.000 | 1.000/1.000/1.000 | 1.000 | 0.920 |
| format:table | 19 | 0.947/1.000/1.000 | 0.947/1.000/1.000 | 0.947/0.955/0.977 | 0.738 | 0.790 |
| format:text | 9 | 0.667/0.722/0.722 | 0.667/0.667/0.667 | 0.667/0.722/0.722 | 0.447 | 0.507 |
| scope:local | 28 | 0.857/0.911/0.911 | 0.857/0.893/0.893 | 0.857/0.880/0.895 | 0.645 | 0.699 |
| split:test | 0 | 0.000/0.000/0.000 | 0.000/0.000/0.000 | 0.000/0.000/0.000 | 0.000 | 0.000 |
| split:tuning | 28 | 0.857/0.911/0.911 | 0.857/0.893/0.893 | 0.857/0.880/0.895 | 0.645 | 0.699 |

## Per-case rerank changes

| Case | Mode | Classification | Raw success@10 | Rerank success@10 | Raw hit@10 | Rerank hit@10 | Raw first rank | Rerank first rank |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `1:supply_current` | bm25 | unchanged | 1.000 | 1.000 | 1.000 | 1.000 | 1 | 1 |
| `4:quiescent_current` | bm25 | unchanged | 1.000 | 1.000 | 1.000 | 1.000 | 1 | 1 |
| `4:power_fet_rdson` | bm25 | improved | 1.000 | 1.000 | 1.000 | 1.000 | 2 | 1 |
| `7:temperature_derating` | bm25 | unchanged | 1.000 | 1.000 | 1.000 | 1.000 | 1 | 1 |
| `8:high_side_rdson` | bm25 | unchanged | 1.000 | 1.000 | 1.000 | 1.000 | 1 | 1 |
| `8:low_side_rdson` | bm25 | improved | 1.000 | 1.000 | 1.000 | 1.000 | 2 | 1 |
| `13:propagation_delay` | bm25 | improved | 0.000 | 1.000 | 0.000 | 1.000 | 34 | 1 |
| `14:device_type` | bm25 | unchanged | 0.000 | 0.000 | 0.500 | 0.500 | 7 | 7 |
| `16:read_current` | bm25 | improved | 1.000 | 1.000 | 1.000 | 1.000 | 8 | 4 |
| `16:supply_voltage` | bm25 | improved | 0.000 | 0.000 | 0.000 | 0.000 | 44 | 23 |
| `22:shutdown_current` | bm25 | regressed | 1.000 | 1.000 | 1.000 | 1.000 | 1 | 2 |
| `23:maximum_power_dissipation` | bm25 | improved | 1.000 | 1.000 | 1.000 | 1.000 | 6 | 3 |
| `29:thermal_resistance` | bm25 | regressed | 1.000 | 1.000 | 1.000 | 1.000 | 1 | 2 |
| `30:overvoltage_clamp` | bm25 | unchanged | 1.000 | 1.000 | 1.000 | 1.000 | 1 | 1 |
| `30:maximum_input_voltage` | bm25 | regressed | 1.000 | 1.000 | 1.000 | 1.000 | 2 | 4 |
| `32:pwm_input_resistors` | bm25 | unchanged | 1.000 | 1.000 | 1.000 | 1.000 | 1 | 1 |
| `42:supply_current_5v` | bm25 | unchanged | 1.000 | 1.000 | 1.000 | 1.000 | 1 | 1 |
| `46:overload_current_limit` | bm25 | unchanged | 1.000 | 1.000 | 1.000 | 1.000 | 2 | 2 |
| `46:fast_trip_threshold` | bm25 | regressed | 1.000 | 1.000 | 1.000 | 1.000 | 1 | 2 |
| `49:dropout_voltage` | bm25 | improved | 1.000 | 1.000 | 1.000 | 1.000 | 4 | 1 |
| `49:output_noise` | bm25 | improved | 0.000 | 1.000 | 0.000 | 1.000 | 26 | 1 |
| `70:device_type` | bm25 | improved | 1.000 | 1.000 | 1.000 | 1.000 | 2 | 1 |
| `70:output_capacitance` | bm25 | unchanged | 0.000 | 0.000 | 0.000 | 0.000 | — | — |
| `76:fuse_material_and_rating` | bm25 | improved | 1.000 | 1.000 | 1.000 | 1.000 | 10 | 4 |
| `33:current_sense_gain` | bm25 | regressed | 1.000 | 1.000 | 1.000 | 1.000 | 2 | 3 |
| `64:reset_io_characteristics` | bm25 | regressed | 1.000 | 1.000 | 1.000 | 1.000 | 5 | 9 |
| `78:fault_flag_delay` | bm25 | regressed | 1.000 | 1.000 | 1.000 | 1.000 | 2 | 3 |
| `78:fault_flag_clear` | bm25 | unchanged | 1.000 | 1.000 | 1.000 | 1.000 | 1 | 1 |

Total comparisons: 28 (improved=10, regressed=7, unchanged=11)
