# Datasheet Agent Atomic Online Evaluation

Generated: 2026-09-20T03:26:00.330014+00:00
Candidate limit: 50
Index version: v2/frozen-exp-c-corrected-benchmark
Failures: 0

## Stages

### hybrid — overall (19 cases)

| Metric | Value |
| --- | ---: |
| Evidence hit@5 | 0.653 |
| Evidence hit@10 | 0.732 |
| Evidence hit@20 | 0.758 |
| Requirement success@5 | 0.526 |
| Requirement success@10 | 0.632 |
| Requirement success@20 | 0.632 |
| Chunk recall@5 | 0.459 |
| Chunk recall@10 | 0.609 |
| Chunk recall@20 | 0.709 |
| MRR | 0.686 |
| nDCG@10 | 0.554 |

| Group | Cases | Evidence hit@5/10/20 | Requirement success@5/10/20 | Chunk recall@5/10/20 | MRR | nDCG@10 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| category:condition_lookup | 6 | 1.000/1.000/1.000 | 1.000/1.000/1.000 | 0.728/0.844/0.900 | 0.833 | 0.748 |
| category:device_type | 3 | 0.833/0.833/0.833 | 0.667/0.667/0.667 | 0.444/0.630/0.722 | 1.000 | 0.661 |
| category:parameter_lookup | 1 | 0.000/0.000/0.500 | 0.000/0.000/0.000 | 0.000/0.000/0.500 | 0.050 | 0.000 |
| category:pinout | 9 | 0.433/0.600/0.600 | 0.222/0.444/0.444 | 0.335/0.513/0.601 | 0.554 | 0.451 |
| format:mixed | 7 | 0.700/0.700/0.700 | 0.429/0.429/0.429 | 0.418/0.518/0.667 | 0.905 | 0.567 |
| format:table | 8 | 0.688/0.750/0.812 | 0.625/0.750/0.750 | 0.474/0.618/0.726 | 0.571 | 0.534 |
| format:text | 4 | 0.500/0.750/0.750 | 0.500/0.750/0.750 | 0.500/0.750/0.750 | 0.534 | 0.572 |
| scope:exhaustive | 4 | 0.350/0.475/0.475 | 0.000/0.250/0.250 | 0.130/0.279/0.477 | 0.464 | 0.290 |
| scope:local | 15 | 0.733/0.800/0.833 | 0.667/0.733/0.733 | 0.547/0.697/0.771 | 0.746 | 0.625 |
| split:test | 19 | 0.653/0.732/0.758 | 0.526/0.632/0.632 | 0.459/0.609/0.709 | 0.686 | 0.554 |
| split:tuning | 0 | 0.000/0.000/0.000 | 0.000/0.000/0.000 | 0.000/0.000/0.000 | 0.000 | 0.000 |

### hybrid+rerank — overall (19 cases)

| Metric | Value |
| --- | ---: |
| Evidence hit@5 | 0.668 |
| Evidence hit@10 | 0.811 |
| Evidence hit@20 | 0.837 |
| Requirement success@5 | 0.474 |
| Requirement success@10 | 0.737 |
| Requirement success@20 | 0.737 |
| Chunk recall@5 | 0.548 |
| Chunk recall@10 | 0.634 |
| Chunk recall@20 | 0.767 |
| MRR | 0.699 |
| nDCG@10 | 0.578 |

