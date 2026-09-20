# Datasheet Agent Atomic Online Evaluation

Generated: 2026-09-16T14:27:10.100024+00:00
Candidate limit: 50
Index version: datasheet-agent-chunks-v2:rerank50
Failures: 0

## Stages

### bm25 — overall (28 cases)

| Metric | Value |
| --- | ---: |
| Evidence hit@5 | 0.643 |
| Evidence hit@10 | 0.768 |
| Evidence hit@20 | 0.804 |
| Requirement success@5 | 0.643 |
| Requirement success@10 | 0.750 |
| Requirement success@20 | 0.786 |
| Chunk recall@5 | 0.612 |
| Chunk recall@10 | 0.742 |
| Chunk recall@20 | 0.793 |
| MRR | 0.498 |
| nDCG@10 | 0.550 |

| Group | Cases | Evidence hit@5/10/20 | Requirement success@5/10/20 | Chunk recall@5/10/20 | MRR | nDCG@10 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| category:calculation | 7 | 0.571/0.714/0.714 | 0.571/0.714/0.714 | 0.571/0.714/0.714 | 0.349 | 0.430 |
| category:condition_lookup | 14 | 0.714/0.786/0.857 | 0.714/0.786/0.857 | 0.714/0.786/0.857 | 0.607 | 0.646 |
| category:device_type | 4 | 0.250/0.625/0.625 | 0.250/0.500/0.500 | 0.250/0.625/0.625 | 0.186 | 0.281 |
| category:parameter_lookup | 1 | 1.000/1.000/1.000 | 1.000/1.000/1.000 | 1.000/1.000/1.000 | 1.000 | 1.000 |
| category:pinout | 1 | 1.000/1.000/1.000 | 1.000/1.000/1.000 | 0.143/0.286/0.714 | 0.250 | 0.216 |
| category:refusal | 1 | 1.000/1.000/1.000 | 1.000/1.000/1.000 | 1.000/1.000/1.000 | 1.000 | 1.000 |
| format:table | 19 | 0.737/0.842/0.895 | 0.737/0.842/0.895 | 0.692/0.805/0.880 | 0.559 | 0.613 |
| format:text | 9 | 0.444/0.611/0.611 | 0.444/0.556/0.556 | 0.444/0.611/0.611 | 0.368 | 0.417 |
| scope:local | 28 | 0.643/0.768/0.804 | 0.643/0.750/0.786 | 0.612/0.742/0.793 | 0.498 | 0.550 |
| split:test | 0 | 0.000/0.000/0.000 | 0.000/0.000/0.000 | 0.000/0.000/0.000 | 0.000 | 0.000 |
| split:tuning | 28 | 0.643/0.768/0.804 | 0.643/0.750/0.786 | 0.612/0.742/0.793 | 0.498 | 0.550 |

### bm25+rerank — overall (28 cases)

| Metric | Value |
| --- | ---: |
| Evidence hit@5 | 0.750 |
| Evidence hit@10 | 0.804 |
| Evidence hit@20 | 0.839 |
| Requirement success@5 | 0.750 |
| Requirement success@10 | 0.786 |
| Requirement success@20 | 0.821 |
| Chunk recall@5 | 0.750 |
| Chunk recall@10 | 0.773 |
| Chunk recall@20 | 0.796 |
| MRR | 0.508 |
| nDCG@10 | 0.571 |

