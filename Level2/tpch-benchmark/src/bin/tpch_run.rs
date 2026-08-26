//! 9A-10 — `tpch_run` binary.
//!
//! Runs the standard 2-warmup + 10-iteration protocol on a given
//! (query_id, scale_factor) cell. Writes per-run CSVs to
//! `<output_dir>/<query_id>_sf<SF>_run_<run_id>/operator_timings.csv`.
//!
//! Usage: `tpch_run <Q1|Q3|Q6|Q9|Q18> <scale_factor> <dataset_root> [output_dir]`

use std::path::PathBuf;

use anyhow::Result;
use tpch_benchmark::config::build_session_context;
use tpch_benchmark::run::run_cell;
use tpch_benchmark::tpch_queries::{sql_for, QUERY_IDS};

#[tokio::main]
async fn main() -> Result<()> {
    let args: Vec<String> = std::env::args().collect();
    if args.len() < 4 {
        eprintln!(
            "usage: tpch_run <query_id> <scale_factor> <dataset_root> [output_dir]"
        );
        std::process::exit(2);
    }
    let query_id = &args[1];
    let scale_factor: u32 = args[2]
        .parse()
        .map_err(|e| anyhow::anyhow!("scale_factor must be u32: {e}"))?;
    let dataset_root = PathBuf::from(&args[3]);
    let output_dir: PathBuf = args
        .get(4)
        .map(PathBuf::from)
        .unwrap_or_else(|| PathBuf::from("results"));

    if !QUERY_IDS.contains(&query_id.as_str()) {
        anyhow::bail!("unknown query id: {query_id}");
    }
    let sql = sql_for(query_id).expect("validated above");

    let _ctx = build_session_context();
    let summary = run_cell(query_id, scale_factor, &dataset_root, 2, 10).await?;
    let plan_hash = summary.plan_hash;

    println!(
        "{query_id} SF{scale_factor}: plan_hash={} mean_ms={:.3} median_ms={:.3} stddev_ms={:.3} cv={:.3} rows={} success={}",
        summary.plan_hash, summary.mean_ms, summary.median_ms, summary.stddev_ms, summary.cv, summary.output_rows, summary.success
    );
    println!("  per-run dir: {}/<run_id>/operator_timings.csv (writing is a 9A-15+ TODO)", output_dir.display());
    Ok(())
}
