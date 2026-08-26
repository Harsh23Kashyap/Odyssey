//! 9A-10 — `tpch_explain` binary.
//!
//! Prints the EXPLAIN output and plan_hash for a given query at a
//! given dataset root. Verifies the plan is stable across runs.
//!
//! Usage: `tpch_explain <Q1|Q3|Q6|Q9|Q18> <dataset_root>`

use std::path::PathBuf;

use anyhow::Result;
use tpch_benchmark::config::build_session_context;
use tpch_benchmark::plan_index::explain_and_hash;
use tpch_benchmark::tables::register_tpch_tables;
use tpch_benchmark::tpch_queries::{sql_for, QUERY_IDS};

#[tokio::main]
async fn main() -> Result<()> {
    let args: Vec<String> = std::env::args().collect();
    if args.len() < 3 {
        eprintln!("usage: tpch_explain <query_id> <dataset_root>");
        std::process::exit(2);
    }
    let query_id = &args[1];
    let dataset_root = PathBuf::from(&args[2]);
    if !QUERY_IDS.contains(&query_id.as_str()) {
        eprintln!("unknown query id: {query_id}; must be one of {QUERY_IDS:?}");
        std::process::exit(2);
    }
    let sql = sql_for(query_id).expect("validated above");

    let ctx = build_session_context();
    let _registered = register_tpch_tables(&ctx, &dataset_root).await?;

    let (text, hash) = explain_and_hash(&ctx, sql).await?;
    println!("{query_id} plan_hash={hash:016x}\n");
    println!("{text}");
    Ok(())
}