| Group | Cases | Evidence hit@5/10/20 | Requirement success@5/10/20 | Chunk recall@5/10/20 | MRR | nDCG@10 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| category:calculation | 7 | 0.714/0.714/0.857 | 0.714/0.714/0.857 | 0.714/0.714/0.786 | 0.338 | 0.421 |
| category:condition_lookup | 14 | 0.857/0.857/0.857 | 0.857/0.857/0.857 | 0.857/0.857/0.857 | 0.664 | 0.711 |
| category:device_type | 4 | 0.500/0.625/0.625 | 0.500/0.500/0.500 | 0.500/0.625/0.625 | 0.365 | 0.423 |
| category:parameter_lookup | 1 | 1.000/1.000/1.000 | 1.000/1.000/1.000 | 1.000/1.000/1.000 | 0.500 | 0.651 |
| category:pinout | 1 | 0.000/1.000/1.000 | 0.000/1.000/1.000 | 0.000/0.143/0.286 | 0.100 | 0.079 |
| category:refusal | 1 | 1.000/1.000/1.000 | 1.000/1.000/1.000 | 1.000/1.000/1.000 | 0.500 | 0.651 |
| format:table | 19 | 0.895/0.947/0.947 | 0.895/0.947/0.947 | 0.895/0.902/0.910 | 0.560 | 0.647 |
| format:text | 9 | 0.444/0.500/0.611 | 0.444/0.444/0.556 | 0.444/0.500/0.556 | 0.399 | 0.410 |
| scope:local | 28 | 0.750/0.804/0.839 | 0.750/0.786/0.821 | 0.750/0.773/0.796 | 0.508 | 0.571 |
| split:test | 0 | 0.000/0.000/0.000 | 0.000/0.000/0.000 | 0.000/0.000/0.000 | 0.000 | 0.000 |
| split:tuning | 28 | 0.750/0.804/0.839 | 0.750/0.786/0.821 | 0.750/0.773/0.796 | 0.508 | 0.571 |

### vector — overall (28 cases)

| Metric | Value |
| --- | ---: |
| Evidence hit@5 | 0.411 |
| Evidence hit@10 | 0.446 |
| Evidence hit@20 | 0.661 |
| Requirement success@5 | 0.393 |
| Requirement success@10 | 0.429 |
| Requirement success@20 | 0.643 |
| Chunk recall@5 | 0.375 |
| Chunk recall@10 | 0.429 |
| Chunk recall@20 | 0.643 |
| MRR | 0.303 |
| nDCG@10 | 0.304 |

| Group | Cases | Evidence hit@5/10/20 | Requirement success@5/10/20 | Chunk recall@5/10/20 | MRR | nDCG@10 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| category:calculation | 7 | 0.571/0.571/0.857 | 0.571/0.571/0.857 | 0.500/0.500/0.786 | 0.407 | 0.373 |
| category:condition_lookup | 14 | 0.286/0.357/0.643 | 0.286/0.357/0.643 | 0.286/0.357/0.643 | 0.213 | 0.222 |
| category:device_type | 4 | 0.625/0.625/0.625 | 0.500/0.500/0.500 | 0.625/0.625/0.625 | 0.592 | 0.577 |
| category:parameter_lookup | 1 | 1.000/1.000/1.000 | 1.000/1.000/1.000 | 0.500/1.000/1.000 | 0.250 | 0.482 |
| category:pinout | 1 | 0.000/0.000/0.000 | 0.000/0.000/0.000 | 0.000/0.000/0.000 | 0.000 | 0.000 |
| category:refusal | 1 | 0.000/0.000/0.000 | 0.000/0.000/0.000 | 0.000/0.000/0.000 | 0.023 | 0.000 |
| format:table | 19 | 0.316/0.368/0.579 | 0.316/0.368/0.579 | 0.289/0.368/0.579 | 0.156 | 0.189 |
| format:text | 9 | 0.611/0.611/0.833 | 0.556/0.556/0.778 | 0.556/0.556/0.778 | 0.612 | 0.547 |
| scope:local | 28 | 0.411/0.446/0.661 | 0.393/0.429/0.643 | 0.375/0.429/0.643 | 0.303 | 0.304 |
| split:test | 0 | 0.000/0.000/0.000 | 0.000/0.000/0.000 | 0.000/0.000/0.000 | 0.000 | 0.000 |
| split:tuning | 28 | 0.411/0.446/0.661 | 0.393/0.429/0.643 | 0.375/0.429/0.643 | 0.303 | 0.304 |

### vector+rerank — overall (28 cases)

