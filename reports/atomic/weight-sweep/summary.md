# BM25/Vector RRF Weight × Reranker Sweep

Generated: 2026-09-21T12:46:12.334829+00:00
Split: tuning (test split is never run by the sweep)
Baseline: hybrid-50-50
Candidate limit: 50; concurrency: 1
Elasticsearch index: datasheet-agent-chunks-v2 (alias: datasheet-agent-chunks-current) — identical for every profile

## Profiles

| Label | Modes | Requested B:V (effective) | ES index@alias | Reqs | Failures | Isolation | Eval wall s | Report |
| --- | --- | --- | --- | ---: | ---: | ---: | ---: | --- |
| bm25-only | bm25 | 1.0:1.0 (N/A — single channel) | datasheet-agent-chunks-v2@datasheet-agent-chunks-current | 28 | 0 | 1.0000 | 17.6 | `reports/atomic/weight-sweep/bm25-only.md` |
| hybrid-50-50 | hybrid | 1.0:1.0 → 1.00:1.00 | datasheet-agent-chunks-v2@datasheet-agent-chunks-current | 28 | 0 | 1.0000 | 22.2 | `reports/atomic/weight-sweep/hybrid-50-50.md` |
| hybrid-70-30 | hybrid | 7.0:3.0 → 1.40:0.60 | datasheet-agent-chunks-v2@datasheet-agent-chunks-current | 28 | 0 | 1.0000 | 24.3 | `reports/atomic/weight-sweep/hybrid-70-30.md` |
| hybrid-80-20 | hybrid | 8.0:2.0 → 1.60:0.40 | datasheet-agent-chunks-v2@datasheet-agent-chunks-current | 28 | 0 | 1.0000 | 22.4 | `reports/atomic/weight-sweep/hybrid-80-20.md` |
| hybrid-90-10 | hybrid | 9.0:1.0 → 1.80:0.20 | datasheet-agent-chunks-v2@datasheet-agent-chunks-current | 28 | 0 | 1.0000 | 23.5 | `reports/atomic/weight-sweep/hybrid-90-10.md` |

## Leaderboards
### raw leaderboard (baseline: hybrid-50-50)

| Rank | Label | EH@5 | EH@10 | EH@20 | RS@5 | RS@10 | RS@20 | CR@5 | CR@10 | CR@20 | MRR | nDCG@10 | Lat P50 ms | Failures | Isolation | New req failures | Qualified |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| 1 | hybrid-90-10 | 0.696 | 0.839 | 0.839 | 0.679 | 0.821 | 0.821 | 0.696 | 0.819 | 0.839 | 0.563 | 0.622 | 221.2 | 0 | 1.0000 | 0 | yes |
| 2 | bm25-only | 0.714 | 0.839 | 0.839 | 0.714 | 0.821 | 0.821 | 0.684 | 0.824 | 0.839 | 0.556 | 0.621 | 133.4 | 0 | 1.0000 | 0 | yes |
| 3 | hybrid-80-20 | 0.696 | 0.839 | 0.875 | 0.679 | 0.821 | 0.857 | 0.696 | 0.819 | 0.875 | 0.516 | 0.584 | 211.0 | 0 | 1.0000 | 0 | yes |
| 4 | hybrid-70-30 | 0.732 | 0.839 | 0.911 | 0.714 | 0.821 | 0.893 | 0.732 | 0.819 | 0.906 | 0.498 | 0.569 | 225.1 | 0 | 1.0000 | 0 | yes |
| 5 | hybrid-50-50 | 0.750 | 0.839 | 0.946 | 0.750 | 0.821 | 0.929 | 0.750 | 0.814 | 0.923 | 0.472 | 0.549 | 214.2 | 0 | 1.0000 | 0 | yes |

**raw leader: hybrid-90-10**
- bm25-only: qualified (rank 2)
- hybrid-80-20: qualified (rank 3)
- hybrid-70-30: qualified (rank 4)
- hybrid-50-50: qualified (rank 5)

### rerank leaderboard (baseline: hybrid-50-50)

