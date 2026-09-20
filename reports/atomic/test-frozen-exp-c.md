# Datasheet Agent Atomic Online Evaluation

Generated: 2026-09-17T04:23:40.193741+00:00
Candidate limit: 50
Index version: v2/frozen-exp-c-test
Failures: 0

## Stages

### hybrid — overall (15 cases)

| Metric | Value |
| --- | ---: |
| Evidence hit@5 | 0.600 |
| Evidence hit@10 | 0.600 |
| Evidence hit@20 | 0.633 |
| Requirement success@5 | 0.467 |
| Requirement success@10 | 0.467 |
| Requirement success@20 | 0.467 |
| Chunk recall@5 | 0.405 |
| Chunk recall@10 | 0.502 |
| Chunk recall@20 | 0.612 |
| MRR | 0.663 |
| nDCG@10 | 0.500 |

| Group | Cases | Evidence hit@5/10/20 | Requirement success@5/10/20 | Chunk recall@5/10/20 | MRR | nDCG@10 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| category:condition_lookup | 5 | 0.700/0.700/0.700 | 0.600/0.600/0.600 | 0.373/0.513/0.620 | 0.700 | 0.494 |
| category:device_type | 3 | 0.833/0.833/0.833 | 0.667/0.667/0.667 | 0.458/0.653/0.750 | 1.000 | 0.676 |
| category:parameter_lookup | 1 | 0.000/0.000/0.500 | 0.000/0.000/0.000 | 0.000/0.000/0.500 | 0.050 | 0.000 |
| category:pinout | 6 | 0.500/0.500/0.500 | 0.333/0.333/0.333 | 0.472/0.500/0.556 | 0.565 | 0.499 |
| format:mixed | 6 | 0.750/0.750/0.750 | 0.500/0.500/0.500 | 0.479/0.604/0.764 | 0.889 | 0.621 |
| format:table | 6 | 0.417/0.417/0.500 | 0.333/0.333/0.333 | 0.200/0.317/0.433 | 0.429 | 0.294 |
| format:text | 3 | 0.667/0.667/0.667 | 0.667/0.667/0.667 | 0.667/0.667/0.667 | 0.678 | 0.667 |
| scope:exhaustive | 2 | 0.250/0.250/0.250 | 0.000/0.000/0.000 | 0.167/0.250/0.417 | 0.177 | 0.191 |
| scope:local | 13 | 0.654/0.654/0.692 | 0.538/0.538/0.538 | 0.442/0.540/0.642 | 0.737 | 0.547 |
| split:test | 15 | 0.600/0.600/0.633 | 0.467/0.467/0.467 | 0.405/0.502/0.612 | 0.663 | 0.500 |
| split:tuning | 0 | 0.000/0.000/0.000 | 0.000/0.000/0.000 | 0.000/0.000/0.000 | 0.000 | 0.000 |

### hybrid+rerank — overall (15 cases)

| Metric | Value |
| --- | ---: |
| Evidence hit@5 | 0.567 |
| Evidence hit@10 | 0.733 |
| Evidence hit@20 | 0.767 |
| Requirement success@5 | 0.333 |
| Requirement success@10 | 0.667 |
| Requirement success@20 | 0.667 |
| Chunk recall@5 | 0.433 |
| Chunk recall@10 | 0.558 |
| Chunk recall@20 | 0.702 |
| MRR | 0.597 |
| nDCG@10 | 0.480 |

| Group | Cases | Evidence hit@5/10/20 | Requirement success@5/10/20 | Chunk recall@5/10/20 | MRR | nDCG@10 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| category:condition_lookup | 5 | 0.600/0.800/0.800 | 0.400/0.800/0.800 | 0.407/0.573/0.680 | 0.667 | 0.503 |
| category:device_type | 3 | 0.500/0.833/0.833 | 0.000/0.667/0.667 | 0.264/0.500/0.708 | 0.500 | 0.388 |
| category:parameter_lookup | 1 | 0.000/0.000/0.500 | 0.000/0.000/0.000 | 0.000/0.000/0.500 | 0.083 | 0.000 |
| category:pinout | 6 | 0.667/0.750/0.750 | 0.500/0.667/0.667 | 0.611/0.667/0.750 | 0.672 | 0.585 |
| format:mixed | 6 | 0.500/0.833/0.833 | 0.000/0.667/0.667 | 0.299/0.528/0.771 | 0.667 | 0.447 |
| format:table | 6 | 0.417/0.500/0.583 | 0.333/0.500/0.500 | 0.283/0.367/0.483 | 0.408 | 0.313 |
| format:text | 3 | 1.000/1.000/1.000 | 1.000/1.000/1.000 | 1.000/1.000/1.000 | 0.833 | 0.877 |
| scope:exhaustive | 2 | 0.250/0.500/0.500 | 0.000/0.500/0.500 | 0.083/0.250/0.500 | 0.516 | 0.247 |
| scope:local | 13 | 0.615/0.769/0.808 | 0.385/0.692/0.692 | 0.487/0.605/0.733 | 0.609 | 0.515 |
| split:test | 15 | 0.567/0.733/0.767 | 0.333/0.667/0.667 | 0.433/0.558/0.702 | 0.597 | 0.480 |
| split:tuning | 0 | 0.000/0.000/0.000 | 0.000/0.000/0.000 | 0.000/0.000/0.000 | 0.000 | 0.000 |

## Per-case rerank changes

| Case | Mode | Classification | Raw success@10 | Rerank success@10 | Raw hit@10 | Rerank hit@10 | Raw first rank | Rerank first rank |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `9:i2c_pin_electrical_type` | hybrid | regressed | 0.000 | 0.000 | 0.500 | 0.500 | 1 | 2 |
| `15:pin_function_summary` | hybrid | improved | 0.000 | 1.000 | 0.500 | 1.000 | 3 | 1 |
| `12:ipwr_accuracy` | hybrid | unchanged | 1.000 | 1.000 | 1.000 | 1.000 | 1 | 1 |
| `36:propagation_delay` | hybrid | unchanged | 0.000 | 0.000 | 0.000 | 0.000 | — | — |
| `43:propagation_delay` | hybrid | unchanged | 1.000 | 1.000 | 1.000 | 1.000 | 1 | 1 |
| `45:adc_conversion_times` | hybrid | improved | 0.000 | 0.000 | 0.000 | 0.000 | 20 | 12 |
| `50:device_type` | hybrid | improved | 0.000 | 1.000 | 0.000 | 1.000 | 29 | 1 |
| `50:pin_mapping` | hybrid | improved | 0.000 | 0.000 | 0.000 | 0.000 | 47 | 32 |
| `50:input_structure` | hybrid | unchanged | 1.000 | 1.000 | 1.000 | 1.000 | 1 | 1 |
| `50:pull_resistor` | hybrid | regressed | 1.000 | 1.000 | 1.000 | 1.000 | 1 | 2 |
| `51:connector_classification` | hybrid | regressed | 1.000 | 1.000 | 1.000 | 1.000 | 1 | 2 |
| `63:output_voltage_and_delay` | hybrid | improved | 0.000 | 1.000 | 0.500 | 1.000 | 1 | 1 |
| `65:connector_classification` | hybrid | regressed | 1.000 | 1.000 | 1.000 | 1.000 | 1 | 2 |
| `72:ron_conditions` | hybrid | regressed | 1.000 | 1.000 | 1.000 | 1.000 | 2 | 3 |
| `87:device_type` | hybrid | regressed | 0.000 | 0.000 | 0.500 | 0.500 | 1 | 2 |

Total comparisons: 15 (improved=5, regressed=6, unchanged=4)
