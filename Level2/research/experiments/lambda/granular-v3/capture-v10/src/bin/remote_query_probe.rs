//! Tiny Q6 correctness/ownership probe. This is not a TPC-H scale-factor run.
#[path = "../worker_chunk_ipc.rs"]
mod worker_chunk_ipc;
#[path = "worker_remote_trace.rs"]
mod worker_remote_trace;

use anyhow::{bail, ensure, Context, Result};
use datafusion::arrow::{
    array::{Date32Array, Float64Array},
    datatypes::{DataType, Field, Schema},
    record_batch::RecordBatch,
};
use edinburgh_granular_v3::{
    execute, prepare, resources, sha256, verify_inputs,
    telemetry_allocations::{with_scope, ScopedGlobalAlloc, WORKER_TELEMETRY_HEAP_BYTES},
    InputFile, QuerySpec,
};
use parquet::{arrow::ArrowWriter, basic::Compression, file::properties::WriterProperties};
use serde_json::json;
use std::{
    fs,
    io::{self, BufRead, Write},
    process,
    sync::Arc,
};

#[global_allocator]
static WORKER_ALLOCATOR: ScopedGlobalAlloc = ScopedGlobalAlloc::new();

fn main() -> Result<()> {
    WORKER_ALLOCATOR.initialize(WORKER_TELEMETRY_HEAP_BYTES)?;
    let mut args = std::env::args().skip(1);
    let attempt = args.next().context("attempt id")?;
    let request = args.next().context("request id")?;
    let prefix = args.next().context("artifact prefix")?;
    if let Some(flag) = args.next() {
        ensure!(
            flag == "--rounds" && args.next().as_deref() == Some("1"),
            "query probe supports one round"
        );
    }
    ensure!(args.next().is_none(), "unexpected arguments");
    let data = std::path::PathBuf::from(format!("/tmp/query-fixture-{}", process::id()));
    fs::create_dir(&data)?;
    let rows = 4096;
    let date = (chrono::NaiveDate::from_ymd_opt(1994, 6, 1).unwrap()
        - chrono::NaiveDate::from_ymd_opt(1970, 1, 1).unwrap())
    .num_days() as i32;
    let schema = Arc::new(Schema::new(vec![
        Field::new("l_extendedprice", DataType::Float64, false),
        Field::new("l_discount", DataType::Float64, false),
        Field::new("l_quantity", DataType::Float64, false),
        Field::new("l_shipdate", DataType::Date32, false),
    ]));
    let batch = RecordBatch::try_new(
        schema.clone(),
        vec![
            Arc::new(Float64Array::from(vec![100.0; rows])),
            Arc::new(Float64Array::from(
                (0..rows)
                    .map(|i| if i % 2 == 0 { 0.06 } else { 0.1 })
                    .collect::<Vec<_>>(),
            )),
            Arc::new(Float64Array::from(vec![10.0; rows])),
            Arc::new(Date32Array::from(vec![date; rows])),
        ],
    )?;
    let file = data.join("lineitem.parquet");
    let properties = WriterProperties::builder()
        .set_compression(Compression::SNAPPY)
        .set_dictionary_enabled(false)
        .set_max_row_group_size(128)
        .set_data_page_row_count_limit(32)
        .set_write_batch_size(32)
        .build();
    let mut writer = ArrowWriter::try_new(fs::File::create(&file)?, schema, Some(properties))?;
    writer.write(&batch)?;
    writer.close()?;
    drop(batch);
    let bytes = fs::read(&file)?;
    let input = InputFile {
        table: "lineitem".into(),
        size_bytes: bytes.len() as u64,
        sha256: sha256(&bytes),
        rows: rows as u64,
        columns: 4,
        key: String::new(),
        version_id: None,
    };
    drop(bytes);
    datafusion::physical_plan::granular_instrumentation::install().map_err(anyhow::Error::msg)?;
    let target = resources::discover_target_identity(process::id())?;
    let trace = with_scope(|| {
        worker_remote_trace::RemoteTrace::begin(
            &attempt,
            &request,
            &prefix,
            true,
            process::id(),
            target.start_ticks,
        )
    })?;
    let context = trace.context();
    for ordinal in 0..1000 {
        context.event(
            "qualification.local_remote_event",
            granular_trace::Outcome::Returned,
            ordinal,
            176,
        );
    }
    with_scope(|| {
        context.metadata(
            "qualification/local_remote_metadata",
            json!({
                "workload":"TINY_Q6_SNAPPY_LOCAL_ONLY", "rows":rows, "round":1,
                "not_tpch_scale_factor_measurement":true,
            }),
        )
    });
    // Independently known sum: half of the rows pass; each contributes 100 * .06.
    let reference = with_scope(|| json!({"rows":[{"revenue":(rows / 2) as f64 * 6.0}]}));
    let runtime = tokio::runtime::Builder::new_multi_thread()
        .worker_threads(2)
        .enable_all()
        .build()?;
    let (outcome, verification) = runtime.block_on(context.instrument("qualification.q6_worker", async {
        let verification = verify_inputs(&data, std::slice::from_ref(&input), "Q6").await?;
        ensure!(verification.as_array().is_some_and(|records|
            records.len() == 1 && records.iter().all(|record| record["success"] == true)),
            "tiny Q6 input verification failed");
        context.metadata_ref("qualification/input_verification", &verification);
        let prepared = prepare(
            QuerySpec {
                query: "Q6".into(),
                scale_factor: 1,
                memory_mb: 1769,
                target_partitions: 2,
            },
            &data,
            &data.join("spill"),
            &[input],
        )
        .await?;
        Ok::<_, anyhow::Error>((execute(prepared, Some(&reference), &context).await, verification))
    }))?;
    ensure!(
        outcome["query_success"] == true && outcome["correctness_success"] == true,
        "tiny Q6 correctness failure: {}",
        outcome["failure"]
    );
    with_scope(|| context.metadata_ref("qualification/worker_outcome", &outcome));
    drop(context);
    let result = with_scope(|| trace.finish());
    let heap = WORKER_ALLOCATOR.heap().context("worker heap")?.snapshot();
    println!(
        "WORKER_FINISHED {}",
        json!({
            "round":1,"event_count":1000,"worker_pid":process::id(),"worker_start_ticks":target.start_ticks,
            "trace_status":result.status,"trace_complete":result.complete,"index":result.index,
            "failure":result.failure,"workload":"TINY_Q6_SNAPPY_LOCAL_ONLY",
            "query_success":outcome["query_success"],"correctness_success":outcome["correctness_success"],
            "input_rows":rows,"expected_revenue":(rows / 2) as f64 * 6.0,
            "input_verification_success":verification[0]["success"],
            "input_verification":verification,
            "heap":{"capacity_bytes":heap.capacity_bytes,"charged_peak_bytes":heap.charged_peak_bytes,
                "requested_peak_bytes":heap.requested_peak_bytes,"denied_allocations":heap.denied_allocations}
        })
    );
    io::stdout().flush()?;
    if !result.complete {
        bail!("tiny query trace incomplete");
    }
    println!("WORKER_WAITING_FOR_RUNTIME_DONE");
    io::stdout().flush()?;
    let mut line = String::new();
    io::stdin().lock().read_line(&mut line)?;
    ensure!(
        line.trim() == "RUNTIME_DONE",
        "runtime completion release missing"
    );
    fs::remove_dir_all(data)?;
    Ok(())
}
