# Datasheet Agent Atomic Online Evaluation

Generated: 2026-09-16T14:36:39.411169+00:00
Candidate limit: 50
Index version: datasheet-agent-chunks-v2:rerank50:rawweight0.40
Failures: 0

## Stages

### hybrid — overall (28 cases)

| Metric | Value |
| --- | ---: |
| Evidence hit@5 | 0.589 |
| Evidence hit@10 | 0.768 |
| Evidence hit@20 | 0.875 |
| Requirement success@5 | 0.571 |
| Requirement success@10 | 0.750 |
| Requirement success@20 | 0.857 |
| Chunk recall@5 | 0.589 |
| Chunk recall@10 | 0.750 |
| Chunk recall@20 | 0.809 |
| MRR | 0.363 |
| nDCG@10 | 0.448 |

| Group | Cases | Evidence hit@5/10/20 | Requirement success@5/10/20 | Chunk recall@5/10/20 | MRR | nDCG@10 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| category:calculation | 7 | 0.714/0.714/1.000 | 0.714/0.714/1.000 | 0.714/0.714/0.929 | 0.436 | 0.493 |
| category:condition_lookup | 14 | 0.571/0.857/0.857 | 0.571/0.857/0.857 | 0.571/0.857/0.857 | 0.310 | 0.439 |
| category:device_type | 4 | 0.625/0.625/0.625 | 0.500/0.500/0.500 | 0.625/0.625/0.625 | 0.389 | 0.434 |
| category:parameter_lookup | 1 | 1.000/1.000/1.000 | 1.000/1.000/1.000 | 1.000/1.000/1.000 | 1.000 | 1.000 |
| category:pinout | 1 | 0.000/0.000/1.000 | 0.000/0.000/1.000 | 0.000/0.000/0.143 | 0.056 | 0.000 |
| category:refusal | 1 | 0.000/1.000/1.000 | 0.000/1.000/1.000 | 0.000/0.500/0.500 | 0.167 | 0.218 |
| format:table | 19 | 0.579/0.842/0.895 | 0.579/0.842/0.895 | 0.579/0.816/0.823 | 0.329 | 0.441 |
| format:text | 9 | 0.611/0.611/0.833 | 0.556/0.556/0.778 | 0.611/0.611/0.778 | 0.435 | 0.463 |
| scope:local | 28 | 0.589/0.768/0.875 | 0.571/0.750/0.857 | 0.589/0.750/0.809 | 0.363 | 0.448 |
| split:test | 0 | 0.000/0.000/0.000 | 0.000/0.000/0.000 | 0.000/0.000/0.000 | 0.000 | 0.000 |
| split:tuning | 28 | 0.589/0.768/0.875 | 0.571/0.750/0.857 | 0.589/0.750/0.809 | 0.363 | 0.448 |

### hybrid+rerank — overall (28 cases)

| Metric | Value |
| --- | ---: |
| Evidence hit@5 | 0.768 |
| Evidence hit@10 | 0.893 |
| Evidence hit@20 | 0.893 |
| Requirement success@5 | 0.750 |
| Requirement success@10 | 0.893 |
| Requirement success@20 | 0.893 |
| Chunk recall@5 | 0.714 |
| Chunk recall@10 | 0.851 |
| Chunk recall@20 | 0.875 |
| MRR | 0.489 |
| nDCG@10 | 0.571 |

| Group | Cases | Evidence hit@5/10/20 | Requirement success@5/10/20 | Chunk recall@5/10/20 | MRR | nDCG@10 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| category:calculation | 7 | 0.857/0.857/0.857 | 0.857/0.857/0.857 | 0.786/0.786/0.786 | 0.414 | 0.494 |
| category:condition_lookup | 14 | 0.786/0.929/0.929 | 0.786/0.929/0.929 | 0.750/0.929/0.929 | 0.598 | 0.666 |
| category:device_type | 4 | 0.625/1.000/1.000 | 0.500/1.000/1.000 | 0.625/0.833/1.000 | 0.411 | 0.518 |
| category:parameter_lookup | 1 | 1.000/1.000/1.000 | 1.000/1.000/1.000 | 1.000/1.000/1.000 | 0.500 | 0.693 |
| category:pinout | 1 | 0.000/0.000/0.000 | 0.000/0.000/0.000 | 0.000/0.000/0.000 | 0.024 | 0.000 |
| category:refusal | 1 | 1.000/1.000/1.000 | 1.000/1.000/1.000 | 0.500/1.000/1.000 | 0.250 | 0.457 |
| format:table | 19 | 0.842/0.895/0.895 | 0.842/0.895/0.895 | 0.789/0.895/0.895 | 0.502 | 0.594 |
| format:text | 9 | 0.611/0.889/0.889 | 0.556/0.889/0.889 | 0.556/0.759/0.833 | 0.461 | 0.524 |
| scope:local | 28 | 0.768/0.893/0.893 | 0.750/0.893/0.893 | 0.714/0.851/0.875 | 0.489 | 0.571 |
| split:test | 0 | 0.000/0.000/0.000 | 0.000/0.000/0.000 | 0.000/0.000/0.000 | 0.000 | 0.000 |
| split:tuning | 28 | 0.768/0.893/0.893 | 0.750/0.893/0.893 | 0.714/0.851/0.875 | 0.489 | 0.571 |

