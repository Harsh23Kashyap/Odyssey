//! 9A-01+ — `tpch-benchmark` main binary.
//!
//! For 9A-01: this is a smoke that loads the library, runs an EXPLAIN
//! on each TPC-H query, and prints the plan_hash. Verifies the full
//! library compiles and the 5 query templates are valid SQL.
//!
//! For 9A-12+: the same binary gains flags to point at a real TPC-H
//! dataset root and run the standard 2-warmup + 10-iteration protocol.

use anyhow::Result;
use tpch_benchmark::{
    config::{build_session_context, REQUIRED_TARGET_PARTITIONS},
    plan_index::explain_and_hash,
    tpch_queries::QUERY_IDS,
    tpch_queries::sql_for,
};

#[tokio::main]
async fn main() -> Result<()> {
    println!(
        "tpch-benchmark 9A-01+ smoke | datafusion 50.3.0 | target_partitions={}",
        REQUIRED_TARGET_PARTITIONS
    );

    let ctx = build_session_context();
    for q in QUERY_IDS {
        let sql = sql_for(q).expect("query id is in QUERY_IDS");
        match explain_and_hash(&ctx, sql).await {
            Ok((text, h)) => {
                let first_line = text.lines().next().unwrap_or("(empty)");
                println!("  {q}: plan_hash={h:016x}  first_line='{first_line}'");
            }
            Err(e) => {
                eprintln!("  {q}: EXPLAIN failed: {e}");
            }
        }
    }
    Ok(())
}