| Rank | Label | EH@5 | EH@10 | EH@20 | RS@5 | RS@10 | RS@20 | CR@5 | CR@10 | CR@20 | MRR | nDCG@10 | Lat P50 ms | Failures | Isolation | New req failures | Qualified |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| 1 | hybrid-50-50 | 0.804 | 0.964 | 1.000 | 0.786 | 0.964 | 1.000 | 0.786 | 0.923 | 0.957 | 0.573 | 0.651 | 345.5 | 0 | 1.0000 | 0 | yes |
| — | bm25-only | 0.857 | 0.911 | 0.911 | 0.857 | 0.893 | 0.893 | 0.857 | 0.880 | 0.895 | 0.645 | 0.699 | 287.7 | 0 | 1.0000 | 3 | no |
| — | hybrid-70-30 | 0.768 | 0.929 | 0.964 | 0.750 | 0.929 | 0.964 | 0.750 | 0.911 | 0.926 | 0.581 | 0.658 | 357.3 | 0 | 1.0000 | 1 | no |
| — | hybrid-80-20 | 0.875 | 0.929 | 0.964 | 0.857 | 0.929 | 0.964 | 0.857 | 0.911 | 0.926 | 0.614 | 0.683 | 356.8 | 0 | 1.0000 | 1 | no |
| — | hybrid-90-10 | 0.875 | 0.929 | 0.964 | 0.857 | 0.929 | 0.964 | 0.857 | 0.911 | 0.926 | 0.633 | 0.698 | 356.2 | 0 | 1.0000 | 1 | no |

**rerank leader: hybrid-50-50**
- bm25-only: disqualified — Evidence hit@10 0.911 < baseline 0.964; Requirement success@10 0.893 < baseline 0.964; 3 new requirement failure(s) vs baseline
- hybrid-70-30: disqualified — Evidence hit@10 0.929 < baseline 0.964; Requirement success@10 0.929 < baseline 0.964; 1 new requirement failure(s) vs baseline
- hybrid-80-20: disqualified — Evidence hit@10 0.929 < baseline 0.964; Requirement success@10 0.929 < baseline 0.964; 1 new requirement failure(s) vs baseline
- hybrid-90-10: disqualified — Evidence hit@10 0.929 < baseline 0.964; Requirement success@10 0.929 < baseline 0.964; 1 new requirement failure(s) vs baseline

## Rerank effect per profile (same weights, raw → +rerank)

| Label | Improved / regressed / unchanged | EH@10 raw→rerank | RS@10 raw→rerank | MRR raw→rerank | nDCG@10 raw→rerank |
| --- | --- | ---: | ---: | ---: | ---: |
| bm25-only | 10 / 7 / 11 | 0.839→0.911 | 0.821→0.893 | 0.556→0.645 | 0.621→0.699 |
| hybrid-50-50 | 13 / 8 / 7 | 0.839→0.964 | 0.821→0.964 | 0.472→0.573 | 0.549→0.651 |
| hybrid-70-30 | 11 / 8 / 9 | 0.839→0.929 | 0.821→0.929 | 0.498→0.581 | 0.569→0.658 |
| hybrid-80-20 | 9 / 7 / 12 | 0.839→0.929 | 0.821→0.929 | 0.516→0.614 | 0.584→0.683 |
| hybrid-90-10 | 8 / 7 / 13 | 0.839→0.929 | 0.821→0.929 | 0.563→0.633 | 0.622→0.698 |

## Per-case deltas vs baseline

### bm25-only — raw vs baseline

Improved 10 / regressed 11 / unchanged 7; new requirement failures: none

| Case | Class | First rank base→cand | EH@10 base→cand | RS@10 base→cand |
| --- | --- | --- | --- | --- |
| `13:propagation_delay` | regressed | 12→34 | 0.00→0.00 | 0→0 |
| `14:device_type` | regressed | 6→7 | 0.50→0.50 | 0→0 |
| `16:read_current` | regressed | 2→8 | 1.00→1.00 | 1→1 |
| `16:supply_voltage` | regressed | 19→44 | 0.00→0.00 | 0→0 |
| `1:supply_current` | improved | 2→1 | 1.00→1.00 | 1→1 |
| `22:shutdown_current` | improved | 3→1 | 1.00→1.00 | 1→1 |
| `23:maximum_power_dissipation` | regressed | 5→6 | 1.00→1.00 | 1→1 |
| `30:maximum_input_voltage` | improved | 4→2 | 1.00→1.00 | 1→1 |
| `33:current_sense_gain` | improved | 3→2 | 1.00→1.00 | 1→1 |
| `42:supply_current_5v` | improved | 4→1 | 1.00→1.00 | 1→1 |
| `46:fast_trip_threshold` | improved | 3→1 | 1.00→1.00 | 1→1 |
| `46:overload_current_limit` | regressed | 1→2 | 1.00→1.00 | 1→1 |
| `49:dropout_voltage` | regressed | 3→4 | 1.00→1.00 | 1→1 |
| `49:output_noise` | regressed | 12→26 | 0.00→0.00 | 0→0 |
| `4:power_fet_rdson` | improved | 5→2 | 1.00→1.00 | 1→1 |
| `4:quiescent_current` | improved | 2→1 | 1.00→1.00 | 1→1 |
| `64:reset_io_characteristics` | improved | 8→5 | 1.00→1.00 | 1→1 |
| `70:device_type` | regressed | 1→2 | 1.00→1.00 | 1→1 |
| `70:output_capacitance` | regressed | 42→— | 0.00→0.00 | 0→0 |
| `76:fuse_material_and_rating` | regressed | 3→10 | 1.00→1.00 | 1→1 |
| `78:fault_flag_delay` | improved | 8→2 | 1.00→1.00 | 1→1 |

