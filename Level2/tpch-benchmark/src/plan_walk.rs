//! 9A-16 — ExecutionPlan tree walk + per-operator metrics collection.
//!
//! After a query executes, the DataFusion `ExecutionPlan` carries a
//! per-partition `MetricsSet` on each operator node. Walking the tree
//! and aggregating gives us the per-operator `read` (DataSourceExec)
//! and `processing` (HashJoinExec, AggregateExec, RepartitionExec,
//! FilterExec, ProjectionExec, CoalesceBatchesExec) times the
//! published cost model uses.
//!
//! Reference: `Level1/datafusion-demo/src/bin/benchmark_runner.rs`
//! for the orchestration pattern; DataFusion 50.3.0
//! `physical_plan::ExecutionPlanVisitor` for the tree walk.
//!
//! ## Post-review fixes (consult-kiro 2026-08-26)
//!
//! The original 9A-16 first pass had three issues that were flagged
//! by gpt-5.3-codex in the /consult-kiro review (the only model that
//! completed a full review within the 60 s idle timeout). All three
//! are addressed here:
//!
//! 1. **`sum_elapsed_compute` was double-counting.** The earlier
//!    implementation matched both `MetricValue::ElapsedCompute` AND
//!    `MetricValue::Time { time, .. }` and added them. In DataFusion
//!    50.3.0, `elapsed_compute` is exposed as the dedicated enum
//!    variant `MetricValue::ElapsedCompute(Time)`, NOT as a
//!    `Time`-typed metric with name `"elapsed_compute"`. The
//!    first-pass code summed BOTH the enum variant AND every
//!    `Time`-typed metric, which double-counted (the other
//!    `Time`-typed metrics like `time_elapsed_scanning_total` and
//!    `time_elapsed_processing_total` are SUBSETS of `elapsed_compute`).
//!    The fix uses `MetricsSet::elapsed_compute() -> Option<usize>`,
//!    the dedicated helper that sums only `MetricValue::ElapsedCompute`
//!    metrics across partitions.
//!
//! 2. **Operator classification was substring-based.** The earlier
//!    `reduce_to_model_features` did `n.contains("datasourceexec") ||
//!    n.contains("parquet") || ...` which is brittle across DataFusion
//!    versions and silently misclassifies non-scan operators whose
//!    name happens to contain those substrings. The fix classifies at
//!    visit time using `as_any().is::<DataSourceExec>()` (the
//!    type-based downcast), and stores the typed category in
//!    `OpMetrics`.
//!
//! 3. **`plan_hash` was being passed the Debug-format string of the
//!    physical plan.** The function name `plan_hash_from_explain_text`
//!    suggests EXPLAIN-based hashing, but the call site was passing
//!    `format!("{physical_plan:?}")`. The fix calls `df.explain()`
//!    before execution (so it has no runtime metrics, just the
//!    stable plan shape) and hashes that.

use std::collections::HashMap;
use std::sync::Arc;

use datafusion::error::{DataFusionError, Result};
use datafusion::physical_plan::metrics::MetricsSet;
use datafusion::physical_plan::{ExecutionPlan, ExecutionPlanVisitor};
use datafusion::prelude::*;

/// Operator category for cost-model feature reduction.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub enum OpCategory {
    /// A data-source / scan exec (e.g. `DataSourceExec` for Parquet/CSV/JSON).
    /// All `elapsed_compute` time for this category contributes to `read_ns`.
    Read,
    /// Everything else (joins, aggregates, filters, projections, sorts,
    /// repartitions, coalesce-batches, output, …). All `elapsed_compute`
    /// time for this category contributes to `processing_ns`.
    #[default]
    Processing,
}

/// One row of the per-cell modeling dataset (Phase 6 fit input).
#[derive(Debug, Clone)]
pub struct CellMetrics {
    pub query_id: String,
    pub scale_factor: u32,
    pub wall_ns: u64,
    pub read_ns: u64,        // sum of `elapsed_compute` from DataSourceExec partitions
    pub processing_ns: u64, // sum of `elapsed_compute` from join/aggregate/repartition/filter/projection/coalesce partitions
    pub output_rows: u64,
    pub plan_hash: u64,
}

