# Datasheet Agent Atomic Online Evaluation

Generated: 2026-09-16T15:11:35.294002+00:00
Candidate limit: 50
Index version: v2/exp-c-normalization
Failures: 0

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
| MRR | 0.470 |
| nDCG@10 | 0.547 |

| Group | Cases | Evidence hit@5/10/20 | Requirement success@5/10/20 | Chunk recall@5/10/20 | MRR | nDCG@10 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| category:calculation | 7 | 0.857/0.857/1.000 | 0.857/0.857/1.000 | 0.857/0.857/0.929 | 0.477 | 0.564 |
| category:condition_lookup | 14 | 0.786/0.857/1.000 | 0.786/0.857/1.000 | 0.786/0.857/1.000 | 0.440 | 0.534 |
| category:device_type | 4 | 0.500/0.625/0.625 | 0.500/0.500/0.500 | 0.500/0.625/0.625 | 0.381 | 0.430 |
| category:parameter_lookup | 1 | 1.000/1.000/1.000 | 1.000/1.000/1.000 | 1.000/1.000/1.000 | 1.000 | 1.000 |
| category:pinout | 1 | 0.000/1.000/1.000 | 0.000/1.000/1.000 | 0.000/0.286/0.857 | 0.125 | 0.169 |
| category:refusal | 1 | 1.000/1.000/1.000 | 1.000/1.000/1.000 | 1.000/1.000/1.000 | 1.000 | 1.000 |
| format:table | 19 | 0.789/0.895/1.000 | 0.789/0.895/1.000 | 0.789/0.857/0.992 | 0.480 | 0.567 |
| format:text | 9 | 0.667/0.722/0.833 | 0.667/0.667/0.778 | 0.667/0.722/0.778 | 0.447 | 0.504 |
| scope:local | 28 | 0.750/0.839/0.946 | 0.750/0.821/0.929 | 0.750/0.814/0.923 | 0.470 | 0.547 |
| split:test | 0 | 0.000/0.000/0.000 | 0.000/0.000/0.000 | 0.000/0.000/0.000 | 0.000 | 0.000 |
| split:tuning | 28 | 0.750/0.839/0.946 | 0.750/0.821/0.929 | 0.750/0.814/0.923 | 0.470 | 0.547 |

### hybrid+rerank — overall (28 cases)

| Metric | Value |
| --- | ---: |
| Evidence hit@5 | 0.768 |
| Evidence hit@10 | 0.964 |
| Evidence hit@20 | 1.000 |
| Requirement success@5 | 0.750 |
| Requirement success@10 | 0.964 |
| Requirement success@20 | 1.000 |
| Chunk recall@5 | 0.750 |
| Chunk recall@10 | 0.923 |
| Chunk recall@20 | 0.957 |
| MRR | 0.573 |
| nDCG@10 | 0.651 |

| Group | Cases | Evidence hit@5/10/20 | Requirement success@5/10/20 | Chunk recall@5/10/20 | MRR | nDCG@10 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| category:calculation | 7 | 0.857/1.000/1.000 | 0.857/1.000/1.000 | 0.786/0.929/0.929 | 0.452 | 0.561 |
| category:condition_lookup | 14 | 0.786/1.000/1.000 | 0.786/1.000/1.000 | 0.786/1.000/1.000 | 0.690 | 0.759 |
| category:device_type | 4 | 0.625/1.000/1.000 | 0.500/1.000/1.000 | 0.625/0.833/1.000 | 0.411 | 0.516 |
| category:parameter_lookup | 1 | 1.000/1.000/1.000 | 1.000/1.000/1.000 | 1.000/1.000/1.000 | 0.500 | 0.693 |
| category:pinout | 1 | 0.000/0.000/1.000 | 0.000/0.000/1.000 | 0.000/0.000/0.286 | 0.059 | 0.000 |
| category:refusal | 1 | 1.000/1.000/1.000 | 1.000/1.000/1.000 | 1.000/1.000/1.000 | 1.000 | 0.920 |
| format:table | 19 | 0.789/0.947/1.000 | 0.789/0.947/1.000 | 0.789/0.947/0.962 | 0.608 | 0.684 |
| format:text | 9 | 0.722/1.000/1.000 | 0.667/1.000/1.000 | 0.667/0.870/0.944 | 0.498 | 0.581 |
| scope:local | 28 | 0.768/0.964/1.000 | 0.750/0.964/1.000 | 0.750/0.923/0.957 | 0.573 | 0.651 |
| split:test | 0 | 0.000/0.000/0.000 | 0.000/0.000/0.000 | 0.000/0.000/0.000 | 0.000 | 0.000 |
| split:tuning | 28 | 0.768/0.964/1.000 | 0.750/0.964/1.000 | 0.750/0.923/0.957 | 0.573 | 0.651 |

## Per-case rerank changes

| Case | Mode | Classification | Raw success@10 | Rerank success@10 | Raw hit@10 | Rerank hit@10 | Raw first rank | Rerank first rank |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `1:supply_current` | hybrid | improved | 1.000 | 1.000 | 1.000 | 1.000 | 2 | 1 |
| `4:quiescent_current` | hybrid | regressed | 1.000 | 1.000 | 1.000 | 1.000 | 2 | 3 |
| `4:power_fet_rdson` | hybrid | improved | 1.000 | 1.000 | 1.000 | 1.000 | 5 | 2 |
| `7:temperature_derating` | hybrid | unchanged | 1.000 | 1.000 | 1.000 | 1.000 | 1 | 1 |
| `8:high_side_rdson` | hybrid | unchanged | 1.000 | 1.000 | 1.000 | 1.000 | 1 | 1 |
| `8:low_side_rdson` | hybrid | improved | 1.000 | 1.000 | 1.000 | 1.000 | 2 | 1 |
| `13:propagation_delay` | hybrid | improved | 0.000 | 1.000 | 0.000 | 1.000 | 11 | 3 |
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
| `33:current_sense_gain` | hybrid | regressed | 1.000 | 1.000 | 1.000 | 1.000 | 4 | 6 |
| `64:reset_io_characteristics` | hybrid | regressed | 1.000 | 0.000 | 1.000 | 0.000 | 8 | 17 |
| `78:fault_flag_delay` | hybrid | improved | 1.000 | 1.000 | 1.000 | 1.000 | 8 | 6 |
| `78:fault_flag_clear` | hybrid | unchanged | 1.000 | 1.000 | 1.000 | 1.000 | 1 | 1 |

Total comparisons: 28 (improved=13, regressed=8, unchanged=7)
