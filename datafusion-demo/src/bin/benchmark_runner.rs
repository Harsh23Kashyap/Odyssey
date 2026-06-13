use std::{
    collections::HashSet,
    fs::{self, File},
    io::Write,
    path::{Path, PathBuf},
    process::Command,
    time::Instant,
};

use anyhow::{bail, Context, Result};
use chrono::Utc;
use clap::Parser;
use datafusion::{
    arrow::{array::Array, record_batch::RecordBatch, util::pretty::pretty_format_batches},
    prelude::*,
};
use serde::{Deserialize, Serialize};

const DATAFUSION_VERSION: &str = "50";

#[derive(Debug, Parser)]
#[command(about = "Run DataFusion operator benchmarks over generated Parquet datasets.")]
struct Args {
    #[arg(long, default_value = "benchmarks/benchmark_queries.json")]
    query_spec: PathBuf,

    #[arg(long, default_value = "benchmarks/datasets_manifest.yaml")]
    dataset_manifest: PathBuf,

    #[arg(long, default_value = "smoke")]
    dataset_preset: String,

    #[arg(long, value_delimiter = ',')]
    phase: Vec<u8>,

    #[arg(long)]
    only_query: Vec<String>,

    #[arg(long)]
    only_dataset: Vec<String>,

    #[arg(long, default_value = "local")]
    storage_backend: String,

    #[arg(long, default_value_t = 2)]
    warmups: usize,

    #[arg(long, default_value_t = 10)]
    iterations: usize,

    #[arg(long)]
    output_dir: Option<PathBuf>,

    #[arg(long, default_value_t = true)]
    explain: bool,

    #[arg(long, default_value_t = false)]
    explain_analyze: bool,

    #[arg(long, default_value_t = false)]
    fail_fast: bool,

    #[arg(long, default_value_t = false)]
    dry_run: bool,
}

#[derive(Debug, Deserialize)]
struct QuerySpecFile {
    queries: Vec<QuerySpec>,
}

#[derive(Debug, Deserialize, Clone)]
struct QuerySpec {
    benchmark_id: String,
    phase: u8,
    operator_chain: Vec<String>,
    dataset_selector: DatasetSelector,
    required_columns: Vec<String>,
    requires_dimension: bool,
    priority: String,
    sql_template: String,
    notes: String,
}

#[derive(Debug, Deserialize, Clone, Default)]
struct DatasetSelector {
    shapes_any: Option<Vec<String>>,
    operators_any: Option<Vec<String>>,
    presets_any: Option<Vec<String>>,
    min_columns: Option<usize>,
    max_columns: Option<usize>,
}

#[derive(Debug, Deserialize)]
struct DatasetManifest {
    output_dir: String,
    datasets: Vec<DatasetSpec>,
}

#[derive(Debug, Deserialize, Clone)]
struct DatasetSpec {
    name: String,
    preset: String,
    rows: u64,
    columns: usize,
    shape: String,
    compression: String,
    row_group_size: u64,
    operator: String,
}

#[derive(Debug, Serialize)]
struct AggregateRecord {
    run_id: String,
    timestamp: String,
    git_commit: String,
    datafusion_version: String,
    runner_version: String,
    benchmark_id: String,
    phase: u8,
    operator_chain: String,
    operator_count: usize,
    priority: String,
    sql_text: String,
    dataset_name: String,
    dataset_path: String,
    dataset_shape: String,
    storage_backend: String,
    storage_url_or_path: String,
    storage_bucket: String,
    storage_object_key: String,
    rows: u64,
    columns: usize,
    file_format: String,
    input_bytes: u64,
    compression: String,
    row_group_size: u64,
    logical_cpu_count: usize,
    rayon_num_threads: String,
    tokio_worker_threads: String,
    iteration_count: usize,
    warmup_count: usize,
    planning_ms: f64,
    median_execution_ms: f64,
    mean_execution_ms: f64,
    stddev_execution_ms: f64,
    min_execution_ms: f64,
    max_execution_ms: f64,
    p95_execution_ms: f64,
    coefficient_of_variation: f64,
    all_iteration_ms: String,
    warmup_iteration_ms: String,
    output_rows: usize,
    output_columns: usize,
    output_batches: usize,
    output_bytes_estimate: usize,
    success: bool,
    error_message: String,
    skip_reason: String,
    explain_path: String,
    explain_analyze_path: String,
    notes: String,
}