/// Per-operator metric map keyed by operator name + typed category.
#[derive(Debug, Default)]
pub struct OpMetrics {
    pub name: String,
    pub category: OpCategory,
    pub elapsed_compute_ns: u64, // sum across partitions
}

/// Walk an `ExecutionPlan` and collect `elapsed_compute` per operator
/// (summed across partitions). This is the best-effort extraction;
/// DataFusion 50.3.0's `MetricsSet::iter()` yields individual metrics
/// without operator name, so we walk the plan tree to know which
/// operator the metrics belong to.
pub fn collect_per_operator_metrics(plan: &dyn ExecutionPlan) -> Result<Vec<OpMetrics>> {
    let mut visitor = OpMetricsVisitor::default();
    datafusion::physical_plan::accept(plan, &mut visitor)
        .map_err(|e: DataFusionError| e)?;
    Ok(visitor.into_ops())
}

#[derive(Default)]
struct OpMetricsVisitor {
    ops: Vec<OpMetrics>,
}

impl OpMetricsVisitor {
    fn into_ops(self) -> Vec<OpMetrics> {
        self.ops
    }

    fn sum_for_category(metrics: &MetricsSet, category: OpCategory) -> u64 {
        // Per-operator metric aggregation depends on operator category,
        // because DataFusion 50.3.0 uses different metric types for
        // scan vs. compute operators:
        //
        // - `DataSourceExec` (scan, category=Read) records
        //   `time_elapsed_scanning_total` as a `Time`-typed metric
        //   (via `MetricBuilder::new(metrics).subset_time("time_elapsed_scanning_total", partition)`).
        //   It does NOT record `elapsed_compute` for scans.
        //
        // - All other operators (joins, aggregates, filters, projections,
        //   sorts, repartitions, etc., category=Processing) record
        //   `elapsed_compute` as `MetricValue::ElapsedCompute(Time)`
        //   (via `BaselineMetrics::elapsed_compute()`).
        //
        // This is the metric split documented in the published paper
        // (`Level2/research/SYNTHETIC_DO_NOT_USE/paper/equations.md`):
        //
        //   | `DataSourceExec` | scan phase | `time_elapsed_scanning_total` |
        //   | `AggregateExec` | aggregate  | `elapsed_compute`             |
        //   | `FilterExec`    | filter     | `elapsed_compute`             |
        //   | `ProjectionExec`| project    | `elapsed_compute`             |
        //
        // The published model used this exact split; the synthetic data
        // was built around it. The real refit follows the same convention.
        match category {
            OpCategory::Read => {
                // `sum_by_name("time_elapsed_scanning_total")` works
                // because that helper DOES include `Time`-typed metrics
                // in its filter (unlike `elapsed_compute` which is an
                // enum variant and is excluded).
                if let Some(mv) = metrics.sum_by_name("time_elapsed_scanning_total") {
                    use datafusion::physical_plan::metrics::MetricValue;
                    if let MetricValue::Time { time, .. } = mv {
                        return time.value() as u64;
                    }
                }
                0
            }
            OpCategory::Processing => {
                // `MetricsSet::elapsed_compute() -> Option<usize>` is the
                // dedicated helper that sums `MetricValue::ElapsedCompute(_)`,
                // partition-summed.
                metrics.elapsed_compute().unwrap_or(0) as u64
            }
        }
    }
}

impl ExecutionPlanVisitor for OpMetricsVisitor {
    type Error = DataFusionError;

    fn pre_visit(&mut self, plan: &dyn ExecutionPlan) -> Result<bool, Self::Error> {
        // Classify at visit time using type-based downcast, NOT string
        // matching on `plan.name()`. This is robust across DataFusion
        // version bumps (operator display names occasionally change).
        let is_data_source =
            plan.as_any()
                .is::<datafusion::datasource::source::DataSourceExec>();
        let category = if is_data_source {
            OpCategory::Read
        } else {
            OpCategory::Processing
        };

        if let Some(metrics) = plan.metrics() {
            let elapsed = Self::sum_for_category(&metrics, category);
            if elapsed > 0 {
                self.ops.push(OpMetrics {
                    name: plan.name().to_string(),
                    category,
                    elapsed_compute_ns: elapsed,
                });
            }
        }
        Ok(true)
    }
}

