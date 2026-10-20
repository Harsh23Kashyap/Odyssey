//! Executed source-boundary qualification. Tiny fixtures are coverage evidence,
//! not campaign performance or an overhead-admission decision.
use arrow::{
    array::{Int64Array, StringArray},
    datatypes::{DataType, Field, Schema},
    record_batch::RecordBatch,
};
use datafusion::arrow;
use datafusion::{
    physical_plan::{collect, granular_instrumentation},
    prelude::*,
};
use granular_trace::{Recorder, TraceConfig};
use parquet::{arrow::ArrowWriter, basic::Compression, file::properties::WriterProperties};
use std::{fs::File, path::PathBuf, sync::Arc};

fn scratch() -> PathBuf {
    // Wall-clock precision is not a uniqueness guarantee for parallel tests.
    // Exclusive creation also prevents silently adopting another test's tree.
    let base = std::env::var_os("CAPTURE_FIXTURE_EVIDENCE_DIR")
        .map(PathBuf::from)
        .unwrap_or_else(std::env::temp_dir);
    std::fs::create_dir_all(&base).unwrap();
    let p = base.join(format!(
        "granular-source-qualification-{}-{}",
        std::process::id(),
        uuid::Uuid::new_v4(),
    ));
    std::fs::create_dir(&p).unwrap();
    p
}
#[test]
fn parallel_fixture_directories_have_exclusive_ownership() {
    use std::{collections::HashSet, sync::Barrier};
    let barrier = Arc::new(Barrier::new(16));
    let workers = (0..16)
        .map(|_| {
            let barrier = barrier.clone();
            std::thread::spawn(move || {
                let mut paths = Vec::new();
                for _ in 0..16 {
                    barrier.wait();
                    let path = scratch();
                    std::fs::write(path.join("owner"), uuid::Uuid::new_v4().to_string()).unwrap();
                    paths.push(path);
                }
                paths
            })
        })
        .collect::<Vec<_>>();
    let paths = workers
        .into_iter()
        .flat_map(|worker| worker.join().unwrap())
        .collect::<Vec<_>>();
    let unique: HashSet<_> = paths.iter().collect();
    assert_eq!(unique.len(), 256);
    for path in paths {
        assert!(path.join("owner").exists());
        std::fs::remove_dir_all(path).unwrap();
    }
}

fn fixture(path: &std::path::Path, codec: Compression) {
    let schema = Arc::new(Schema::new(vec![
        Field::new("id", DataType::Int64, false),
        Field::new("k", DataType::Utf8, false),
        Field::new("v", DataType::Int64, true),
    ]));
    let batch = RecordBatch::try_new(
        schema.clone(),
        vec![
            Arc::new(Int64Array::from((0..1024).collect::<Vec<i64>>())),
            Arc::new(StringArray::from(
                (0..1024)
                    .map(|i| if i % 2 == 0 { "even" } else { "odd" })
                    .collect::<Vec<_>>(),
            )),
            Arc::new(Int64Array::from(
                (0..1024)
                    .map(|i| if i % 19 == 0 { None } else { Some(i % 13) })
                    .collect::<Vec<Option<i64>>>(),
            )),
        ],
    )
    .unwrap();
    let props = WriterProperties::builder()
        .set_compression(codec)
        .set_max_row_group_size(128)
        .set_data_page_row_count_limit(32)
        .set_write_batch_size(32)
        .build();
    let mut writer =
        ArrowWriter::try_new(File::create(path).unwrap(), schema, Some(props)).unwrap();
    writer.write(&batch).unwrap();
    writer.close().unwrap();
}