### bm25-only — rerank vs baseline

Improved 8 / regressed 5 / unchanged 15; new requirement failures: 14:device_type, 16:supply_voltage, 70:output_capacitance

| Case | Class | First rank base→cand | EH@10 base→cand | RS@10 base→cand |
| --- | --- | --- | --- | --- |
| `13:propagation_delay` | improved | 3→1 | 1.00→1.00 | 1→1 |
| `14:device_type` | regressed | 5→7 | 1.00→0.50 | 1→0 |
| `16:read_current` | regressed | 3→4 | 1.00→1.00 | 1→1 |
| `16:supply_voltage` | regressed | 3→23 | 1.00→0.00 | 1→0 |
| `22:shutdown_current` | improved | 6→2 | 1.00→1.00 | 1→1 |
| `30:maximum_input_voltage` | improved | 6→4 | 1.00→1.00 | 1→1 |
| `33:current_sense_gain` | improved | 5→3 | 1.00→1.00 | 1→1 |
| `4:power_fet_rdson` | improved | 2→1 | 1.00→1.00 | 1→1 |
| `4:quiescent_current` | improved | 3→1 | 1.00→1.00 | 1→1 |
| `64:reset_io_characteristics` | improved | 19→9 | 0.00→1.00 | 0→1 |
| `70:output_capacitance` | regressed | 9→— | 1.00→0.00 | 1→0 |
| `76:fuse_material_and_rating` | regressed | 3→4 | 1.00→1.00 | 1→1 |
| `78:fault_flag_delay` | improved | 7→3 | 1.00→1.00 | 1→1 |

### hybrid-70-30 — raw vs baseline

Improved 7 / regressed 5 / unchanged 16; new requirement failures: none

| Case | Class | First rank base→cand | EH@10 base→cand | RS@10 base→cand |
| --- | --- | --- | --- | --- |
| `13:propagation_delay` | regressed | 12→17 | 0.00→0.00 | 0→0 |
| `14:device_type` | improved | 6→3 | 0.50→0.50 | 0→0 |
| `16:read_current` | regressed | 2→6 | 1.00→1.00 | 1→1 |
| `16:supply_voltage` | regressed | 19→49 | 0.00→0.00 | 0→0 |
| `1:supply_current` | improved | 2→1 | 1.00→1.00 | 1→1 |
| `30:maximum_input_voltage` | improved | 4→3 | 1.00→1.00 | 1→1 |
| `33:current_sense_gain` | improved | 3→2 | 1.00→1.00 | 1→1 |
| `42:supply_current_5v` | improved | 4→2 | 1.00→1.00 | 1→1 |
| `4:power_fet_rdson` | improved | 5→4 | 1.00→1.00 | 1→1 |
| `70:output_capacitance` | regressed | 42→— | 0.00→0.00 | 0→0 |
| `76:fuse_material_and_rating` | regressed | 3→8 | 1.00→1.00 | 1→1 |
| `78:fault_flag_delay` | improved | 8→4 | 1.00→1.00 | 1→1 |

### hybrid-70-30 — rerank vs baseline

Improved 5 / regressed 5 / unchanged 18; new requirement failures: 70:output_capacitance

