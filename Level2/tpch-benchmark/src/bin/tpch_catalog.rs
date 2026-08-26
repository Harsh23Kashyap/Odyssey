//! 9A-10 — `tpch_catalog` binary.
//!
//! Lists the 8 TPC-H tables, their expected Parquet paths, and (if a
//! dataset_root is provided) the registration status.

use std::path::PathBuf;

use anyhow::Result;
use tpch_benchmark::config::build_session_context;
use tpch_benchmark::tables::{list_missing_tables, register_tpch_tables, TPC_H_TABLES};

#[tokio::main]
async fn main() -> Result<()> {
    let args: Vec<String> = std::env::args().collect();
    let dataset_root: Option<PathBuf> = args.get(1).map(PathBuf::from);

    println!("TPC-H catalog (8 tables expected):");
    for t in TPC_H_TABLES {
        match &dataset_root {
            Some(root) => {
                let p = root.join(format!("{t}.parquet"));
                println!("  {t}: {} (exists: {})", p.display(), p.exists());
            }
            None => {
                println!("  {t}: (no dataset_root given; pass one as argv[1])");
            }
        }
    }

    if let Some(root) = dataset_root {
        let ctx = build_session_context();
        let registered = register_tpch_tables(&ctx, &root).await?;
        println!("\nRegistered {registered}/8 tables from {}", root.display());
        let missing = list_missing_tables(&ctx).await;
        if !missing.is_empty() {
            println!("Missing tables: {missing:?}");
        }
    }
    Ok(())
}