fn validate_parquet_identity_records(
    path: &std::path::Path,
    summary: &granular_trace::TraceSummary,
) {
    use std::collections::{HashMap, HashSet};
    let mut pages = HashMap::new();
    let mut batches = HashMap::new();
    let mut native = HashMap::<(u64, u64), HashSet<(u64, u64)>>::new();
    let mut decoded = Vec::new();
    for chunk in &summary.chunks {
        let bytes = std::fs::read(path.join(&chunk.filename)).unwrap();
        assert_eq!(&bytes[..8], b"GTRACE3\0");
        assert_eq!((bytes.len() - 8) % 176, 0);
        for bytes in bytes[8..].chunks_exact(176) {
            let mut record = [0_u64; 22];
            for (value, bytes) in record.iter_mut().zip(bytes.chunks_exact(8)) {
                *value = u64::from_le_bytes(bytes.try_into().unwrap());
            }
            let name = summary.boundaries[&record[5]].as_str();
            if record[6] == 4 && name == "parquet.page.reader_ordinal" {
                assert!(pages.insert(record[14], (record[16], record[17])).is_none());
            }
            if record[6] == 4 && name == "parquet.batch.reader_ordinal" {
                assert!(batches
                    .insert(record[15], (record[16], record[17]))
                    .is_none());
            }
            if record[6] == 4 && name == "parquet.page.native_type" {
                decoded.push((record[14], record[16], record[17]));
            }
            if record[6] == 2
                && matches!(
                    name,
                    "parquet.page.decode_setup"
                        | "parquet.codec.decompress"
                        | "parquet.values.decode"
                        | "parquet.level.definition"
                        | "parquet.level.repetition"
                )
            {
                for field in &record[11..15] {
                    assert_ne!(*field, u64::MAX, "missing identity on {name}");
                }
            }
        }
    }
    for (page_id, index, page_type) in decoded {
        let (reader, _) = pages[&page_id];
        native
            .entry((reader, index))
            .or_default()
            .insert((page_id, page_type));
    }
    assert!(
        native
            .values()
            .any(|pages| pages.iter().any(|(_, kind)| *kind == 2)
                && pages.iter().any(|(_, kind)| matches!(*kind, 0 | 3))),
        "dictionary and first data page must retain separate page IDs despite sharing native index"
    );
    assert_eq!(pages.values().collect::<HashSet<_>>().len(), pages.len());
    assert_eq!(
        batches.values().collect::<HashSet<_>>().len(),
        batches.len()
    );
    assert!(
        batches.values().any(|(_, ordinal)| *ordinal > 0),
        "decode-call ordinals never advanced"
    );
    validate_complete_trace(path);
}