#[derive(Debug, Serialize)]
struct IterationRecord {
    run_id: String,
    benchmark_id: String,
    dataset_name: String,
    iteration_index: usize,
    is_warmup: bool,
    execution_ms: f64,
    output_rows: usize,
    output_batches: usize,
    success: bool,
    error_message: String,
}

#[derive(Debug, Serialize)]
struct SkippedRecord {
    run_id: String,
    benchmark_id: String,
    dataset_name: String,
    reason: String,
}

#[derive(Debug, Serialize)]
struct RunSummary {
    run_id: String,
    timestamp_start: String,
    timestamp_end: String,
    git_commit: String,
    datafusion_version: String,
    dataset_preset: String,
    phases: Vec<u8>,
    storage_backend: String,
    warmups: usize,
    iterations: usize,
    candidate_pairs: usize,
    eligible_pairs: usize,
    excluded_incompatible_pairs: usize,
    successful_pairs: usize,
    failed_pairs: usize,
    skipped_pairs: usize,
    output_dir: String,
}

#[derive(Debug)]
struct QueryOutputStats {
    rows: usize,
    columns: usize,
    batches: usize,
    bytes_estimate: usize,
}

#[tokio::main]
async fn main() -> Result<()> {
    let args = Args::parse();
    if args.storage_backend != "local" {
        bail!(
            "storage backend '{}' is planned but not implemented yet; use --storage-backend local",
            args.storage_backend
        );
    }

    let manifest_dir = PathBuf::from(env!("CARGO_MANIFEST_DIR"));
    let run_id = format!(
        "{}-{}-{}",
        Utc::now().format("%Y%m%dT%H%M%SZ"),
        args.dataset_preset,
        args.storage_backend
    );
    let output_dir = args.output_dir.clone().unwrap_or_else(|| {
        PathBuf::from("benchmarks/results")
            .join(result_tier(&args.dataset_preset))
            .join(&run_id)
    });
    let output_dir = resolve_path(&manifest_dir, &output_dir);
    let explain_dir = output_dir.join("explain");
    fs::create_dir_all(&explain_dir).context("create benchmark output directories")?;

    let query_spec_path = resolve_path(&manifest_dir, &args.query_spec);
    let manifest_path = resolve_path(&manifest_dir, &args.dataset_manifest);
    let query_file: QuerySpecFile = read_json(&query_spec_path)?;
    let manifest: DatasetManifest = read_json(&manifest_path)?;

    let phases: HashSet<u8> = if args.phase.is_empty() {
        HashSet::new()
    } else {
        args.phase.iter().copied().collect()
    };
    let only_queries: HashSet<String> = args.only_query.iter().cloned().collect();
    let only_datasets: HashSet<String> = args.only_dataset.iter().cloned().collect();

    let queries: Vec<QuerySpec> = query_file
        .queries
        .into_iter()
        .filter(|query| phases.is_empty() || phases.contains(&query.phase))
        .filter(|query| only_queries.is_empty() || only_queries.contains(&query.benchmark_id))
        .collect();

    let datasets: Vec<DatasetSpec> = manifest
        .datasets
        .into_iter()
        .filter(|dataset| preset_matches(&args.dataset_preset, dataset))
        .filter(|dataset| only_datasets.is_empty() || only_datasets.contains(&dataset.name))
        .collect();

    let data_root = resolve_repoish_path(&manifest_dir, Path::new(&manifest.output_dir));
    let git_commit = git_commit(&manifest_dir);
    let timestamp_start = Utc::now().to_rfc3339();

    let mut aggregates = Vec::new();
    let mut iterations = Vec::new();
    let mut excluded_incompatible = Vec::new();
    let mut failures = Vec::new();
    let candidate_pairs = queries.len() * datasets.len();
    let mut eligible_pairs = 0;

    for query in &queries {
        for dataset in &datasets {
            if let Some(reason) = compatibility_skip_reason(query, dataset) {
                excluded_incompatible.push(SkippedRecord {
                    run_id: run_id.clone(),
                    benchmark_id: query.benchmark_id.clone(),
                    dataset_name: dataset.name.clone(),
                    reason,
                });
                continue;
            }
            eligible_pairs += 1;

            if args.dry_run {
                println!("DRY RUN: {} -> {}", query.benchmark_id, dataset.name);
                continue;
            }

            match run_pair(
                &args,
                &run_id,
                &git_commit,
                &data_root,
                &explain_dir,
                query,
                dataset,
            )
            .await
            {
                Ok((aggregate, mut iteration_rows)) => {
                    aggregates.push(aggregate);
                    iterations.append(&mut iteration_rows);
                }
                Err(error) => {
                    let msg = error.to_string();
                    if args.fail_fast {
                        return Err(error);
                    }
                    failures.push(SkippedRecord {
                        run_id: run_id.clone(),
                        benchmark_id: query.benchmark_id.clone(),
                        dataset_name: dataset.name.clone(),
                        reason: format!("failed: {msg}"),
                    });
                }
            }
        }
    }

    if args.dry_run {
        println!(
            "Dry run complete: queries={} datasets={} candidate_pairs={} eligible_pairs={} excluded_incompatible_pairs={}",
            queries.len(),
            datasets.len(),
            candidate_pairs,
            eligible_pairs,
            excluded_incompatible.len()
        );
        return Ok(());
    }

    write_csv(&output_dir.join("results.csv"), &aggregates)?;
    write_csv(&output_dir.join("iterations.csv"), &iterations)?;
    write_jsonl(&output_dir.join("results.jsonl"), &aggregates)?;
    write_jsonl(
        &output_dir.join("excluded_incompatible.jsonl"),
        &excluded_incompatible,
    )?;
    write_jsonl(&output_dir.join("failures.jsonl"), &failures)?;
    write_jsonl(&output_dir.join("skipped.jsonl"), &failures)?;

    let timestamp_end = Utc::now().to_rfc3339();
    let summary = RunSummary {
        run_id: run_id.clone(),
        timestamp_start,
        timestamp_end,
        git_commit,
        datafusion_version: DATAFUSION_VERSION.to_string(),
        dataset_preset: args.dataset_preset.clone(),
        phases: if args.phase.is_empty() {
            vec![]
        } else {
            args.phase.clone()
        },
        storage_backend: args.storage_backend.clone(),
        warmups: args.warmups,
        iterations: args.iterations,
        candidate_pairs,
        eligible_pairs,
        excluded_incompatible_pairs: excluded_incompatible.len(),
        successful_pairs: aggregates.len(),
        failed_pairs: failures.len(),
        skipped_pairs: failures.len(),
        output_dir: path_string(&output_dir),
    };
    fs::write(
        output_dir.join("run_summary.json"),
        serde_json::to_string_pretty(&summary)?,
    )?;

    println!("Run ID: {run_id}");
    println!("Successful pairs: {}", aggregates.len());
    println!("Eligible pairs: {eligible_pairs}");
    println!(
        "Excluded incompatible pairs: {}",
        excluded_incompatible.len()
    );
    println!("Failed pairs: {}", failures.len());
    println!("Results: {}", path_string(&output_dir));

    Ok(())
}