## Per-case rerank changes

| Case | Mode | Classification | Raw success@10 | Rerank success@10 | Raw hit@10 | Rerank hit@10 | Raw first rank | Rerank first rank |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `1:supply_current` | hybrid | improved | 1.000 | 1.000 | 1.000 | 1.000 | 6 | 1 |
| `4:quiescent_current` | hybrid | unchanged | 1.000 | 1.000 | 1.000 | 1.000 | 2 | 2 |
| `4:power_fet_rdson` | hybrid | improved | 1.000 | 1.000 | 1.000 | 1.000 | 5 | 2 |
| `7:temperature_derating` | hybrid | unchanged | 1.000 | 1.000 | 1.000 | 1.000 | 1 | 1 |
| `8:high_side_rdson` | hybrid | improved | 1.000 | 1.000 | 1.000 | 1.000 | 4 | 1 |
| `8:low_side_rdson` | hybrid | improved | 1.000 | 1.000 | 1.000 | 1.000 | 4 | 1 |
| `13:propagation_delay` | hybrid | unchanged | 0.000 | 0.000 | 0.000 | 0.000 | — | — |
| `14:device_type` | hybrid | improved | 0.000 | 1.000 | 0.500 | 1.000 | 5 | 5 |
| `16:read_current` | hybrid | regressed | 1.000 | 1.000 | 1.000 | 1.000 | 2 | 3 |
| `16:supply_voltage` | hybrid | improved | 0.000 | 1.000 | 0.000 | 1.000 | 19 | 3 |
| `22:shutdown_current` | hybrid | regressed | 1.000 | 1.000 | 1.000 | 1.000 | 3 | 4 |
| `23:maximum_power_dissipation` | hybrid | regressed | 0.000 | 0.000 | 0.000 | 0.000 | 19 | 31 |
| `29:thermal_resistance` | hybrid | regressed | 1.000 | 1.000 | 1.000 | 1.000 | 1 | 2 |
| `30:overvoltage_clamp` | hybrid | unchanged | 1.000 | 1.000 | 1.000 | 1.000 | 1 | 1 |
| `30:maximum_input_voltage` | hybrid | regressed | 1.000 | 1.000 | 1.000 | 1.000 | 4 | 7 |
| `32:pwm_input_resistors` | hybrid | improved | 1.000 | 1.000 | 1.000 | 1.000 | 6 | 4 |
| `42:supply_current_5v` | hybrid | improved | 1.000 | 1.000 | 1.000 | 1.000 | 9 | 3 |
| `46:overload_current_limit` | hybrid | regressed | 1.000 | 1.000 | 1.000 | 1.000 | 1 | 2 |
| `46:fast_trip_threshold` | hybrid | improved | 1.000 | 1.000 | 1.000 | 1.000 | 4 | 2 |
| `49:dropout_voltage` | hybrid | improved | 1.000 | 1.000 | 1.000 | 1.000 | 8 | 2 |
| `49:output_noise` | hybrid | improved | 0.000 | 1.000 | 0.000 | 1.000 | 27 | 1 |
| `70:device_type` | hybrid | unchanged | 1.000 | 1.000 | 1.000 | 1.000 | 1 | 1 |
| `70:output_capacitance` | hybrid | improved | 0.000 | 1.000 | 0.000 | 1.000 | 43 | 9 |
| `76:fuse_material_and_rating` | hybrid | unchanged | 1.000 | 1.000 | 1.000 | 1.000 | 3 | 3 |
| `33:current_sense_gain` | hybrid | unchanged | 1.000 | 1.000 | 1.000 | 1.000 | 5 | 5 |
| `64:reset_io_characteristics` | hybrid | regressed | 0.000 | 0.000 | 0.000 | 0.000 | 18 | 41 |
| `78:fault_flag_delay` | hybrid | improved | 1.000 | 1.000 | 1.000 | 1.000 | 9 | 7 |
| `78:fault_flag_clear` | hybrid | unchanged | 1.000 | 1.000 | 1.000 | 1.000 | 1 | 1 |

Total comparisons: 28 (improved=13, regressed=7, unchanged=8)