| Case | Class | First rank base→cand | EH@10 base→cand | RS@10 base→cand |
| --- | --- | --- | --- | --- |
| `13:propagation_delay` | improved | 3→1 | 1.00→1.00 | 1→1 |
| `16:read_current` | regressed | 3→6 | 1.00→1.00 | 1→1 |
| `22:shutdown_current` | regressed | 6→7 | 1.00→1.00 | 1→1 |
| `30:maximum_input_voltage` | improved | 6→5 | 1.00→1.00 | 1→1 |
| `33:current_sense_gain` | improved | 5→3 | 1.00→1.00 | 1→1 |
| `4:power_fet_rdson` | regressed | 2→3 | 1.00→1.00 | 1→1 |
| `64:reset_io_characteristics` | improved | 19→15 | 0.00→0.00 | 0→0 |
| `70:output_capacitance` | regressed | 9→— | 1.00→0.00 | 1→0 |
| `76:fuse_material_and_rating` | regressed | 3→6 | 1.00→1.00 | 1→1 |
| `78:fault_flag_delay` | improved | 7→6 | 1.00→1.00 | 1→1 |

### hybrid-80-20 — raw vs baseline

Improved 10 / regressed 9 / unchanged 9; new requirement failures: none

| Case | Class | First rank base→cand | EH@10 base→cand | RS@10 base→cand |
| --- | --- | --- | --- | --- |
| `13:propagation_delay` | regressed | 12→24 | 0.00→0.00 | 0→0 |
| `14:device_type` | improved | 6→3 | 0.50→0.50 | 0→0 |
| `16:read_current` | regressed | 2→6 | 1.00→1.00 | 1→1 |
| `16:supply_voltage` | regressed | 19→49 | 0.00→0.00 | 0→0 |
| `1:supply_current` | improved | 2→1 | 1.00→1.00 | 1→1 |
| `22:shutdown_current` | improved | 3→2 | 1.00→1.00 | 1→1 |
| `23:maximum_power_dissipation` | regressed | 5→6 | 1.00→1.00 | 1→1 |
| `30:maximum_input_voltage` | improved | 4→2 | 1.00→1.00 | 1→1 |
| `33:current_sense_gain` | improved | 3→2 | 1.00→1.00 | 1→1 |
| `42:supply_current_5v` | improved | 4→2 | 1.00→1.00 | 1→1 |
| `46:fast_trip_threshold` | improved | 3→2 | 1.00→1.00 | 1→1 |
| `46:overload_current_limit` | regressed | 1→2 | 1.00→1.00 | 1→1 |
| `49:dropout_voltage` | regressed | 3→4 | 1.00→1.00 | 1→1 |
| `49:output_noise` | regressed | 12→16 | 0.00→0.00 | 0→0 |
| `4:power_fet_rdson` | improved | 5→3 | 1.00→1.00 | 1→1 |
| `4:quiescent_current` | improved | 2→1 | 1.00→1.00 | 1→1 |
| `70:output_capacitance` | regressed | 42→— | 0.00→0.00 | 0→0 |
| `76:fuse_material_and_rating` | regressed | 3→8 | 1.00→1.00 | 1→1 |
| `78:fault_flag_delay` | improved | 8→3 | 1.00→1.00 | 1→1 |

### hybrid-80-20 — rerank vs baseline

Improved 8 / regressed 4 / unchanged 16; new requirement failures: 70:output_capacitance

| Case | Class | First rank base→cand | EH@10 base→cand | RS@10 base→cand |
| --- | --- | --- | --- | --- |
| `13:propagation_delay` | improved | 3→1 | 1.00→1.00 | 1→1 |
| `14:device_type` | improved | 5→4 | 1.00→1.00 | 1→1 |
| `16:read_current` | regressed | 3→7 | 1.00→1.00 | 1→1 |
| `22:shutdown_current` | improved | 6→4 | 1.00→1.00 | 1→1 |
| `30:maximum_input_voltage` | improved | 6→4 | 1.00→1.00 | 1→1 |
| `33:current_sense_gain` | improved | 5→3 | 1.00→1.00 | 1→1 |
| `4:power_fet_rdson` | regressed | 2→3 | 1.00→1.00 | 1→1 |
| `4:quiescent_current` | improved | 3→1 | 1.00→1.00 | 1→1 |
| `64:reset_io_characteristics` | improved | 19→14 | 0.00→0.00 | 0→0 |
| `70:output_capacitance` | regressed | 9→— | 1.00→0.00 | 1→0 |
| `76:fuse_material_and_rating` | regressed | 3→5 | 1.00→1.00 | 1→1 |
| `78:fault_flag_delay` | improved | 7→5 | 1.00→1.00 | 1→1 |

### hybrid-90-10 — raw vs baseline

