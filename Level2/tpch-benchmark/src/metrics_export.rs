//! 9A-07 — Per-run CSV writer (21-column schema, matches legacy).
//!
//! The legacy 596 per-run `operator_timings.csv` files (now quarantined to
//! `Level2/research/SYNTHETIC_DO_NOT_USE/results/`) had a 21-column schema:
//!   run_id, query_id, query_name, timestamp_iso, scale_factor, dataset_root,
//!   operator_id, operator_name, operator_type, phase, parent_operator_id,
//!   execution_order, partition_id, start_ns, end_ns, duration_ns, rows_out,
//!   bytes_out, batches_out, metric_source, metric_name
//!
//! This module writes the same 21-column schema (plus a `plan_hash` column
//! as the 22nd) for the new real runs. A schema-compatibility check
//! (9A-14) verifies the match.

use std::fs::File;
use std::io::{BufWriter, Write};
use std::path::Path;

use crate::decorator::OperatorTiming;

/// 22-column header: the legacy 21 + a new `plan_hash` column.
pub const HEADER: &str = "run_id,query_id,query_name,timestamp_iso,scale_factor,dataset_root,operator_id,operator_name,operator_type,phase,parent_operator_id,execution_order,partition_id,start_ns,end_ns,duration_ns,rows_out,bytes_out,batches_out,metric_source,metric_name,plan_hash\n";

/// A single per-run row. `operator_timings` is one row per
/// (operator_id, phase) pair.
pub struct PerRunCsv {
    pub run_id: String,
    pub query_id: String,
    pub query_name: String,
    pub timestamp_iso: String,
    pub scale_factor: u32,
    pub dataset_root: String,
    pub operator_id: String,
    pub operator_name: String,
    pub operator_type: String,
    pub phase: String,
    pub parent_operator_id: String,
    pub execution_order: u32,
    pub partition_id: u32,
    pub start_ns: u64,
    pub end_ns: u64,
    pub duration_ns: u64,
    pub rows_out: u64,
    pub bytes_out: u64,
    pub batches_out: u64,
    pub metric_source: String,
    pub metric_name: String,
    pub plan_hash: u64,
}

/// One run = many rows. The caller writes one `PerRunCsv` per
/// (operator, phase) pair; the writer handles CSV serialization.
pub fn write_per_run_csv(
    path: &Path,
    rows: &[PerRunCsv],
) -> std::io::Result<()> {
    if let Some(parent) = path.parent() {
        std::fs::create_dir_all(parent)?;
    }
    let f = File::create(path)?;
    let mut w = BufWriter::new(f);
    w.write_all(HEADER.as_bytes())?;
    for r in rows {
        writeln!(
            w,
            "{},{},{},{},{},{},{},{},{},{},{},{},{},{},{},{},{},{},{},{},{},{}",
            r.run_id,
            r.query_id,
            r.query_name,
            r.timestamp_iso,
            r.scale_factor,
            r.dataset_root,
            r.operator_id,
            r.operator_name,
            r.operator_type,
            r.phase,
            r.parent_operator_id,
            r.execution_order,
            r.partition_id,
            r.start_ns,
            r.end_ns,
            r.duration_ns,
            r.rows_out,
            r.bytes_out,
            r.batches_out,
            r.metric_source,
            r.metric_name,
            r.plan_hash,
        )?;
    }
    w.flush()?;
    Ok(())
}

/// Build a `PerRunCsv` row from a single `OperatorTiming` plus the
/// per-run metadata.
#[allow(clippy::too_many_arguments)]
pub fn row_from_operator_timing(
    run_id: &str,
    query_id: &str,
    query_name: &str,
    timestamp_iso: &str,
    scale_factor: u32,
    dataset_root: &str,
    operator_id: &str,
    operator_name: &str,
    operator_type: &str,
    parent_operator_id: &str,
    execution_order: u32,
    partition_id: u32,
    timing: &OperatorTiming,
    rows_out: u64,
    bytes_out: u64,
    batches_out: u64,
    plan_hash: u64,
) -> PerRunCsv {
    let dur = timing.duration_ns;
    PerRunCsv {
        run_id: run_id.to_string(),
        query_id: query_id.to_string(),
        query_name: query_name.to_string(),
        timestamp_iso: timestamp_iso.to_string(),
        scale_factor,
        dataset_root: dataset_root.to_string(),
        operator_id: operator_id.to_string(),
        operator_name: operator_name.to_string(),
        operator_type: operator_type.to_string(),
        phase: timing.phase.as_str().to_string(),
        parent_operator_id: parent_operator_id.to_string(),
        execution_order,
        partition_id,
        start_ns: 0,
        end_ns: dur,
        duration_ns: dur,
        rows_out,
        bytes_out,
        batches_out,
        metric_source: "harness,wall".to_string(),
        metric_name: timing.phase.as_str().to_string(),
        plan_hash,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::decorator::{OperatorTiming, Phase};

    #[test]
    fn header_is_22_columns() {
        assert_eq!(HEADER.trim().split(',').count(), 22);
    }

    #[test]
    fn row_writes_one_csv_line_per_call() {
        let t = OperatorTiming { operator_name: "DataSourceExec".to_string(), phase: Phase::Read, duration_ns: 1234 };
        let r = row_from_operator_timing(
            "rid", "Q1", "Q1_real", "2026-08-25T00:00:00Z", 1, "/data/sf1",
            "op1", "DataSourceExec", "scan", "0", 1, 0, &t, 100, 1024, 1, 0xdeadbeef,
        );
        assert_eq!(r.phase, "read");
        assert_eq!(r.duration_ns, 1234);
        assert_eq!(r.metric_source, "harness,wall");
    }
}