async fn run_pair(
    args: &Args,
    run_id: &str,
    git_commit: &str,
    data_root: &Path,
    explain_dir: &Path,
    query: &QuerySpec,
    dataset: &DatasetSpec,
) -> Result<(AggregateRecord, Vec<IterationRecord>)> {
    let ctx = SessionContext::new();
    let dataset_path = data_root.join(format!("{}.parquet", dataset.name));
    if !dataset_path.exists() {
        bail!(
            "dataset file does not exist: {}",
            path_string(&dataset_path)
        );
    }

    if query.requires_dimension {
        let dim_path = data_root.join(format!("{}_dimension.parquet", dataset.name));
        if !dim_path.exists() {
            bail!("dimension file does not exist: {}", path_string(&dim_path));
        }
        ctx.register_parquet(
            "fact",
            dataset_path.to_string_lossy().as_ref(),
            ParquetReadOptions::default(),
        )
        .await?;
        ctx.register_parquet(
            "dim",
            dim_path.to_string_lossy().as_ref(),
            ParquetReadOptions::default(),
        )
        .await?;
    } else {
        ctx.register_parquet(
            "bench",
            dataset_path.to_string_lossy().as_ref(),
            ParquetReadOptions::default(),
        )
        .await?;
    }

    let mut explain_path = String::new();
    if args.explain {
        let explain_df = ctx.sql(&query.sql_template).await?.explain(false, false)?;
        let explain_batches = explain_df.collect().await?;
        let explain_text = pretty_format_batches(&explain_batches)?.to_string();
        let path = explain_dir.join(format!(
            "{}__{}.explain.txt",
            query.benchmark_id, dataset.name
        ));
        fs::write(&path, explain_text)?;
        explain_path = path_string(&path);
    }

    let mut explain_analyze_path = String::new();
    if args.explain_analyze {
        let analyze_sql = format!("EXPLAIN ANALYZE {}", query.sql_template);
        let analyze_batches = ctx.sql(&analyze_sql).await?.collect().await?;
        let analyze_text = pretty_format_batches(&analyze_batches)?.to_string();
        let path = explain_dir.join(format!(
            "{}__{}.explain_analyze.txt",
            query.benchmark_id, dataset.name
        ));
        fs::write(&path, analyze_text)?;
        explain_analyze_path = path_string(&path);
    }

    let mut iteration_rows = Vec::new();
    let mut warmup_ms = Vec::new();
    for index in 0..args.warmups {
        let df = ctx.sql(&query.sql_template).await?;
        let start = Instant::now();
        let batches = df.collect().await?;
        let elapsed = start.elapsed().as_secs_f64() * 1000.0;
        let stats = output_stats(&batches);
        warmup_ms.push(elapsed);
        iteration_rows.push(IterationRecord {
            run_id: run_id.to_string(),
            benchmark_id: query.benchmark_id.clone(),
            dataset_name: dataset.name.clone(),
            iteration_index: index,
            is_warmup: true,
            execution_ms: elapsed,
            output_rows: stats.rows,
            output_batches: stats.batches,
            success: true,
            error_message: String::new(),
        });
    }

    let mut measured_ms = Vec::new();
    let mut planning_ms_values = Vec::new();
    let mut last_stats = QueryOutputStats {
        rows: 0,
        columns: 0,
        batches: 0,
        bytes_estimate: 0,
    };

    for index in 0..args.iterations {
        let plan_start = Instant::now();
        let df = ctx.sql(&query.sql_template).await?;
        let planning_ms = plan_start.elapsed().as_secs_f64() * 1000.0;
        let start = Instant::now();
        let batches = df.collect().await?;
        let execution_ms = start.elapsed().as_secs_f64() * 1000.0;
        let stats = output_stats(&batches);

        planning_ms_values.push(planning_ms);
        measured_ms.push(execution_ms);
        last_stats = stats;

        iteration_rows.push(IterationRecord {
            run_id: run_id.to_string(),
            benchmark_id: query.benchmark_id.clone(),
            dataset_name: dataset.name.clone(),
            iteration_index: index,
            is_warmup: false,
            execution_ms,
            output_rows: last_stats.rows,
            output_batches: last_stats.batches,
            success: true,
            error_message: String::new(),
        });
    }

    let input_bytes = fs::metadata(&dataset_path)?.len();
    let aggregate = AggregateRecord {
        run_id: run_id.to_string(),
        timestamp: Utc::now().to_rfc3339(),
        git_commit: git_commit.to_string(),
        datafusion_version: DATAFUSION_VERSION.to_string(),
        runner_version: env!("CARGO_PKG_VERSION").to_string(),
        benchmark_id: query.benchmark_id.clone(),
        phase: query.phase,
        operator_chain: query.operator_chain.join("|"),
        operator_count: query.operator_chain.len(),
        priority: query.priority.clone(),
        sql_text: query.sql_template.clone(),
        dataset_name: dataset.name.clone(),
        dataset_path: path_string(&dataset_path),
        dataset_shape: dataset.shape.clone(),
        storage_backend: args.storage_backend.clone(),
        storage_url_or_path: path_string(&dataset_path),
        storage_bucket: String::new(),
        storage_object_key: String::new(),
        rows: dataset.rows,
        columns: dataset.columns,
        file_format: "parquet".to_string(),
        input_bytes,
        compression: dataset.compression.clone(),
        row_group_size: dataset.row_group_size,
        logical_cpu_count: std::thread::available_parallelism()
            .map(|value| value.get())
            .unwrap_or(0),
        rayon_num_threads: std::env::var("RAYON_NUM_THREADS").unwrap_or_default(),
        tokio_worker_threads: std::env::var("TOKIO_WORKER_THREADS").unwrap_or_default(),
        iteration_count: args.iterations,
        warmup_count: args.warmups,
        planning_ms: mean(&planning_ms_values),
        median_execution_ms: median(&measured_ms),
        mean_execution_ms: mean(&measured_ms),
        stddev_execution_ms: stddev(&measured_ms),
        min_execution_ms: measured_ms.iter().copied().fold(f64::INFINITY, f64::min),
        max_execution_ms: measured_ms
            .iter()
            .copied()
            .fold(f64::NEG_INFINITY, f64::max),
        p95_execution_ms: percentile(&measured_ms, 0.95),
        coefficient_of_variation: coefficient_of_variation(&measured_ms),
        all_iteration_ms: join_ms(&measured_ms),
        warmup_iteration_ms: join_ms(&warmup_ms),
        output_rows: last_stats.rows,
        output_columns: last_stats.columns,
        output_batches: last_stats.batches,
        output_bytes_estimate: last_stats.bytes_estimate,
        success: true,
        error_message: String::new(),
        skip_reason: String::new(),
        explain_path,
        explain_analyze_path,
        notes: query.notes.clone(),
    };

    Ok((aggregate, iteration_rows))
}