| Metric | Value |
| --- | ---: |
| Evidence hit@5 | 0.732 |
| Evidence hit@10 | 0.839 |
| Evidence hit@20 | 0.839 |
| Requirement success@5 | 0.714 |
| Requirement success@10 | 0.821 |
| Requirement success@20 | 0.821 |
| Chunk recall@5 | 0.696 |
| Chunk recall@10 | 0.804 |
| Chunk recall@20 | 0.804 |
| MRR | 0.502 |
| nDCG@10 | 0.565 |

| Group | Cases | Evidence hit@5/10/20 | Requirement success@5/10/20 | Chunk recall@5/10/20 | MRR | nDCG@10 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| category:calculation | 7 | 0.714/0.857/0.857 | 0.714/0.857/0.857 | 0.643/0.786/0.786 | 0.379 | 0.456 |
| category:condition_lookup | 14 | 0.786/0.857/0.857 | 0.786/0.857/0.857 | 0.786/0.857/0.857 | 0.640 | 0.683 |
| category:device_type | 4 | 0.625/0.875/0.875 | 0.500/0.750/0.750 | 0.625/0.875/0.875 | 0.404 | 0.535 |
| category:parameter_lookup | 1 | 1.000/1.000/1.000 | 1.000/1.000/1.000 | 1.000/1.000/1.000 | 0.500 | 0.624 |
| category:pinout | 1 | 0.000/0.000/0.000 | 0.000/0.000/0.000 | 0.000/0.000/0.000 | 0.000 | 0.000 |
| category:refusal | 1 | 1.000/1.000/1.000 | 1.000/1.000/1.000 | 0.500/0.500/0.500 | 0.333 | 0.307 |
| format:table | 19 | 0.789/0.895/0.895 | 0.789/0.895/0.895 | 0.763/0.868/0.868 | 0.519 | 0.594 |
| format:text | 9 | 0.611/0.722/0.722 | 0.556/0.667/0.667 | 0.556/0.667/0.667 | 0.465 | 0.503 |
| scope:local | 28 | 0.732/0.839/0.839 | 0.714/0.821/0.821 | 0.696/0.804/0.804 | 0.502 | 0.565 |
| split:test | 0 | 0.000/0.000/0.000 | 0.000/0.000/0.000 | 0.000/0.000/0.000 | 0.000 | 0.000 |
| split:tuning | 28 | 0.732/0.839/0.839 | 0.714/0.821/0.821 | 0.696/0.804/0.804 | 0.502 | 0.565 |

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
| Evidence hit@5 | 0.732 |
| Evidence hit@10 | 0.839 |
| Evidence hit@20 | 0.839 |
| Requirement success@5 | 0.714 |
| Requirement success@10 | 0.821 |
| Requirement success@20 | 0.821 |
| Chunk recall@5 | 0.714 |
| Chunk recall@10 | 0.821 |
| Chunk recall@20 | 0.821 |
| MRR | 0.503 |
| nDCG@10 | 0.573 |

| Group | Cases | Evidence hit@5/10/20 | Requirement success@5/10/20 | Chunk recall@5/10/20 | MRR | nDCG@10 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| category:calculation | 7 | 0.714/0.857/0.857 | 0.714/0.857/0.857 | 0.643/0.786/0.786 | 0.378 | 0.456 |
| category:condition_lookup | 14 | 0.786/0.857/0.857 | 0.786/0.857/0.857 | 0.786/0.857/0.857 | 0.640 | 0.683 |
| category:device_type | 4 | 0.625/0.875/0.875 | 0.500/0.750/0.750 | 0.625/0.875/0.875 | 0.404 | 0.535 |
| category:parameter_lookup | 1 | 1.000/1.000/1.000 | 1.000/1.000/1.000 | 1.000/1.000/1.000 | 0.500 | 0.624 |
| category:pinout | 1 | 0.000/0.000/0.000 | 0.000/0.000/0.000 | 0.000/0.000/0.000 | 0.029 | 0.000 |
| category:refusal | 1 | 1.000/1.000/1.000 | 1.000/1.000/1.000 | 1.000/1.000/1.000 | 0.333 | 0.544 |
| format:table | 19 | 0.789/0.895/0.895 | 0.789/0.895/0.895 | 0.789/0.895/0.895 | 0.521 | 0.607 |
| format:text | 9 | 0.611/0.722/0.722 | 0.556/0.667/0.667 | 0.556/0.667/0.667 | 0.466 | 0.503 |
| scope:local | 28 | 0.732/0.839/0.839 | 0.714/0.821/0.821 | 0.714/0.821/0.821 | 0.503 | 0.573 |
| split:test | 0 | 0.000/0.000/0.000 | 0.000/0.000/0.000 | 0.000/0.000/0.000 | 0.000 | 0.000 |
| split:tuning | 28 | 0.732/0.839/0.839 | 0.714/0.821/0.821 | 0.714/0.821/0.821 | 0.503 | 0.573 |