fn validate_complete_trace(path: &std::path::Path) {
    let output = std::process::Command::new("python3")
        .arg(std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("python/trace_reader.py"))
        .arg(path)
        .output()
        .unwrap();
    assert!(
        output.status.success(),
        "identity audit failed: {} {}",
        String::from_utf8_lossy(&output.stdout),
        String::from_utf8_lossy(&output.stderr)
    );
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn real_parquet_codec_predicate_join_aggregate_sort_and_repeat_isolation() {
    granular_instrumentation::install().unwrap();
    let root = scratch();
    for (name, codec) in [
        ("snappy", Compression::SNAPPY),
        ("plain", Compression::UNCOMPRESSED),
    ] {
        let file = root.join(format!("{name}.parquet"));
        fixture(&file, codec);
        use parquet::file::reader::{FileReader, SerializedFileReader};
        let metadata_reader = SerializedFileReader::new(File::open(&file).unwrap()).unwrap();
        let metadata = metadata_reader.metadata();
        assert_eq!(metadata.num_row_groups(), 8);
        assert_eq!(metadata.file_metadata().num_rows(), 1024);
        std::fs::write(root.join(format!("shape-{name}.json")),serde_json::to_vec_pretty(&serde_json::json!({"codec":format!("{codec:?}"),"rows":metadata.file_metadata().num_rows(),"row_groups":metadata.num_row_groups(),"fields":["id: nonnull Int64","k: nonnull Utf8","v: nullable Int64"],"nulls_inserted_every":19,"actual_encodings":metadata.row_groups().iter().map(|rg|rg.columns().iter().map(|c|format!("{:?}",c.encodings())).collect::<Vec<_>>()).collect::<Vec<_>>()})).unwrap()).unwrap();
        let mut baseline = None;
        for enabled in [false, true] {
            let config = TraceConfig {
                enabled,
                invocation_id: format!("{name}-{enabled}"),
                ..Default::default()
            };
            let path = root.join(format!("trace-{name}-{enabled}"));
            let recorder = Recorder::start(config, &path).unwrap();
            let trace = recorder.context();
            let (batches,plan_text)=trace.instrument("fixture.query",async {
    let cfg=SessionConfig::new().with_target_partitions(2).set_bool("datafusion.execution.parquet.pushdown_filters",true);
    let ctx=SessionContext::new_with_config(cfg);ctx.register_parquet("p",file.to_str().unwrap(),ParquetReadOptions::default()).await.unwrap();
    let plan=ctx.sql("SELECT l.k, SUM(l.v+r.v) AS total FROM p l JOIN p r ON l.id=r.id WHERE l.v>3 GROUP BY l.k ORDER BY total DESC, l.k LIMIT 10").await.unwrap().create_physical_plan().await.unwrap();
    let text=datafusion::physical_plan::displayable(plan.as_ref()).indent(true).to_string();
    granular_instrumentation::register_plan(&trace,plan.as_ref());(collect(plan,ctx.task_ctx()).await.unwrap(),text)
   }).await;
            let result = arrow::util::pretty::pretty_format_batches(&batches)
                .unwrap()
                .to_string();
            let summary = recorder.finish().unwrap();
            assert!(summary.complete, "{summary:?}");
            if !enabled {
                baseline = Some((result, plan_text));
                assert_eq!(summary.attempted_events, 0);
            } else {
                assert_eq!(
                    baseline.as_ref(),
                    Some(&(result, plan_text)),
                    "instrumentation changed rows or optimized physical plan"
                );
                let names = summary
                    .boundaries
                    .values()
                    .map(String::as_str)
                    .collect::<Vec<_>>();
                for required in [
                    "planning.sql_parse",
                    "planning.analyzer.rule",
                    "planning.logical_optimizer.rule",
                    "planning.physical_optimizer.rule",
                    "operator.poll",
                    "operator.stream_identity",
                    "operator.stream_poll_identity",
                    "join.build.evaluate_keys",
                    "join.build.hash_keys",
                    "join.build.table_insert",
                    "join.probe.hash_table_lookup",
                    "join.probe.equality_and_filter_indices",
                    "parquet.predicate.evaluate",
                    "parquet.predicate.fetch",
                    "parquet.projection.fetch",
                    "parquet.data.encoding_values",
                    "parquet.dictionary.install",
                    "parquet.data.dictionary_link",
                    "parquet.values.requested_produced",
                    "parquet.footer.thrift_parse",
                    "parquet.null.pad_values",
                    "parquet.null.bitmap_consume",
                    "parquet.batch.decode_to_arrow",
                    "parquet.predicate.decode_evaluate",
                    "parquet.values.decode",
                    "parquet.level.definition",
                    "join.build.hash_and_insert",
                    "join.probe.lookup",
                    "aggregate.accumulator.update",
                ] {
                    assert!(
                        names.contains(&required),
                        "missing {required}; observed {names:?}"
                    );
                }
                assert_eq!(
                    names.contains(&"parquet.codec.decompress"),
                    name == "snappy"
                );
                assert!(summary.written_events > 100);
                validate_parquet_identity_records(&path, &summary);
            }
        }
    }
    std::fs::write(root.join("scenario-checks.json"),serde_json::to_vec_pretty(&serde_json::json!({"compressed_pages":true,"uncompressed_pages":true,"dictionary_decode":true,"predicate_decode":true,"projected_column_decode":true,"nullable_data":true,"nonnullable_data":true,"multi_partition":true,"join_build_probe":true,"aggregation_update_merge":true,"consecutive_invocation_isolation":true,"on_off_plan_and_result_parity":true,"strict_page_batch_identity":true})).unwrap()).unwrap();
    finish_fixture(&root);
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn auxiliary_repartition_and_real_ipc_snappy_roundtrips() {
    use arrow::array::Date32Array;
    use edinburgh_granular_v3::{auxiliary, sha256, InputFile};
    granular_instrumentation::install().unwrap();
    let root = scratch();
    let file = root.join("lineitem.parquet");
    let schema = Arc::new(Schema::new(vec![
        Field::new("l_orderkey", DataType::Int64, false),
        Field::new("l_linenumber", DataType::Int64, false),
        Field::new("l_quantity", DataType::Int64, false),
        Field::new("l_extendedprice", DataType::Int64, false),
        Field::new("l_shipdate", DataType::Date32, false),
    ]));
    let batch = RecordBatch::try_new(
        schema.clone(),
        vec![
            Arc::new(Int64Array::from(
                (0..1200).map(|i| i / 3).collect::<Vec<i64>>(),
            )),
            Arc::new(Int64Array::from(
                (0..1200).map(|i| i % 3).collect::<Vec<i64>>(),
            )),
            Arc::new(Int64Array::from(vec![4; 1200])),
            Arc::new(Int64Array::from(vec![10; 1200])),
            Arc::new(Date32Array::from(vec![10000; 1200])),
        ],
    )
    .unwrap();
    let mut writer = ArrowWriter::try_new(
        File::create(&file).unwrap(),
        schema,
        Some(
            WriterProperties::builder()
                .set_compression(Compression::SNAPPY)
                .build(),
        ),
    )
    .unwrap();
    writer.write(&batch).unwrap();
    writer.close().unwrap();
    let data = std::fs::read(&file).unwrap();
    let inputs = vec![InputFile {
        table: "lineitem".into(),
        size_bytes: data.len() as u64,
        sha256: sha256(&data),
        rows: 1200,
        columns: 5,
        key: String::new(),
        version_id: None,
    }];
    for cell in ["T14-sf1-m1769-n2", "Wipc-1000-m1769", "Wparquet-1000-m1769"] {
        let path = root.join(cell);
        std::fs::create_dir(&path).unwrap();
        let recorder = Recorder::start(
            TraceConfig {
                invocation_id: cell.into(),
                ..Default::default()
            },
            path.join("trace"),
        )
        .unwrap();
        let trace = recorder.context();
        let result = trace
            .instrument(
                "fixture.auxiliary",
                auxiliary::run(
                    cell,
                    &root,
                    &path.join("spill"),
                    &path.join("artifacts"),
                    &inputs,
                    &trace,
                    None,
                    None,
                ),
            )
            .await
            .unwrap();
        assert!(path.join("artifacts/pre-collection.json").exists());
        let plan_recorder = Recorder::start(
            TraceConfig {
                invocation_id: format!("{cell}-plan-only"),
                ..Default::default()
            },
            path.join("plan-only-trace"),
        )
        .unwrap();
        let plan_trace = plan_recorder.context();
        let prepared = plan_trace
            .instrument(
                "fixture.plan_only",
                auxiliary::plan_only(
                    cell,
                    &root,
                    &path.join("plan-only-spill"),
                    &path.join("plan-only-artifacts"),
                    &inputs,
                    &plan_trace,
                ),
            )
            .await
            .unwrap();
        assert_eq!(prepared["query_executed"], false);
        assert_eq!(prepared["execution_status"], "NOT_STARTED");
        assert_eq!(
            prepared["feature_snapshots"]["postplan"]["plan_fingerprint"],
            result["feature_snapshots"]["postplan"]["plan_fingerprint"]
        );
        assert_eq!(
            prepared["feature_snapshots"]["postplan"]["physical_plan"],
            result["feature_snapshots"]["postplan"]["physical_plan"]
        );
        let plan_summary = plan_recorder.finish().unwrap();
        assert!(plan_summary.complete);
        assert!(!plan_summary
            .boundaries
            .values()
            .any(|b| b == "operator.execute" || b == "operator.poll" || b == "aux.stream.next"));
        assert_eq!(result["query_success"], true);
        assert!(
            result["nodes"]
                .as_array()
                .unwrap()
                .iter()
                .any(|n| n["name"] == "RepartitionExec")
                || cell.starts_with('W')
        );
        if cell.starts_with('W') {
            assert_eq!(
                result["correctness"]["status"],
                "ENCODING_ROUNDTRIP_VALIDATED"
            );
            assert_eq!(result["fixture_digest"]["rows"], 1000)
        } else {
            assert_eq!(result["digest"]["rows"], 1200);
            assert_eq!(
                result["correctness"]["status"],
                "MISSING_INDEPENDENT_REFERENCE"
            )
        }
        let summary = recorder.finish().unwrap();
        assert!(summary.complete, "{summary:?}");
        validate_complete_trace(&path.join("trace"));
        if cell.starts_with("Wparquet") {
            assert!(summary
                .boundaries
                .values()
                .any(|v| v.starts_with("parquet.codec.compress.")))
        }
    }
    let failure_root = root.join("persist-failure");
    std::fs::create_dir(&failure_root).unwrap();
    let recorder = Recorder::start(
        TraceConfig {
            invocation_id: "persist-failure".into(),
            ..Default::default()
        },
        failure_root.join("trace"),
    )
    .unwrap();
    let trace = recorder.context();
    let sink: auxiliary::SnapshotSink =
        Box::new(|_| Box::pin(async { Err(anyhow::anyhow!("injected persist failure")) }));
    let failure = trace
        .instrument(
            "fixture.prepersist_failure",
            auxiliary::run(
                "T14-sf1-m1769-n2",
                &root,
                &failure_root.join("spill"),
                &failure_root.join("artifacts"),
                &inputs,
                &trace,
                None,
                Some(&sink),
            ),
        )
        .await
        .unwrap();
    assert_eq!(failure["execution_status"], "NOT_STARTED");
    assert_eq!(
        failure["failure"]["category"],
        "PRE_EXECUTION_PERSIST_FAILURE"
    );
    assert!(!failure["nodes"].as_array().unwrap().is_empty());
    let summary = recorder.finish().unwrap();
    assert!(summary.complete);
    assert!(!summary
        .boundaries
        .values()
        .any(|b| b == "operator.execute" || b == "operator.poll"));
    finish_fixture(&root);
}

fn finish_fixture(root: &std::path::Path) {
    if std::env::var_os("CAPTURE_FIXTURE_EVIDENCE_DIR").is_some() {
        std::fs::write(root.join("fixture-passed.json"),serde_json::to_vec_pretty(&serde_json::json!({"passed":true,"scope":"local instrumented fixture, not AWS or overhead admission"})).unwrap()).unwrap();
        println!("RETAINED_FIXTURE {}", root.display());
    } else {
        std::fs::remove_dir_all(root).unwrap();
    }
}
fn raw_records(path: &std::path::Path, summary: &granular_trace::TraceSummary) -> Vec<[u64; 22]> {
    let mut records = Vec::new();
    for chunk in &summary.chunks {
        let bytes = std::fs::read(path.join(&chunk.filename)).unwrap();
        for data in bytes[8..].chunks_exact(176) {
            let mut row = [0; 22];
            for (value, bytes) in row.iter_mut().zip(data.chunks_exact(8)) {
                *value = u64::from_le_bytes(bytes.try_into().unwrap());
            }
            records.push(row);
        }
    }
    records
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn scalar_filter_projection_topk_expression_and_stream_identity() {
    use futures::StreamExt;
    granular_instrumentation::install().unwrap();
    let root = scratch();
    let file = root.join("plain.parquet");
    fixture(&file, Compression::UNCOMPRESSED);
    let queries = [
        "SELECT SUM(CAST(v AS DOUBLE)*2.5) AS total FROM p WHERE id % 3 > 0",
        "SELECT id, CASE WHEN v > 3 THEN abs(v) ELSE 0 END AS x FROM p ORDER BY x DESC,id LIMIT 7",
    ];
    let mut baseline = Vec::new();
    for enabled in [false, true] {
        let path = root.join(format!("trace-{enabled}"));
        let recorder = Recorder::start(
            TraceConfig {
                enabled,
                invocation_id: format!("scalar-{enabled}"),
                ..Default::default()
            },
            &path,
        )
        .unwrap();
        let trace = recorder.context();
        trace.instrument("fixture.operator_suite",async {
            let cfg=SessionConfig::new().with_target_partitions(2).with_batch_size(64).set_bool("datafusion.execution.parquet.pushdown_filters",false);
            let ctx=SessionContext::new_with_config(cfg);
            ctx.register_parquet("p",file.to_str().unwrap(),ParquetReadOptions::default()).await.unwrap();
            for (index,sql) in queries.iter().enumerate(){
                let plan=ctx.sql(sql).await.unwrap().create_physical_plan().await.unwrap();
                let physical=datafusion::physical_plan::displayable(plan.as_ref()).indent(true).to_string();
                granular_instrumentation::register_plan(&trace,plan.as_ref());
                let batches=collect(plan.clone(),ctx.task_ctx()).await.unwrap();
                let rendered=arrow::util::pretty::pretty_format_batches(&batches).unwrap().to_string();
                let nodes=edinburgh_granular_v3::snapshot_plan(&plan);
                assert!(nodes.iter().any(|node|!node["metrics"].as_array().unwrap().is_empty()));
                std::fs::write(root.join(format!("result-{enabled}-{index}.json")),serde_json::to_vec_pretty(&serde_json::json!({"sql":sql,"plan":physical,"result":rendered,"native_after_stream_drop":nodes})).unwrap()).unwrap();
                if enabled {assert_eq!(baseline[index],(physical,rendered));}else{baseline.push((physical,rendered));}
            }
            // Explicitly terminate a real executed stream after one batch.
            let plan=ctx.sql("SELECT id,v FROM p").await.unwrap().create_physical_plan().await.unwrap();
            granular_instrumentation::register_plan(&trace,plan.as_ref());
            let mut stream=plan.execute_traced(0,ctx.task_ctx()).unwrap();
            assert!(stream.next().await.unwrap().is_ok());drop(stream);
        }).await;
        let summary = recorder.finish().unwrap();
        assert!(summary.complete, "{summary:?}");
        if enabled {
            let names = summary
                .boundaries
                .values()
                .map(String::as_str)
                .collect::<Vec<_>>();
            for required in [
                "aggregate.scalar.update",
                "aggregate.scalar.merge",
                "aggregate.scalar.finalize",
                "filter.predicate.evaluate",
                "filter.selection_and_output",
                "projection.expression",
                "sort.topk.heap_selection",
                "sort.topk.evaluate_keys",
                "expression.cast.kernel",
                "expression.binary.kernel_dispatch",
                "expression.case.evaluate",
                "expression.scalar_function.invoke",
            ] {
                assert!(names.contains(&required), "missing {required}; {names:?}");
            }
            let rows = raw_records(&path, &summary);
            let streams = rows
                .iter()
                .filter(|r| summary.boundaries[&r[5]] == "operator.stream_identity")
                .map(|r| r[16])
                .collect::<std::collections::HashSet<_>>();
            assert!(streams.len() > 3);
            for row in rows
                .iter()
                .filter(|r| summary.boundaries[&r[5]] == "operator.stream_poll_identity")
            {
                assert!(streams.contains(&row[16]));
            }
            assert!(rows
                .iter()
                .any(|r| summary.boundaries[&r[5]] == "operator.stream_drop"
                    && r[7] == granular_trace::Outcome::Cancelled as u64));
            validate_complete_trace(&path);
        }
    }
    std::fs::write(root.join("scenario-checks.json"),serde_json::to_vec_pretty(&serde_json::json!({"scalar_aggregation":true,"topk":true,"filter_projection":true,"expression_cast_binary_case_function":true,"on_off_result_and_plan_parity":true,"stream_instance_links":true,"early_limit_or_cancellation":true,"native_metrics_on_stream_drop":true})).unwrap()).unwrap();
    finish_fixture(&root);
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn actual_sort_spills_and_rereads_under_bounded_pool() {
    use datafusion::{
        datasource::MemTable,
        execution::{memory_pool::GreedyMemoryPool, runtime_env::RuntimeEnvBuilder},
    };
    granular_instrumentation::install().unwrap();
    let root = scratch();
    let path = root.join("trace");
    let recorder = Recorder::start(
        TraceConfig {
            invocation_id: "natural-sort-spill".into(),
            ..Default::default()
        },
        &path,
    )
    .unwrap();
    let trace = recorder.context();
    let schema = Arc::new(Schema::new(vec![Field::new("v", DataType::Int64, false)]));
    let mut input = Vec::new();
    for part in 0..64_i64 {
        input.push(
            RecordBatch::try_new(
                schema.clone(),
                vec![Arc::new(Int64Array::from(
                    (0..1024_i64)
                        .map(|i| (part * 1024 + i) * 7919 % 65536)
                        .collect::<Vec<_>>(),
                ))],
            )
            .unwrap(),
        );
    }
    let (rows, spill_count, nodes) = trace
        .instrument("fixture.sort_spill", async {
            let config = SessionConfig::new()
                .with_target_partitions(1)
                .with_batch_size(256)
                .with_sort_spill_reservation_bytes(32768)
                .with_sort_in_place_threshold_bytes(16384);
            let runtime = Arc::new(
                RuntimeEnvBuilder::new()
                    .with_memory_pool(Arc::new(GreedyMemoryPool::new(131072)))
                    .build()
                    .unwrap(),
            );
            let ctx = SessionContext::new_with_config_rt(config, runtime);
            ctx.register_table(
                "m",
                Arc::new(MemTable::try_new(schema, vec![input]).unwrap()),
            )
            .unwrap();
            let plan = ctx
                .sql("SELECT v FROM m ORDER BY v")
                .await
                .unwrap()
                .create_physical_plan()
                .await
                .unwrap();
            granular_instrumentation::register_plan(&trace, plan.as_ref());
            let batches = collect(plan.clone(), ctx.task_ctx()).await.unwrap();
            let values = batches
                .iter()
                .flat_map(|batch| {
                    batch
                        .column(0)
                        .as_any()
                        .downcast_ref::<Int64Array>()
                        .unwrap()
                        .values()
                        .iter()
                        .copied()
                })
                .collect::<Vec<_>>();
            assert_eq!(values, (0..65536_i64).collect::<Vec<_>>());
            let spill_count = plan.metrics().unwrap().spill_count().unwrap_or(0);
            assert!(spill_count > 0);
            (
                values.len(),
                spill_count,
                edinburgh_granular_v3::snapshot_plan(&plan),
            )
        })
        .await;
    let summary = recorder.finish().unwrap();
    assert!(summary.complete, "{summary:?}");
    for required in [
        "spill.file.write_all",
        "spill.file.read",
        "spill.ipc.read_and_decode",
        "sort.merge.pass_runs",
        "tempfile.file.unlink",
    ] {
        assert!(
            summary.boundaries.values().any(|name| name == required),
            "missing {required}"
        );
    }
    validate_complete_trace(&path);
    std::fs::write(root.join("scenario-checks.json"),serde_json::to_vec_pretty(&serde_json::json!({"sort_spill_write_read":true,"actual_sorted_rows":rows,"native_spill_count":spill_count,"bounded_pool_bytes":131072,"native_after_stream_drop":nodes,"correct_order_and_multiplicity":true})).unwrap()).unwrap();
    finish_fixture(&root);
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn plain_encoding_decimal_date_float_and_corrupt_page_are_observed() {
    use arrow::array::{Date32Array, Decimal128Array, Float64Array, Int32Array};
    use parquet::file::reader::{FileReader, SerializedFileReader};
    use std::io::{Seek, SeekFrom, Write};
    granular_instrumentation::install().unwrap();
    let root = scratch();
    let file = root.join("typed-plain.parquet");
    let schema = Arc::new(Schema::new(vec![
        Field::new("decimal_value", DataType::Decimal128(15, 2), false),
        Field::new("date_value", DataType::Date32, false),
        Field::new("float_value", DataType::Float64, true),
        Field::new("string_value", DataType::Utf8, false),
        Field::new("int32_value", DataType::Int32, false),
    ]));
    let batch = RecordBatch::try_new(
        schema.clone(),
        vec![
            Arc::new(
                Decimal128Array::from(vec![100_i128, 200, 300, 400])
                    .with_precision_and_scale(15, 2)
                    .unwrap(),
            ),
            Arc::new(Date32Array::from(vec![10000, 10001, 10002, 10003])),
            Arc::new(Float64Array::from(vec![
                Some(1.25),
                None,
                Some(3.5),
                Some(4.75),
            ])),
            Arc::new(StringArray::from(vec!["alpha", "beta", "gamma", "delta"])),
            Arc::new(Int32Array::from(vec![1, 2, 3, 4])),
        ],
    )
    .unwrap();
    let properties = WriterProperties::builder()
        .set_compression(Compression::SNAPPY)
        .set_dictionary_enabled(false)
        .build();
    let mut writer =
        ArrowWriter::try_new(File::create(&file).unwrap(), schema, Some(properties)).unwrap();
    writer.write(&batch).unwrap();
    writer.close().unwrap();
    let path = root.join("trace-typed");
    let recorder = Recorder::start(
        TraceConfig {
            invocation_id: "typed-plain".into(),
            ..Default::default()
        },
        &path,
    )
    .unwrap();
    let trace = recorder.context();
    trace
        .instrument("fixture.typed_plain", async {
            let ctx = SessionContext::new();
            ctx.register_parquet("p", file.to_str().unwrap(), ParquetReadOptions::default())
                .await
                .unwrap();
            let plan = ctx
                .sql("SELECT * FROM p")
                .await
                .unwrap()
                .create_physical_plan()
                .await
                .unwrap();
            granular_instrumentation::register_plan(&trace, plan.as_ref());
            let result = collect(plan, ctx.task_ctx()).await.unwrap();
            let combined = arrow::compute::concat_batches(&result[0].schema(), &result).unwrap();
            assert_eq!(combined.num_rows(), 4);
            assert_eq!(
                combined
                    .column(4)
                    .as_any()
                    .downcast_ref::<Int32Array>()
                    .unwrap()
                    .values()
                    .as_ref(),
                &[1, 2, 3, 4]
            );
            assert_eq!(
                combined
                    .column(0)
                    .as_any()
                    .downcast_ref::<Decimal128Array>()
                    .unwrap()
                    .values()
                    .as_ref(),
                &[100_i128, 200, 300, 400]
            );
            assert_eq!(
                combined
                    .column(1)
                    .as_any()
                    .downcast_ref::<Date32Array>()
                    .unwrap()
                    .values()
                    .as_ref(),
                &[10000, 10001, 10002, 10003]
            );
            assert_eq!(combined.column(2).null_count(), 1);
            assert_eq!(
                combined
                    .column(2)
                    .as_any()
                    .downcast_ref::<Float64Array>()
                    .unwrap()
                    .value(0),
                1.25
            );
            // DataFusion may produce Utf8View; compare display values without imposing storage layout.
            assert_eq!(
                arrow::util::display::array_value_to_string(combined.column(3).as_ref(), 2)
                    .unwrap(),
                "gamma"
            );
        })
        .await;
    let summary = recorder.finish().unwrap();
    assert!(summary.complete);
    validate_complete_trace(&path);
    let rows = raw_records(&path, &summary);
    assert!(rows
        .iter()
        .any(|r| summary.boundaries[&r[5]] == "parquet.data.encoding_values" && r[16] == 0));
    // Corrupt a page payload while retaining a parseable footer and SQL schema.
    let corrupt = root.join("corrupt.parquet");
    std::fs::copy(&file, &corrupt).unwrap();
    let reader = SerializedFileReader::new(File::open(&corrupt).unwrap()).unwrap();
    let metadata = reader.metadata().row_group(0).column(0);
    let data_offset = metadata.data_page_offset() as u64;
    drop(reader);
    let mut writer = std::fs::OpenOptions::new()
        .write(true)
        .open(&corrupt)
        .unwrap();
    writer.seek(SeekFrom::Start(data_offset)).unwrap();
    writer.write_all(&[0xff; 24]).unwrap();
    writer.sync_all().unwrap();
    drop(writer);
    let path = root.join("trace-corrupt");
    let recorder = Recorder::start(
        TraceConfig {
            invocation_id: "corrupt-page".into(),
            ..Default::default()
        },
        &path,
    )
    .unwrap();
    let trace = recorder.context();
    let failure = trace
        .instrument("fixture.corrupt_page", async {
            let ctx = SessionContext::new();
            ctx.register_parquet(
                "p",
                corrupt.to_str().unwrap(),
                ParquetReadOptions::default(),
            )
            .await
            .unwrap();
            let plan = ctx
                .sql("SELECT decimal_value FROM p")
                .await
                .unwrap()
                .create_physical_plan()
                .await
                .unwrap();
            granular_instrumentation::register_plan(&trace, plan.as_ref());
            collect(plan, ctx.task_ctx()).await.unwrap_err().to_string()
        })
        .await;
    let summary = recorder.finish().unwrap();
    assert!(summary.complete);
    validate_complete_trace(&path);
    assert!(raw_records(&path, &summary)
        .iter()
        .any(|r| r[7] == granular_trace::Outcome::Error as u64));
    std::fs::write(root.join("scenario-checks.json"),serde_json::to_vec_pretty(&serde_json::json!({"plain_decode":true,"primitive_input_types_tested":["decimal128(15,2)","date32[day]","float64","string","int32"],"additional_input_types_in_separate_fixture":["int64"],"exact_typed_values":true,"corrupt_page":true,"corrupt_page_returned_error":failure,"trace_complete_on_query_error":true,"corruption_offset":data_offset})).unwrap()).unwrap();
    finish_fixture(&root);
}