fn compatibility_skip_reason(query: &QuerySpec, dataset: &DatasetSpec) -> Option<String> {
    let selector = &query.dataset_selector;
    if let Some(values) = &selector.presets_any {
        if !values.iter().any(|value| value == &dataset.preset) {
            return Some(format!(
                "dataset preset '{}' not in selector",
                dataset.preset
            ));
        }
    }
    if let Some(values) = &selector.shapes_any {
        if !values.iter().any(|value| value == &dataset.shape) {
            return Some(format!("dataset shape '{}' not in selector", dataset.shape));
        }
    }
    if let Some(values) = &selector.operators_any {
        if !values.iter().any(|value| value == &dataset.operator) {
            return Some(format!(
                "dataset operator '{}' not in selector",
                dataset.operator
            ));
        }
    }
    if let Some(min_columns) = selector.min_columns {
        if dataset.columns < min_columns {
            return Some(format!(
                "dataset has {} columns, needs at least {min_columns}",
                dataset.columns
            ));
        }
    }
    if let Some(max_columns) = selector.max_columns {
        if dataset.columns > max_columns {
            return Some(format!(
                "dataset has {} columns, max allowed is {max_columns}",
                dataset.columns
            ));
        }
    }
    let columns = inferred_columns(dataset);
    for required in &query.required_columns {
        if !columns.contains(required) {
            return Some(format!(
                "dataset does not contain required column '{required}'"
            ));
        }
    }
    None
}

