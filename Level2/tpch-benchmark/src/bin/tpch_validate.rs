//! 9A-10 — `tpch_validate` binary.
//!
//! For a given query (default Q1) and dataset_root, runs the query
//! and asserts the output row count matches the TPC-H spec.

use std::path::PathBuf;

use anyhow::Result;
use tpch_benchmark::config::build_session_context;
use tpch_benchmark::tables::register_tpch_tables;
use tpch_benchmark::tpch_queries::{sql_for, QUERY_IDS};
use tpch_benchmark::validate::validate_output_rows;

#[tokio::main]
async fn main() -> Result<()> {
    let args: Vec<String> = std::env::args().collect();
    let query_id = args.get(1).map(String::as_str).unwrap_or("Q1");
    let dataset_root: PathBuf = args
        .get(2)
        .map(PathBuf::from)
        .ok_or_else(|| anyhow::anyhow!("usage: tpch_validate <Q1|Q3|Q6|Q9|Q18> <dataset_root>"))?;
    if !QUERY_IDS.contains(&query_id) {
        anyhow::bail!("unknown query id: {query_id}");
    }
    let sql = sql_for(query_id).expect("validated above");

    let ctx = build_session_context();
    let registered = register_tpch_tables(&ctx, &dataset_root).await?;
    if registered == 0 {
        anyhow::bail!("no tables registered from {}", dataset_root.display());
    }
    let actual = validate_output_rows(&ctx, query_id, sql).await?;
    println!("{query_id} on {}: output_rows={actual} OK", dataset_root.display());
    Ok(())
}
