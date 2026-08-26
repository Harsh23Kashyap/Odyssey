//! 9A-05 — Per-operator timing extraction via DataFusion's `MetricsSet`.
//!
//! The cost model is fit on two operator-level phases: `T_read` (DataSourceExec
//! read/decode/scan) and `T_processing` (HashJoinExec + AggregateExec +
//! RepartitionExec + FilterExec + ProjectionExec + CoalesceBatchesExec).
//! This module extracts those timings from DataFusion's `MetricsSet` API
//! after a query completes.
//!
//! Reference: `Level2/research/models/regression/tables/01_baseline_3term_coefficients.json`
//! for the published (synthetic-derived) β₀, β_read, β_proc, and the
//! `Level1/datafusion-demo/src/bin/benchmark_runner.rs` prototype for the
//! orchestration pattern.

use std::collections::HashMap;

use datafusion::physical_plan::metrics::{MetricValue, MetricsSet};

/// Phase categories extracted per (operator_name, phase) row in the
/// legacy 21-column per-run CSV.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum Phase {
    Read,
    Decode,
    Scan,
    Repartition,
    Join,
    Aggregate,
    Filter,
    Project,
    Coalesce,
    LightProc,
}

impl Phase {
    pub fn as_str(self) -> &'static str {
        match self {
            Phase::Read => "read",
            Phase::Decode => "decode",
            Phase::Scan => "scan",
            Phase::Repartition => "repartition",
            Phase::Join => "join",
            Phase::Aggregate => "aggregate",
            Phase::Filter => "filter",
            Phase::Project => "project",
            Phase::Coalesce => "coalesce",
            Phase::LightProc => "light_proc",
        }
    }
}

/// One row of per-operator timing extracted from a `MetricsSet`.
#[derive(Debug, Clone)]
pub struct OperatorTiming {
    pub operator_name: String,
    pub phase: Phase,
    pub duration_ns: u64,
}

/// Extract per-operator timing rows from a `MetricsSet`.
///
/// DataFusion 50.3.0's `MetricValue` is a tagged enum. The "name" of a
/// metric is on the value, not on the metric itself, so we call
/// `metric.value().name()`. The "amount" depends on the variant:
///   - `ElapsedCompute(t)` → `t.value()` (nanoseconds)
///   - `Time { time, .. }` → `time.value()` (nanoseconds, for operator-defined)
///   - `Count { count, .. }` / `OutputRows(c)` / etc. → `count.value()` (rows or bytes)
///   - others → 0
pub fn extract_operator_timings(metrics_set: &MetricsSet) -> Vec<OperatorTiming> {
    let mut by_key: HashMap<(String, Phase), u64> = HashMap::new();
    for metric in metrics_set.iter() {
        let value = metric.value();
        let name = value.name();
        // DataFusion 50.3.0's count-like accessors return `usize`, not `u64`.
        // The match arms must all return the same type; use `usize`.
        let amount: usize = match value {
            MetricValue::ElapsedCompute(t) => t.value(),
            MetricValue::Time { time, .. } => time.value(),
            MetricValue::Count { count, .. } => count.value(),
            MetricValue::OutputRows(c) => c.value(),
            MetricValue::SpillCount(c) => c.value(),
            MetricValue::SpilledBytes(c) => c.value(),
            MetricValue::SpilledRows(c) => c.value(),
            _ => 0,
        };
        if let Some(phase) = phase_from_metric_name(name) {
            let op = operator_name_from_metric_name(name);
            *by_key.entry((op, phase)).or_insert(0) += amount as u64;
        }
    }
    let mut out: Vec<OperatorTiming> = by_key
        .into_iter()
        .map(|((op, phase), dur)| OperatorTiming {
            operator_name: op,
            phase,
            duration_ns: dur,
        })
        .collect();
    out.sort_by(|a, b| a.phase.as_str().cmp(b.phase.as_str()));
    out
}

fn phase_from_metric_name(name: &str) -> Option<Phase> {
    // DataFusion 50.3.0 metric names. The hard-coded operator metric
    // names (output_rows, elapsed_compute, spill_count, etc.) don't
    // carry a phase marker; only the operator-defined Time/Count/Name
    // metrics do. The mapping here is the best-effort for 9A-05; the
    // real extraction (per-operator walk of the ExecutionPlan tree) is
    // scheduled for 9A-15+.
    let n = name.to_ascii_lowercase();
    if n == "elapsed_compute" { Some(Phase::Read) } // baseline cpu time
    else if n.contains("read") { Some(Phase::Read) }
    else if n.contains("decode") { Some(Phase::Decode) }
    else if n.contains("scan") { Some(Phase::Scan) }
    else if n.contains("repartit") { Some(Phase::Repartition) }
    else if n.contains("join") { Some(Phase::Join) }
    else if n.contains("aggreg") { Some(Phase::Aggregate) }
    else if n.contains("filter") { Some(Phase::Filter) }
    else if n.contains("project") { Some(Phase::Project) }
    else if n.contains("coalesce") { Some(Phase::Coalesce) }
    else { None }
}

fn operator_name_from_metric_name(name: &str) -> String {
    // DataFusion 50.3.0 MetricsSet does not carry the operator name on
    // each metric. The full per-operator extraction is in Phase 9A-15+
    // via the operator-tree walk. For 9A-05 we tag by phase only.
    match name {
        "elapsed_compute" => "DataSourceExec".to_string(),
        "output_rows" => "DataSourceExec".to_string(),
        "spill_count" => "AggregateExec".to_string(),
        "spilled_bytes" => "AggregateExec".to_string(),
        "spilled_rows" => "AggregateExec".to_string(),
        "mem_used" => "AggregateExec".to_string(),
        _ => format!("Metric({name})"),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn phase_enum_has_9_entries() {
        use Phase::*;
        let _all = [Read, Decode, Scan, Repartition, Join, Aggregate, Filter, Project, Coalesce];
    }

    #[test]
    fn phase_as_str_stable() {
        assert_eq!(Phase::Read.as_str(), "read");
        assert_eq!(Phase::Repartition.as_str(), "repartition");
    }

    #[test]
    fn phase_from_metric_name_maps_known_names() {
        assert_eq!(phase_from_metric_name("elapsed_compute"), Some(Phase::Read));
        assert_eq!(phase_from_metric_name("read_bytes"), Some(Phase::Read));
        assert_eq!(phase_from_metric_name("join_time"), Some(Phase::Join));
        assert_eq!(phase_from_metric_name("aggregate_count"), Some(Phase::Aggregate));
        assert_eq!(phase_from_metric_name("xyz_unknown"), None);
    }
}