fn inferred_columns(dataset: &DatasetSpec) -> HashSet<String> {
    let mut columns = HashSet::new();
    columns.insert("id".to_string());

    match dataset.shape.as_str() {
        "mixed" => {
            columns.insert("group_key".to_string());
            columns.insert("flag".to_string());
            for index in 3..dataset.columns {
                columns.insert(format!("metric_{index:04}"));
            }
        }
        "groupby_skew" => {
            columns.insert("group_key".to_string());
            for index in 2..dataset.columns {
                columns.insert(format!("metric_{index:04}"));
            }
        }
        "string_heavy" => {
            columns.insert("group_key".to_string());
            for index in 2..dataset.columns {
                if index % 2 == 0 {
                    columns.insert(format!("str_{index:04}"));
                } else {
                    columns.insert(format!("metric_{index:04}"));
                }
            }
        }
        "sort_random" | "sort_ordered" => {
            columns.insert("sort_key".to_string());
            for index in 2..dataset.columns {
                columns.insert(format!("metric_{index:04}"));
            }
        }
        "join_fact" => {
            columns.insert("join_key".to_string());
            columns.insert("group_key".to_string());
            for index in 3..dataset.columns {
                columns.insert(format!("metric_{index:04}"));
            }
        }
        _ => {
            for index in 1..dataset.columns {
                columns.insert(format!("metric_{index:04}"));
            }
        }
    }

    columns
}

fn preset_matches(preset: &str, dataset: &DatasetSpec) -> bool {
    match preset {
        "all" => true,
        "all-small" => dataset.preset == "smoke" || dataset.preset == "small",
        "selected-medium" => {
            matches!(
                dataset.name.as_str(),
                "medium_scan_narrow_100k"
                    | "medium_scan_100k_25c"
                    | "medium_filter_mixed_100k"
                    | "medium_groupby_skew_100k"
                    | "medium_groupby_uniform_100k"
                    | "medium_sort_random_100k"
                    | "medium_join_fact_100k"
            )
        }
        "selected-large" => {
            matches!(
                dataset.name.as_str(),
                "large_scan_narrow_1m"
                    | "large_filter_mixed_1m"
                    | "large_groupby_skew_1m"
                    | "large_sort_random_1m"
                    | "large_join_fact_1m"
            )
        }
        other => dataset.preset == other,
    }
}

