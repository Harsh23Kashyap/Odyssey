//! 9A-06 — Run orchestration: warmups + iterations + per-run aggregation.
//!
//! Wires together config (9A-02), tables (9A-03), queries (9A-04),
//! decorator (9A-05), plan_index (9A-08), validate (9A-09), and
//! metrics_export (9A-07). The orchestration pattern is adapted from
//! `Level1/datafusion-demo/src/bin/benchmark_runner.rs` (the Jun 14
//! Harsh-authored prototype).
//!
//! Per the 9A-00 plan: 2 warmups + 10 timed iterations per cell; the
//! CV-based decision in the v3 plan AWS-6.5 will adjust N at runtime.

use std::time::{Instant, SystemTime, UNIX_EPOCH};

use anyhow::Result;
use datafusion::arrow::util::pretty::pretty_format_batches;
use datafusion::prelude::*;

use crate::config::build_session_context;
use crate::decorator::OperatorTiming;
use crate::metrics_export::{write_per_run_csv, PerRunCsv, row_from_operator_timing};
use crate::plan_index::{explain_and_hash, plan_hash_from_explain_text};
use crate::tables::{register_tpch_tables, TPC_H_TABLES};
use crate::tpch_queries::sql_for;

/// Default per-cell protocol. 9A-00 §5.
pub const DEFAULT_WARMUPS: usize = 2;
pub const DEFAULT_TIMED_ITERATIONS: usize = 10;

/// Per-cell summary statistics across `iterations` timed runs.
#[derive(Debug, Clone)]
pub struct CellRunSummary {
    pub query_id: String,
    pub scale_factor: u32,
    pub plan_hash: u64,
    pub warmup_ms: Vec<f64>,
    pub timed_ms: Vec<f64>,
    pub mean_ms: f64,
    pub median_ms: f64,
    pub stddev_ms: f64,
    pub min_ms: f64,
    pub max_ms: f64,
    pub p95_ms: f64,
    pub cv: f64,
    pub output_rows: u64,
    pub success: bool,
}

/// Run the standard 2-warmup + 10-iteration protocol on a single cell
/// (one query at one scale factor).
pub async fn run_cell(
    query_id: &str,
    scale_factor: u32,
    dataset_root: &std::path::Path,
    warmups: usize,
    iterations: usize,
) -> Result<CellRunSummary> {
    let sql = sql_for(query_id)
        .ok_or_else(|| anyhow::anyhow!("unknown query id: {query_id}"))?;

    let ctx = build_session_context();
    let registered = register_tpch_tables(&ctx, dataset_root).await?;
    if registered == 0 {
        anyhow::bail!(
            "no TPC-H tables registered from {} (looked for {} Parquet files)",
            dataset_root.display(),
            TPC_H_TABLES.len()
        );
    }

    // Compute plan_hash once per (query, schema). The hash is stable
    // across runs as long as the schema and SQL don't change.
    let (explain_text, plan_hash) = explain_and_hash(&ctx, sql).await?;
    let _ = explain_text; // retained for debugging

    // Warmups
    let mut warmup_ms = Vec::with_capacity(warmups);
    for i in 0..warmups {
        let start = Instant::now();
        let _ = ctx.sql(sql).await?.collect().await?;
        let elapsed_ms = start.elapsed().as_secs_f64() * 1000.0;
        warmup_ms.push(elapsed_ms);
        let _ = i;
    }

    // Timed iterations
    let mut timed_ms = Vec::with_capacity(iterations);
    let mut last_output_rows: u64 = 0;
    let mut success = true;
    for _ in 0..iterations {
        let start = Instant::now();
        match ctx.sql(sql).await {
            Ok(df) => match df.collect().await {
                Ok(batches) => {
                    let elapsed_ms = start.elapsed().as_secs_f64() * 1000.0;
                    timed_ms.push(elapsed_ms);
                    last_output_rows = batches.iter().map(|b| b.num_rows() as u64).sum();
                }
                Err(e) => {
                    eprintln!("collect failed: {e}");
                    timed_ms.push(start.elapsed().as_secs_f64() * 1000.0);
                    success = false;
                }
            },
            Err(e) => {
                eprintln!("sql failed: {e}");
                timed_ms.push(start.elapsed().as_secs_f64() * 1000.0);
                success = false;
            }
        }
    }

    let mean = mean(&timed_ms);
    let median = median(&timed_ms);
    let stddev = stddev(&timed_ms);
    let min = timed_ms.iter().cloned().fold(f64::INFINITY, f64::min);
    let max = timed_ms.iter().cloned().fold(f64::NEG_INFINITY, f64::max);
    let p95 = percentile(&timed_ms, 0.95);
    let cv = if mean > 0.0 { stddev / mean } else { 0.0 };

    Ok(CellRunSummary {
        query_id: query_id.to_string(),
        scale_factor,
        plan_hash,
        warmup_ms,
        timed_ms,
        mean_ms: mean,
        median_ms: median,
        stddev_ms: stddev,
        min_ms: min,
        max_ms: max,
        p95_ms: p95,
        cv,
        output_rows: last_output_rows,
        success,
    })
}

fn mean(values: &[f64]) -> f64 {
    if values.is_empty() {
        0.0
    } else {
        values.iter().sum::<f64>() / values.len() as f64
    }
}

fn median(values: &[f64]) -> f64 {
    if values.is_empty() {
        return 0.0;
    }
    let mut sorted = values.to_vec();
    sorted.sort_by(|a, b| a.total_cmp(b));
    let mid = sorted.len() / 2;
    if sorted.len() % 2 == 0 {
        (sorted[mid - 1] + sorted[mid]) / 2.0
    } else {
        sorted[mid]
    }
}

fn stddev(values: &[f64]) -> f64 {
    if values.len() < 2 {
        return 0.0;
    }
    let avg = mean(values);
    let variance = values.iter().map(|v| (v - avg).powi(2)).sum::<f64>() / (values.len() as f64 - 1.0);
    variance.sqrt()
}

fn percentile(values: &[f64], pct: f64) -> f64 {
    if values.is_empty() {
        return 0.0;
    }
    let mut sorted = values.to_vec();
    sorted.sort_by(|a, b| a.total_cmp(b));
    let index = ((sorted.len() - 1) as f64 * pct).ceil() as usize;
    sorted[index.min(sorted.len() - 1)]
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn mean_handles_empty() {
        assert_eq!(mean(&[]), 0.0);
    }

    #[test]
    fn median_odd() {
        assert_eq!(median(&[1.0, 2.0, 3.0]), 2.0);
    }

    #[test]
    fn median_even() {
        assert_eq!(median(&[1.0, 2.0, 3.0, 4.0]), 2.5);
    }
}
