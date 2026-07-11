# Handoff
> Written: 2026-07-05 01:06 | Branch: main | Dir: University of Edinburgh (Level2 project)

## Goal

Build a DataFusion operator-level runtime cost model validated on five TPC-H queries (Q1, Q6, Q3, Q9, Q18), SF1–SF20, using instrumented timings and ridge/linear regression. Phases 0–2 are complete; Phase 3 (instrument DataFusion) is next.

## Current state

- **Done:** Phases 0 (literature/design), 1 (TPC-H datasets + automation), 2 (metrics study + instrumentation design). See **`Level2/MASTER-STUDY-GUIDE.md`** for full study content.
- **In progress:** Nothing active.
- **Blocked:** None for Phase 3 start.

## Decisions made

| Decision | Why | Alternatives rejected |
|----------|-----|----------------------|
| Five queries Q1,Q6,Q3,Q9,Q18 | Boncz/Odyssey §6 | Full 22-query suite (too heavy) |
| No OREC paper; integrated summary | Not in mentor materials | Blocking Phase 0 |
| tpchgen-cli + Snappy Parquet | Fast, DF-compatible | dbgen CSV, DuckDB gen |
| CSV timing export | Level 1 ridge pipeline | JSON-only |
| Decorator instrumentation | Minimal fork diff | Edit every operator |
| Reuse DF 50 Parquet scan metrics | Already has `time_elapsed_scanning_total` | Custom Read hooks first |
| Rust tpch-benchmark tools | pyarrow broken on Py3.14 | Python catalog scripts |

## Open questions

- [ ] M1: Was “OREC” a specific paper or methodology shorthand?
- [ ] Decode: split `time_elapsed_processing` or accept combined Scan+Decode?
- [ ] Phase 4: enforce single-threaded Tokio before benchmarks?

## Blockers & dependencies

| What | Who/Where | Status |
|------|-----------|--------|
| M1 OREC confirm | Mentor | optional |
| DF fork for Phase 3 | Self | not started |

## Environment

- **Branch:** main
- **Uncommitted:** Level2/research/, tpch-benchmark/, deliverables/, rules, HANDOFF, MASTER-STUDY-GUIDE (not committed unless user asks)
- **Recent commits:** f75014c Level2 roadmap; Level1 archive
- **Build:** `cargo build --release --manifest-path Level2/tpch-benchmark/Cargo.toml` — passes
- **Tests:** tpch-validate all SFs PASS

## What worked

- `MASTER-STUDY-GUIDE.md` as single study doc
- `tpch-explain` + SF1 captures before design
- tpchgen-cli generation (~19 GB in minutes)

## What didn't work

- OREC paper search — no such paper in repo
- `elapsed_compute` only for wall time — misses repartition `fetch_time`
- pyarrow on Python 3.14

## Commands

```bash
# Study (read this first)
open Level2/MASTER-STUDY-GUIDE.md

# Regenerate datasets
./Level2/research/automation/dataset_generation/generate_datasets.sh

# EXPLAIN capture
./Level2/research/automation/benchmarking/capture_explain.sh 1

# Build tools
cargo build --release --manifest-path Level2/tpch-benchmark/Cargo.toml
```

## Key files

| File | Why It Matters |
|------|----------------|
| `Level2/MASTER-STUDY-GUIDE.md` | **Single study doc — Phases 0–2** |
| `Level2/tpch-benchmark/` | catalog, validate, explain binaries |
| `Level2/research/tpch/datasets/` | SF1–SF20 Parquet (~19 GB) |
| `Level2/research/datafusion/instrumentation/instrumentation-design.md` | Phase 3 blueprint |
| `Level2/tracker/progress-tracker.md` | Checkbox tracker |

## External links

None.

## Memory snapshot

None.

## Persistent context

- Knowledge graph: `.claude/knowledge_graph.md` (if exists)
- Roadmap: `Level2/roadmap/datafusion-cost-model-research-roadmap.md`

## Next steps

1. Phase 3.0 — export built-in `MetricsSet` to CSV in `tpch-benchmark` — verify: Q1 SF1 produces `operator_timings.csv`
2. Phase 3.1 — fork DataFusion 50.3.0; implement `InstrumentedExec` — verify: wall times on RepartitionExec
3. Phase 3.2 — Write timer + implement `verify_instrumentation.sh` sum check — verify: within 5% of collect() wall
