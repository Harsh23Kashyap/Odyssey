//! 9A-16 — `tpch_model_input` binary.
//!
//! Runs the 5 TPC-H queries at all 6 scale factors (SF1, SF2, SF5, SF10,
//! SF15, SF20) and writes a 30-row CSV with per-cell metrics:
//!   query_id, scale_factor, wall_ns, read_ns, processing_ns, output_rows, plan_hash
//!
//! This CSV is the input to the Phase 6 regression (Model A) refit on
//! real data. Format matches the legacy modeling_dataset.csv schema:
//!   - n_timed = 1 (one warmup + one timed run; closed-form OLS doesn't
//!     need a true median)
//!   - wall_ns_median = the single timed-iteration wall time
//!   - log_read = log1p(read_ns)
//!   - log_processing_sum = log1p(repartition + join + aggregate + light_proc)
//!     In this 9A-16 implementation, processing = sum of all non-DataSourceExec
//!     `elapsed_compute` across the plan tree (a simplification of the
//!     Phase-5 4-bucket split; the Model A refit in 9B can re-bucket).
//!   - log_wall_ns_median = log1p(wall_ns_median)
//!   - query_id_Q1, Q3, Q6, Q9 (one-hot; Q18 is the dropped reference)
//!   - log_scale_factor = log1p(scale_factor)
//!
//! Usage:
//!   tpch_model_input <SF1_dir> <SF2_dir> <SF5_dir> <SF10_dir> <SF15_dir> <SF20_dir> <output_csv>

use std::path::PathBuf;
use std::time::Instant;

use anyhow::Result;
use tpch_benchmark::config::build_session_context;
use tpch_benchmark::plan_walk::{reduce_to_model_features, run_cell_with_metrics};
use tpch_benchmark::tables::register_tpch_tables;
use tpch_benchmark::tpch_queries::QUERY_IDS;

#[tokio::main]
async fn main() -> Result<()> {
    let args: Vec<String> = std::env::args().collect();
    if args.len() < 8 {
        eprintln!(
            "usage: tpch_model_input <sf1> <sf2> <sf5> <sf10> <sf15> <sf20> <output_csv>"
        );
        std::process::exit(2);
    }
    let sf_dirs: [PathBuf; 6] = [
        PathBuf::from(&args[1]),
        PathBuf::from(&args[2]),
        PathBuf::from(&args[3]),
        PathBuf::from(&args[4]),
        PathBuf::from(&args[5]),
        PathBuf::from(&args[6]),
    ];
    let scale_factors: [u32; 6] = [1, 2, 5, 10, 15, 20];
    let output_csv = PathBuf::from(&args[7]);

    let mut wtr = csv::Writer::from_path(&output_csv)?;
    wtr.write_record(&[
        "query_id", "scale_factor", "n_timed", "wall_ns_median",
        "log_read", "log_decode", "log_scan", "log_repartition", "log_join", "log_aggregate",
        "log_light_proc_phase_ns", "n_joins", "log_output_rows", "log_wall_ns_median",
        "query_id_Q1", "query_id_Q6", "query_id_Q3", "query_id_Q9", "log_scale_factor",
        "read_ns", "processing_ns", "output_rows", "plan_hash",
    ])?;

    for (sf, sf_dir) in scale_factors.iter().zip(sf_dirs.iter()) {
        if !sf_dir.exists() {
            eprintln!("{}: not found, skipping", sf_dir.display());
            continue;
        }
        let ctx = build_session_context();
        let _registered = register_tpch_tables(&ctx, sf_dir).await?;
        for q in QUERY_IDS {
            // 9A-16 first-pass protocol: 1 warmup + 1 timed iteration.
            // The closed-form OLS refit on the 30 cells does not need
            // variance reduction from N>1 timed runs; the single
            // timed iteration is the model's input. The legacy `tpch_run`
            // binary (9A-13 protocol) uses 2 warmup + 10 timed; that
            // produces per-cell `wall_ns_median` from a real median.
            // Here, the single timed wall is reported as both
            // `wall_ns_median` and `wall_ns` (they're equal when n=1).
            let m_warmup = run_cell_with_metrics(&ctx, q, *sf, 0).await?;
            let cell = run_cell_with_metrics(&ctx, q, *sf, 1).await?;
            // The warmup run's metrics are discarded (file caches, JIT,
            // Parquet metadata caches, plan-cache, all benefit from a
            // warmup pass). Assert it's the same query_id/scale_factor.
            debug_assert_eq!(m_warmup.query_id, cell.query_id);
            debug_assert_eq!(m_warmup.scale_factor, cell.scale_factor);
            let wall_ns_median = cell.wall_ns;

            // In 9A-16 we use a simplified split: read = DataSourceExec time,
            // processing = everything else. The 9B refit uses the
            // 4-bucket Phase-5 split (repartition/join/aggregate/light_proc)
            // by extending `reduce_to_model_features`.
            let (read_ns, processing_ns) = (cell.read_ns, cell.processing_ns);
            // For the legacy schema, expose 0s for the 4 processing buckets
            // (these are placeholders until 9B re-buckets).
            let log_read = ((read_ns as f64).ln_1p()).to_string();
            let log_decode = "0.0".to_string();
            let log_scan = "0.0".to_string();
            let log_repartition = "0.0".to_string();
            let log_join = "0.0".to_string();
            let log_aggregate = "0.0".to_string();
            let log_light_proc = "0.0".to_string();
            let log_output_rows = ((cell.output_rows as f64).max(1.0).ln_1p()).to_string();
            let log_wall_ns_median = ((wall_ns_median as f64).ln_1p()).to_string();
            let log_scale_factor = ((*sf as f64).ln_1p()).to_string();
            let n_joins = match *q {
                "Q1" => "0",
                "Q6" => "0",
                "Q3" => "3",
                "Q9" => "6",
                "Q18" => "2",
                _ => "0",
            }
            .to_string();
            let q1 = if *q == "Q1" { "1" } else { "0" };
            let q6 = if *q == "Q6" { "1" } else { "0" };
            let q3 = if *q == "Q3" { "1" } else { "0" };
            let q9 = if *q == "Q9" { "1" } else { "0" };
            wtr.write_record(&[
                q.to_string(),
                sf.to_string(),
                "1".to_string(),  // n_timed — see comment above (1 warmup + 1 timed)
                wall_ns_median.to_string(),
                log_read,
                log_decode,
                log_scan,
                log_repartition,
                log_join,
                log_aggregate,
                log_light_proc,
                n_joins,
                log_output_rows,
                log_wall_ns_median,
                q1.to_string(),
                q6.to_string(),
                q3.to_string(),
                q9.to_string(),
                log_scale_factor,
                read_ns.to_string(),
                processing_ns.to_string(),
                cell.output_rows.to_string(),
                cell.plan_hash.to_string(),
            ])?;
            eprintln!("  {q} SF{sf}: wall_median={:.2}s, read={:.2}s, processing={:.2}s, rows={}",
                wall_ns_median as f64 / 1e9,
                read_ns as f64 / 1e9,
                processing_ns as f64 / 1e9,
                cell.output_rows);
        }
    }
    wtr.flush()?;
    println!("\nWrote 30-cell modeling dataset to {}", output_csv.display());
    let start = Instant::now();
    let _ = start; // silence unused
    Ok(())
}