/// Reduce per-operator metrics into the two model features:
/// `read_ns` (DataSourceExec) and `processing_ns` (everything else).
/// The category is set at visit time; this function just sums.
pub fn reduce_to_model_features(ops: &[OpMetrics]) -> (u64, u64) {
    let mut read_ns: u64 = 0;
    let mut processing_ns: u64 = 0;
    for op in ops {
        match op.category {
            OpCategory::Read => {
                read_ns = read_ns.saturating_add(op.elapsed_compute_ns);
            }
            OpCategory::Processing => {
                processing_ns = processing_ns.saturating_add(op.elapsed_compute_ns);
            }
        }
    }
    (read_ns, processing_ns)
}

/// Run a query, collect per-cell metrics, return `CellMetrics`.
///
/// This is the 9A-16 entry point: it runs the query once (after
/// warmups), executes the physical plan, walks the tree, and
/// reduces to the two model features.
pub async fn run_cell_with_metrics(
    ctx: &SessionContext,
    query_id: &str,
    scale_factor: u32,
    warmups: usize,
) -> Result<CellMetrics> {
    use std::time::Instant;
    let sql = crate::tpch_queries::sql_for(query_id)
        .ok_or_else(|| DataFusionError::Plan(format!("unknown query id: {query_id}")))?;

    // Warmups
    for _ in 0..warmups {
        let df = ctx.sql(sql).await?;
        let _ = df.collect().await?;
    }

    // The "timed" iteration.
    // 1. Get EXPLAIN text BEFORE execution (stable, no metrics) and hash it.
    //    This is the per-cell plan_hash that downstream stability checks
    //    use to compare plans across environments.
    let df = ctx.sql(sql).await?;
    let explain_batches = df.clone().explain(false, false)?.collect().await?;
    let explain_text =
        datafusion::arrow::util::pretty::pretty_format_batches(&explain_batches)
            .map(|s| s.to_string())
            .unwrap_or_default();
    let plan_hash = crate::plan_index::plan_hash_from_explain_text(&explain_text);

    // 2. Execute and time the physical plan.
    let physical_plan = df.create_physical_plan().await?;
    let task_ctx = ctx.state().task_ctx().clone();
    let start = Instant::now();
    let batches = datafusion::physical_plan::collect(physical_plan.clone(), task_ctx).await?;
    let wall_ns = start.elapsed().as_nanos() as u64;

    // 3. Walk the tree, collect per-operator metrics, reduce to model features.
    let ops = collect_per_operator_metrics(physical_plan.as_ref())?;
    let (read_ns, processing_ns) = reduce_to_model_features(&ops);

    let total_rows: usize = batches.iter().map(|b| b.num_rows()).sum();

    Ok(CellMetrics {
        query_id: query_id.to_string(),
        scale_factor,
        wall_ns,
        read_ns,
        processing_ns,
        output_rows: total_rows as u64,
        plan_hash,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn op_metrics_reducer_handles_datasourceexec_and_others() {
        let ops = vec![
            OpMetrics { name: "DataSourceExec".to_string(), category: OpCategory::Read, elapsed_compute_ns: 1000 },
            OpMetrics { name: "HashJoinExec".to_string(),   category: OpCategory::Processing, elapsed_compute_ns: 500 },
            OpMetrics { name: "AggregateExec".to_string(),  category: OpCategory::Processing, elapsed_compute_ns: 300 },
            OpMetrics { name: "ProjectionExec".to_string(), category: OpCategory::Processing, elapsed_compute_ns: 200 },
        ];
        let (read, proc) = reduce_to_model_features(&ops);
        assert_eq!(read, 1000);
        assert_eq!(proc, 500 + 300 + 200);
    }

    #[test]
    fn op_metrics_reducer_handles_parquet_scans() {
        // Parquet scans go through DataSourceExec, which is Read by
        // downcast — not by name. This test asserts that the
        // category is preserved correctly regardless of operator
        // name string.
        let ops = vec![
            OpMetrics { name: "ParquetFormat".to_string(), category: OpCategory::Read, elapsed_compute_ns: 700 },
        ];
        let (read, proc) = reduce_to_model_features(&ops);
        assert_eq!(read, 700);
        assert_eq!(proc, 0);
    }
}