Improved 11 / regressed 9 / unchanged 8; new requirement failures: none

| Case | Class | First rank base→cand | EH@10 base→cand | RS@10 base→cand |
| --- | --- | --- | --- | --- |
| `13:propagation_delay` | regressed | 12→33 | 0.00→0.00 | 0→0 |
| `14:device_type` | improved | 6→3 | 0.50→0.50 | 0→0 |
| `16:read_current` | regressed | 2→8 | 1.00→1.00 | 1→1 |
| `16:supply_voltage` | regressed | 19→49 | 0.00→0.00 | 0→0 |
| `1:supply_current` | improved | 2→1 | 1.00→1.00 | 1→1 |
| `22:shutdown_current` | improved | 3→1 | 1.00→1.00 | 1→1 |
| `23:maximum_power_dissipation` | regressed | 5→6 | 1.00→1.00 | 1→1 |
| `30:maximum_input_voltage` | improved | 4→2 | 1.00→1.00 | 1→1 |
| `33:current_sense_gain` | improved | 3→2 | 1.00→1.00 | 1→1 |
| `42:supply_current_5v` | improved | 4→1 | 1.00→1.00 | 1→1 |
| `46:fast_trip_threshold` | improved | 3→2 | 1.00→1.00 | 1→1 |
| `46:overload_current_limit` | regressed | 1→2 | 1.00→1.00 | 1→1 |
| `49:dropout_voltage` | regressed | 3→4 | 1.00→1.00 | 1→1 |
| `49:output_noise` | regressed | 12→22 | 0.00→0.00 | 0→0 |
| `4:power_fet_rdson` | improved | 5→2 | 1.00→1.00 | 1→1 |
| `4:quiescent_current` | improved | 2→1 | 1.00→1.00 | 1→1 |
| `64:reset_io_characteristics` | improved | 8→6 | 1.00→1.00 | 1→1 |
| `70:output_capacitance` | regressed | 42→— | 0.00→0.00 | 0→0 |
| `76:fuse_material_and_rating` | regressed | 3→8 | 1.00→1.00 | 1→1 |
| `78:fault_flag_delay` | improved | 8→2 | 1.00→1.00 | 1→1 |

### hybrid-90-10 — rerank vs baseline

Improved 8 / regressed 3 / unchanged 17; new requirement failures: 70:output_capacitance

| Case | Class | First rank base→cand | EH@10 base→cand | RS@10 base→cand |
| --- | --- | --- | --- | --- |
| `13:propagation_delay` | improved | 3→1 | 1.00→1.00 | 1→1 |
| `14:device_type` | improved | 5→4 | 1.00→1.00 | 1→1 |
| `16:read_current` | regressed | 3→9 | 1.00→1.00 | 1→1 |
| `22:shutdown_current` | improved | 6→2 | 1.00→1.00 | 1→1 |
| `30:maximum_input_voltage` | improved | 6→4 | 1.00→1.00 | 1→1 |
| `33:current_sense_gain` | improved | 5→3 | 1.00→1.00 | 1→1 |
| `4:quiescent_current` | improved | 3→1 | 1.00→1.00 | 1→1 |
| `64:reset_io_characteristics` | improved | 19→12 | 0.00→0.00 | 0→0 |
| `70:output_capacitance` | regressed | 9→— | 1.00→0.00 | 1→0 |
| `76:fuse_material_and_rating` | regressed | 3→5 | 1.00→1.00 | 1→1 |
| `78:fault_flag_delay` | improved | 7→3 | 1.00→1.00 | 1→1 |

## Per-profile report paths

- bm25-only: `reports/atomic/weight-sweep/bm25-only.json` / `reports/atomic/weight-sweep/bm25-only.md`
- hybrid-50-50: `reports/atomic/weight-sweep/hybrid-50-50.json` / `reports/atomic/weight-sweep/hybrid-50-50.md`
- hybrid-70-30: `reports/atomic/weight-sweep/hybrid-70-30.json` / `reports/atomic/weight-sweep/hybrid-70-30.md`
- hybrid-80-20: `reports/atomic/weight-sweep/hybrid-80-20.json` / `reports/atomic/weight-sweep/hybrid-80-20.md`
- hybrid-90-10: `reports/atomic/weight-sweep/hybrid-90-10.json` / `reports/atomic/weight-sweep/hybrid-90-10.md`

Per-profile reports keep the category/format/scope group breakdowns and the per-case rerank comparison table; the summary only layers cross-profile views.