| Group | Cases | Evidence hit@5/10/20 | Requirement success@5/10/20 | Chunk recall@5/10/20 | MRR | nDCG@10 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| category:condition_lookup | 6 | 0.917/1.000/1.000 | 0.833/1.000/1.000 | 0.756/0.811/0.900 | 0.806 | 0.726 |
| category:device_type | 3 | 0.500/0.833/0.833 | 0.000/0.667/0.667 | 0.296/0.519/0.722 | 0.667 | 0.457 |
| category:parameter_lookup | 1 | 0.000/0.000/0.500 | 0.000/0.000/0.000 | 0.000/0.000/0.500 | 0.083 | 0.000 |
| category:pinout | 9 | 0.633/0.767/0.767 | 0.444/0.667/0.667 | 0.554/0.624/0.722 | 0.707 | 0.584 |
| format:mixed | 7 | 0.457/0.771/0.771 | 0.000/0.571/0.571 | 0.277/0.471/0.667 | 0.786 | 0.449 |
| format:table | 8 | 0.688/0.750/0.812 | 0.625/0.750/0.750 | 0.559/0.593/0.738 | 0.535 | 0.527 |
| format:text | 4 | 1.000/1.000/1.000 | 1.000/1.000/1.000 | 1.000/1.000/1.000 | 0.875 | 0.908 |
| scope:exhaustive | 4 | 0.300/0.600/0.600 | 0.000/0.500/0.500 | 0.122/0.279/0.500 | 0.591 | 0.310 |
| scope:local | 15 | 0.767/0.867/0.900 | 0.600/0.800/0.800 | 0.661/0.728/0.838 | 0.728 | 0.650 |
| split:test | 19 | 0.668/0.811/0.837 | 0.474/0.737/0.737 | 0.548/0.634/0.767 | 0.699 | 0.578 |
| split:tuning | 0 | 0.000/0.000/0.000 | 0.000/0.000/0.000 | 0.000/0.000/0.000 | 0.000 | 0.000 |

## Per-case rerank changes

| Case | Mode | Classification | Raw success@10 | Rerank success@10 | Raw hit@10 | Rerank hit@10 | Raw first rank | Rerank first rank |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `9:i2c_pin_electrical_type` | hybrid | regressed | 0.000 | 0.000 | 0.500 | 0.500 | 1 | 2 |
| `15:pin_function_summary` | hybrid | improved | 0.000 | 1.000 | 0.500 | 1.000 | 3 | 1 |
| `12:ipwr_accuracy` | hybrid | unchanged | 1.000 | 1.000 | 1.000 | 1.000 | 1 | 1 |
| `36:propagation_delay` | hybrid | unchanged | 1.000 | 1.000 | 1.000 | 1.000 | 2 | 2 |
| `43:propagation_delay` | hybrid | unchanged | 1.000 | 1.000 | 1.000 | 1.000 | 1 | 1 |
| `45:adc_conversion_times` | hybrid | improved | 0.000 | 0.000 | 0.000 | 0.000 | 20 | 12 |
| `50:device_type` | hybrid | improved | 0.000 | 1.000 | 0.000 | 1.000 | 29 | 1 |
| `50:pin_mapping` | hybrid | improved | 0.000 | 0.000 | 0.000 | 0.000 | 47 | 32 |
| `50:input_structure` | hybrid | unchanged | 1.000 | 1.000 | 1.000 | 1.000 | 1 | 1 |
| `50:pull_resistor` | hybrid | regressed | 1.000 | 1.000 | 1.000 | 1.000 | 1 | 2 |
| `51:connector_classification` | hybrid | regressed | 1.000 | 1.000 | 1.000 | 1.000 | 1 | 2 |
| `54:open_drain_pins` | hybrid | regressed | 1.000 | 1.000 | 1.000 | 1.000 | 2 | 3 |
| `54:bus_interface_pins` | hybrid | unchanged | 0.000 | 0.000 | 0.400 | 0.400 | 1 | 1 |
| `54:powerup_pwm_default_levels` | hybrid | improved | 1.000 | 1.000 | 1.000 | 1.000 | 10 | 1 |
| `63:output_voltage` | hybrid | unchanged | 1.000 | 1.000 | 1.000 | 1.000 | 1 | 1 |
| `63:propagation_delay` | hybrid | unchanged | 1.000 | 1.000 | 1.000 | 1.000 | 1 | 1 |
| `65:connector_classification` | hybrid | unchanged | 1.000 | 1.000 | 1.000 | 1.000 | 1 | 1 |
| `72:ron_conditions` | hybrid | regressed | 1.000 | 1.000 | 1.000 | 1.000 | 2 | 3 |
| `87:device_type` | hybrid | regressed | 0.000 | 0.000 | 0.500 | 0.500 | 1 | 2 |

Total comparisons: 19 (improved=5, regressed=6, unchanged=8)