fn result_tier(preset: &str) -> &'static str {
    match preset {
        "smoke" => "smoke",
        "small" | "all-small" => "small",
        "medium" | "selected-medium" => "medium",
        "large" | "selected-large" => "large",
        "scale10m" => "scale10m",
        "stress" => "stress",
        _ => "other",
    }
}

fn output_stats(batches: &[RecordBatch]) -> QueryOutputStats {
    let rows = batches.iter().map(RecordBatch::num_rows).sum();
    let columns = batches.first().map(RecordBatch::num_columns).unwrap_or(0);
    let bytes_estimate = batches
        .iter()
        .flat_map(|batch| batch.columns())
        .map(|array| array.get_array_memory_size())
        .sum();

    QueryOutputStats {
        rows,
        columns,
        batches: batches.len(),
        bytes_estimate,
    }
}

fn read_json<T: for<'de> Deserialize<'de>>(path: &Path) -> Result<T> {
    let bytes = fs::read(path).with_context(|| format!("read {}", path_string(path)))?;
    serde_json::from_slice(&bytes).with_context(|| format!("parse JSON {}", path_string(path)))
}

fn write_csv<T: Serialize>(path: &Path, records: &[T]) -> Result<()> {
    let mut writer = csv::Writer::from_path(path)?;
    for record in records {
        writer.serialize(record)?;
    }
    writer.flush()?;
    Ok(())
}

fn write_jsonl<T: Serialize>(path: &Path, records: &[T]) -> Result<()> {
    let mut file = File::create(path)?;
    for record in records {
        serde_json::to_writer(&mut file, record)?;
        writeln!(file)?;
    }
    Ok(())
}

fn resolve_path(manifest_dir: &Path, path: &Path) -> PathBuf {
    if path.is_absolute() {
        path.to_path_buf()
    } else {
        manifest_dir.join(path)
    }
}

fn resolve_repoish_path(manifest_dir: &Path, path: &Path) -> PathBuf {
    if path.is_absolute() {
        return path.to_path_buf();
    }

    let mut components = path.components();
    if let Some(first) = components.next() {
        if first.as_os_str() == "datafusion-demo" {
            if let Some(parent) = manifest_dir.parent() {
                return parent.join(path);
            }
        }
    }
    manifest_dir.join(path)
}

fn path_string(path: &Path) -> String {
    path.to_string_lossy().to_string()
}

fn git_commit(manifest_dir: &Path) -> String {
    Command::new("git")
        .args(["rev-parse", "--short", "HEAD"])
        .current_dir(manifest_dir)
        .output()
        .ok()
        .and_then(|output| {
            if output.status.success() {
                Some(String::from_utf8_lossy(&output.stdout).trim().to_string())
            } else {
                None
            }
        })
        .filter(|value| !value.is_empty())
        .unwrap_or_else(|| "unknown".to_string())
}

fn join_ms(values: &[f64]) -> String {
    values
        .iter()
        .map(|value| format!("{value:.6}"))
        .collect::<Vec<_>>()
        .join("|")
}

fn mean(values: &[f64]) -> f64 {
    if values.is_empty() {
        return 0.0;
    }
    values.iter().sum::<f64>() / values.len() as f64
}

fn median(values: &[f64]) -> f64 {
    if values.is_empty() {
        return 0.0;
    }
    let mut sorted = values.to_vec();
    sorted.sort_by(|a, b| a.total_cmp(b));
    let mid = sorted.len() / 2;
    if sorted.len() % 2 == 0 {
        (sorted[mid - 1] + sorted[mid]) / 2.0
    } else {
        sorted[mid]
    }
}

fn percentile(values: &[f64], pct: f64) -> f64 {
    if values.is_empty() {
        return 0.0;
    }
    let mut sorted = values.to_vec();
    sorted.sort_by(|a, b| a.total_cmp(b));
    let index = ((sorted.len() - 1) as f64 * pct).ceil() as usize;
    sorted[index.min(sorted.len() - 1)]
}

fn stddev(values: &[f64]) -> f64 {
    if values.len() < 2 {
        return 0.0;
    }
    let avg = mean(values);
    let variance = values
        .iter()
        .map(|value| {
            let delta = value - avg;
            delta * delta
        })
        .sum::<f64>()
        / (values.len() as f64 - 1.0);
    variance.sqrt()
}

fn coefficient_of_variation(values: &[f64]) -> f64 {
    let avg = mean(values);
    if avg == 0.0 {
        return 0.0;
    }
    stddev(values) / avg
}
