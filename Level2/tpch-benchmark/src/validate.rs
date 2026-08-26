//! 9A-09 — Output row count validation.
//!
//! Compares the actual `output_rows` of a run against the TPC-H
//! expected cardinality. For Q1, the expected output is small (1 row
//! per `l_returnflag, l_linestatus` combination = 4 rows). For Q6, the
//! expected output is exactly 1 row. For Q3, Q9, Q18, the expected
//! output depends on the data.
//!
//! Reference: `Level1/datafusion-demo/src/bin/benchmark_runner.rs` for
//! the `compatibility_skip_reason` pattern.

use datafusion::error::{DataFusionError, Result};
use datafusion::prelude::*;

/// Expected output row counts for the SF1 TPC-H baseline.
///
/// These are TPC-H spec defaults (TPC-H 2.18.0). Larger scale factors
/// do not change the row count (TPC-H queries are aggregations over
/// the same logical shape).
pub fn expected_output_rows(query_id: &str) -> Option<u64> {
    match query_id {
        "Q1" => Some(4),       // 2 returnflags × 2 linestatus
        "Q6" => Some(1),       // single aggregate
        "Q3" => Some(10),      // canonical TPC-H Q3 with `LIMIT 10` (post-9A-16 fix)
        "Q9" | "Q18" => None,  // data-dependent; validate by sanity range
        _ => None,
    }
}

/// Validate the actual `output_rows` against the expected value (or a
/// sanity range for data-dependent queries).
///
/// Returns `Ok(actual_rows)` on success, `Err` on mismatch.
pub async fn validate_output_rows(
    ctx: &SessionContext,
    query_id: &str,
    sql: &str,
) -> Result<u64> {
    let df = ctx.sql(sql).await?;
    let batches = df.collect().await?;
    let total_rows: usize = batches.iter().map(|b| b.num_rows()).sum();
    let actual = total_rows as u64;
    if let Some(expected) = expected_output_rows(query_id) {
        if actual != expected {
            return Err(DataFusionError::Internal(format!(
                "{query_id}: expected {expected} output rows, got {actual}"
            )));
        }
    } else {
        // Sanity range for data-dependent queries: at least 1 row.
        if actual == 0 {
            return Err(DataFusionError::Internal(format!(
                "{query_id}: 0 output rows; expected >= 1"
            )));
        }
    }
    Ok(actual)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn q1_expected_4_rows() {
        assert_eq!(expected_output_rows("Q1"), Some(4));
    }

    #[test]
    fn q6_expected_1_row() {
        assert_eq!(expected_output_rows("Q6"), Some(1));
    }

    #[test]
    fn data_dependent_queries_have_no_fixed_expected() {
        // Q3 has a fixed LIMIT 10, so it has a fixed expected count.
        // Q9 and Q18 are data-dependent.
        for q in ["Q9", "Q18"] {
            assert_eq!(expected_output_rows(q), None);
        }
    }

    #[test]
    fn q3_canonical_limit_10() {
        assert_eq!(expected_output_rows("Q3"), Some(10));
    }
}