## Per-case rerank changes

| Case | Mode | Classification | Raw success@10 | Rerank success@10 | Raw hit@10 | Rerank hit@10 | Raw first rank | Rerank first rank |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `1:supply_current` | bm25 | unchanged | 1.000 | 1.000 | 1.000 | 1.000 | 1 | 1 |
| `4:quiescent_current` | bm25 | regressed | 1.000 | 1.000 | 1.000 | 1.000 | 1 | 2 |
| `4:power_fet_rdson` | bm25 | regressed | 1.000 | 1.000 | 1.000 | 1.000 | 1 | 2 |
| `7:temperature_derating` | bm25 | unchanged | 1.000 | 1.000 | 1.000 | 1.000 | 1 | 1 |
| `8:high_side_rdson` | bm25 | improved | 1.000 | 1.000 | 1.000 | 1.000 | 6 | 1 |
| `8:low_side_rdson` | bm25 | improved | 1.000 | 1.000 | 1.000 | 1.000 | 4 | 1 |
| `13:propagation_delay` | bm25 | improved | 0.000 | 1.000 | 0.000 | 1.000 | 44 | 2 |
| `14:device_type` | bm25 | regressed | 0.000 | 0.000 | 0.500 | 0.500 | 7 | 8 |
| `16:read_current` | bm25 | improved | 1.000 | 1.000 | 1.000 | 1.000 | 8 | 3 |
| `16:supply_voltage` | bm25 | improved | 0.000 | 0.000 | 0.000 | 0.000 | 44 | 20 |
| `22:shutdown_current` | bm25 | unchanged | 1.000 | 1.000 | 1.000 | 1.000 | 1 | 1 |
| `23:maximum_power_dissipation` | bm25 | regressed | 0.000 | 0.000 | 0.000 | 0.000 | 21 | 31 |
| `29:thermal_resistance` | bm25 | regressed | 1.000 | 1.000 | 1.000 | 1.000 | 1 | 2 |
| `30:overvoltage_clamp` | bm25 | unchanged | 1.000 | 1.000 | 1.000 | 1.000 | 1 | 1 |
| `30:maximum_input_voltage` | bm25 | regressed | 1.000 | 0.000 | 1.000 | 0.000 | 2 | 21 |
| `32:pwm_input_resistors` | bm25 | regressed | 1.000 | 1.000 | 1.000 | 1.000 | 1 | 2 |
| `42:supply_current_5v` | bm25 | regressed | 1.000 | 1.000 | 1.000 | 1.000 | 1 | 2 |
| `46:overload_current_limit` | bm25 | regressed | 1.000 | 1.000 | 1.000 | 1.000 | 2 | 4 |
| `46:fast_trip_threshold` | bm25 | unchanged | 1.000 | 1.000 | 1.000 | 1.000 | 2 | 2 |
| `49:dropout_voltage` | bm25 | improved | 0.000 | 1.000 | 0.000 | 1.000 | 18 | 1 |
| `49:output_noise` | bm25 | unchanged | 0.000 | 0.000 | 0.000 | 0.000 | — | — |
| `70:device_type` | bm25 | improved | 1.000 | 1.000 | 1.000 | 1.000 | 2 | 1 |
| `70:output_capacitance` | bm25 | unchanged | 0.000 | 0.000 | 0.000 | 0.000 | — | — |
| `76:fuse_material_and_rating` | bm25 | improved | 1.000 | 1.000 | 1.000 | 1.000 | 10 | 3 |
| `33:current_sense_gain` | bm25 | regressed | 1.000 | 1.000 | 1.000 | 1.000 | 4 | 5 |
| `64:reset_io_characteristics` | bm25 | regressed | 1.000 | 1.000 | 1.000 | 1.000 | 4 | 10 |
| `78:fault_flag_delay` | bm25 | regressed | 1.000 | 1.000 | 1.000 | 1.000 | 2 | 4 |
| `78:fault_flag_clear` | bm25 | unchanged | 1.000 | 1.000 | 1.000 | 1.000 | 1 | 1 |
| `1:supply_current` | vector | improved | 0.000 | 1.000 | 0.000 | 1.000 | 27 | 1 |
| `4:quiescent_current` | vector | improved | 1.000 | 1.000 | 1.000 | 1.000 | 5 | 2 |
| `4:power_fet_rdson` | vector | improved | 0.000 | 1.000 | 0.000 | 1.000 | 11 | 2 |
| `7:temperature_derating` | vector | unchanged | 1.000 | 1.000 | 1.000 | 1.000 | 1 | 1 |
| `8:high_side_rdson` | vector | improved | 0.000 | 1.000 | 0.000 | 1.000 | 13 | 1 |
| `8:low_side_rdson` | vector | improved | 0.000 | 1.000 | 0.000 | 1.000 | 20 | 1 |
| `13:propagation_delay` | vector | unchanged | 0.000 | 0.000 | 0.000 | 0.000 | — | — |
| `14:device_type` | vector | regressed | 0.000 | 0.000 | 0.500 | 0.500 | 3 | 5 |
| `16:read_current` | vector | regressed | 1.000 | 1.000 | 1.000 | 1.000 | 3 | 6 |
| `16:supply_voltage` | vector | regressed | 1.000 | 1.000 | 1.000 | 1.000 | 1 | 2 |
| `22:shutdown_current` | vector | improved | 0.000 | 1.000 | 0.000 | 1.000 | 23 | 4 |
| `23:maximum_power_dissipation` | vector | regressed | 0.000 | 0.000 | 0.000 | 0.000 | 16 | 29 |
| `29:thermal_resistance` | vector | improved | 1.000 | 1.000 | 1.000 | 1.000 | 4 | 2 |
| `30:overvoltage_clamp` | vector | unchanged | 1.000 | 1.000 | 1.000 | 1.000 | 1 | 1 |
| `30:maximum_input_voltage` | vector | regressed | 0.000 | 0.000 | 0.000 | 0.000 | 13 | 27 |
| `32:pwm_input_resistors` | vector | improved | 0.000 | 1.000 | 0.000 | 1.000 | 43 | 3 |
| `42:supply_current_5v` | vector | improved | 0.000 | 1.000 | 0.000 | 1.000 | 37 | 2 |
| `46:overload_current_limit` | vector | regressed | 1.000 | 1.000 | 1.000 | 1.000 | 3 | 4 |
| `46:fast_trip_threshold` | vector | improved | 0.000 | 1.000 | 0.000 | 1.000 | 22 | 2 |
| `49:dropout_voltage` | vector | improved | 1.000 | 1.000 | 1.000 | 1.000 | 5 | 1 |
| `49:output_noise` | vector | improved | 1.000 | 1.000 | 1.000 | 1.000 | 7 | 1 |
| `70:device_type` | vector | unchanged | 1.000 | 1.000 | 1.000 | 1.000 | 1 | 1 |
| `70:output_capacitance` | vector | improved | 0.000 | 1.000 | 0.000 | 1.000 | 28 | 6 |
| `76:fuse_material_and_rating` | vector | regressed | 1.000 | 1.000 | 1.000 | 1.000 | 1 | 4 |
| `33:current_sense_gain` | vector | improved | 0.000 | 1.000 | 0.000 | 1.000 | 13 | 5 |
| `64:reset_io_characteristics` | vector | unchanged | 0.000 | 0.000 | 0.000 | 0.000 | — | — |
| `78:fault_flag_delay` | vector | improved | 0.000 | 1.000 | 0.000 | 1.000 | 24 | 6 |
| `78:fault_flag_clear` | vector | unchanged | 1.000 | 1.000 | 1.000 | 1.000 | 1 | 1 |
| `1:supply_current` | hybrid | improved | 1.000 | 1.000 | 1.000 | 1.000 | 6 | 1 |
| `4:quiescent_current` | hybrid | unchanged | 1.000 | 1.000 | 1.000 | 1.000 | 2 | 2 |
| `4:power_fet_rdson` | hybrid | improved | 1.000 | 1.000 | 1.000 | 1.000 | 5 | 2 |
| `7:temperature_derating` | hybrid | unchanged | 1.000 | 1.000 | 1.000 | 1.000 | 1 | 1 |
| `8:high_side_rdson` | hybrid | improved | 1.000 | 1.000 | 1.000 | 1.000 | 4 | 1 |
| `8:low_side_rdson` | hybrid | improved | 1.000 | 1.000 | 1.000 | 1.000 | 4 | 1 |
| `13:propagation_delay` | hybrid | unchanged | 0.000 | 0.000 | 0.000 | 0.000 | — | — |
| `14:device_type` | hybrid | unchanged | 0.000 | 0.000 | 0.500 | 0.500 | 5 | 5 |
| `16:read_current` | hybrid | regressed | 1.000 | 1.000 | 1.000 | 1.000 | 2 | 6 |
| `16:supply_voltage` | hybrid | improved | 0.000 | 1.000 | 0.000 | 1.000 | 19 | 2 |
| `22:shutdown_current` | hybrid | regressed | 1.000 | 1.000 | 1.000 | 1.000 | 3 | 4 |
| `23:maximum_power_dissipation` | hybrid | regressed | 0.000 | 0.000 | 0.000 | 0.000 | 19 | 31 |
| `29:thermal_resistance` | hybrid | regressed | 1.000 | 1.000 | 1.000 | 1.000 | 1 | 2 |
| `30:overvoltage_clamp` | hybrid | unchanged | 1.000 | 1.000 | 1.000 | 1.000 | 1 | 1 |
| `30:maximum_input_voltage` | hybrid | regressed | 1.000 | 0.000 | 1.000 | 0.000 | 4 | 23 |
| `32:pwm_input_resistors` | hybrid | improved | 1.000 | 1.000 | 1.000 | 1.000 | 6 | 3 |
| `42:supply_current_5v` | hybrid | improved | 1.000 | 1.000 | 1.000 | 1.000 | 9 | 2 |
| `46:overload_current_limit` | hybrid | regressed | 1.000 | 1.000 | 1.000 | 1.000 | 1 | 4 |
| `46:fast_trip_threshold` | hybrid | improved | 1.000 | 1.000 | 1.000 | 1.000 | 4 | 2 |
| `49:dropout_voltage` | hybrid | improved | 1.000 | 1.000 | 1.000 | 1.000 | 8 | 1 |
| `49:output_noise` | hybrid | improved | 0.000 | 1.000 | 0.000 | 1.000 | 27 | 1 |
| `70:device_type` | hybrid | unchanged | 1.000 | 1.000 | 1.000 | 1.000 | 1 | 1 |
| `70:output_capacitance` | hybrid | improved | 0.000 | 1.000 | 0.000 | 1.000 | 43 | 6 |
| `76:fuse_material_and_rating` | hybrid | regressed | 1.000 | 1.000 | 1.000 | 1.000 | 3 | 4 |
| `33:current_sense_gain` | hybrid | unchanged | 1.000 | 1.000 | 1.000 | 1.000 | 5 | 5 |
| `64:reset_io_characteristics` | hybrid | regressed | 0.000 | 0.000 | 0.000 | 0.000 | 18 | 35 |
| `78:fault_flag_delay` | hybrid | improved | 1.000 | 1.000 | 1.000 | 1.000 | 9 | 6 |
| `78:fault_flag_clear` | hybrid | unchanged | 1.000 | 1.000 | 1.000 | 1.000 | 1 | 1 |

Total comparisons: 84 (improved=35, regressed=27, unchanged=22)
