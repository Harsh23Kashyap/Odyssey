//! 9A-02 — TPC-H benchmark library entry point.
//!
//! This crate is the rebuild of the Level2/tpch-benchmark Rust harness from the
//! Harsh-authored Level1/datafusion-demo prototype. Phase 9A splits the work
//! into 15 sub-phases per `Level2/research/experiments/phase9a/9A-00-RECOVERY-BOOTSTRAP.md`.
//!
//! Public modules (filled in 9A-02..9A-09):
//!   - `config` — SessionConfig builder, `target_partitions=1` enforcement
//!   - `tables` — TPC-H schema (region, nation, supplier, customer, part, partsupp, orders, lineitem)
//!   - `tpch_queries` — the 5 representative queries (Q1, Q3, Q6, Q9, Q18)
//!   - `decorator` — per-operator timing extraction via DataFusion's `MetricsSet`
//!   - `run` — orchestration: warmups, iterations, per-run aggregation
//!   - `metrics_export` — per-run CSV writer (21-column schema, matches legacy)
//!   - `plan_index` — `plan_hash = SHA-256(EXPLAIN output)`
//!   - `validate` — output row count verification against TPC-H spec
//!
//! The 5 binaries (`tpch_catalog`, `tpch_explain`, `tpch_run`, `tpch_validate`,
//! `tpch_validate_instrumentation`) live in `src/bin/` and import from
//! this library.

pub mod config;
pub mod decorator;
pub mod metrics_export;
pub mod plan_index;
pub mod plan_walk;
pub mod run;
pub mod tables;
pub mod tpch_queries;
pub mod validate;
