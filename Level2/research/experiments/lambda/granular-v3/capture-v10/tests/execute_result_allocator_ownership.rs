use edinburgh_granular_v3::{
    assemble_execute_observation, telemetry_allocations::with_scope, verify_declared_inputs,
    InputFile, QuerySpec,
};
use serde_json::{json, Value};
use std::sync::Arc;
use telemetry_fixed_heap::ScopedGlobalAlloc;

#[global_allocator]
static TEST_ALLOCATOR: ScopedGlobalAlloc = ScopedGlobalAlloc::new();

#[tokio::test(flavor = "current_thread")]
async fn result_rows_keep_workload_allocator_ownership_through_execution_and_assembly() {
    TEST_ALLOCATOR.initialize(1024 * 1024).unwrap();

    // The wrapper is telemetry-owned, while DataFusion's greedy reservation
    // policy remains the same workload-owned pool underneath it.
    let pool = edinburgh_granular_v3::memory::TracingMemoryPool::greedy_shared(10);
    let wrapper_ptr = Arc::as_ptr(&pool).cast::<u8>();
    assert!(TEST_ALLOCATOR.owns_pointer(wrapper_ptr));
    let pool: Arc<dyn datafusion::execution::memory_pool::MemoryPool> = pool;
    assert!(matches!(
        pool.memory_limit(),
        datafusion::execution::memory_pool::MemoryLimit::Finite(10)
    ));
    let mut reservation =
        datafusion::execution::memory_pool::MemoryConsumer::new("shared-policy").register(&pool);
    reservation.try_grow(8).unwrap();
    assert_eq!(pool.reserved(), 8);
    assert!(reservation.try_grow(4).is_err());
    assert_eq!(pool.reserved(), 8);
    reservation.shrink(3);
    assert_eq!(pool.reserved(), 5);
    drop(reservation);
    assert_eq!(pool.reserved(), 0);
    drop(pool);

    // DataFusion's native metric registry and metric entry are created in the
    // telemetry heap, while their counters keep the same update semantics.
    let metrics = datafusion::physical_plan::metrics::ExecutionPlanMetricsSet::new();
    let output_rows =
        datafusion::physical_plan::metrics::MetricBuilder::new(&metrics).output_rows(0);
    let metric_snapshot = metrics.clone_inner();
    let metric_ptr = Arc::as_ptr(metric_snapshot.iter().next().unwrap()).cast::<u8>();
    assert!(TEST_ALLOCATOR.owns_pointer(metric_ptr));
    output_rows.add(5);
    assert_eq!(metric_snapshot.output_rows(), Some(5));
    drop(metric_snapshot);
    drop(output_rows);
    drop(metrics);

    // Parquet's per-file metrics copy an owned filename into each label.
    // Those native telemetry copies are made under the fixed heap as well.
    let filename = format!("s3://telemetry-test/{}", "f".repeat(256));
    let parquet_metrics = datafusion::physical_plan::metrics::ExecutionPlanMetricsSet::new();
    let _file_metrics = datafusion::datasource::physical_plan::ParquetFileMetrics::new(
        0,
        &filename,
        &parquet_metrics,
    );
    let parquet_snapshot = parquet_metrics.clone_inner();
    let stored_filename = parquet_snapshot
        .iter()
        .flat_map(|metric| metric.labels())
        .find(|label| label.name() == "filename")
        .expect("per-file metrics retain a filename label");
    assert_eq!(stored_filename.value(), filename);
    assert!(TEST_ALLOCATOR.owns_pointer(stored_filename.value().as_ptr()));
    drop(parquet_snapshot);
    drop(_file_metrics);
    drop(parquet_metrics);

    let rows = json!([{"payload":"workload-result-row"}]);
    let row_payload = rows[0]["payload"].as_str().unwrap().as_ptr();
    assert!(!TEST_ALLOCATOR.owns_pointer(row_payload));

    let snapshot = with_scope(|| json!({"plan":"telemetry-diagnostic"}));
    let diagnostic = snapshot["plan"].as_str().unwrap().as_ptr();
    assert!(TEST_ALLOCATOR.owns_pointer(diagnostic));

    let observation = assemble_execute_observation(
        QuerySpec {
            query: "Q1".into(),
            scale_factor: 1,
            memory_mb: 1769,
            target_partitions: 1,
        },
        true,
        true,
        Default::default(),
        snapshot,
        vec![],
        Value::Null,
        rows,
        Value::Null,
    );

    let observed_payload = observation["result_rows"][0]["payload"]
        .as_str()
        .unwrap()
        .as_ptr();
    assert_eq!(observed_payload, row_payload);
    assert!(!TEST_ALLOCATOR.owns_pointer(observed_payload));
    assert!(TEST_ALLOCATOR.owns_pointer(
        observation["feature_snapshots"]["postplan"]["plan"]
            .as_str()
            .unwrap()
            .as_ptr()
    ));

    let directory = std::env::temp_dir().join(format!("execute-scope-{}", uuid::Uuid::new_v4()));
    let recorder = granular_trace::Recorder::start(
        granular_trace::TraceConfig {
            enabled: false,
            invocation_id: "execute-result-ownership".into(),
            ..Default::default()
        },
        &directory,
    )
    .unwrap();
    let trace = recorder.context();
    let context = datafusion::prelude::SessionContext::new();
    let dataframe = context
        .sql("SELECT 'execute-workload-result' AS payload")
        .await
        .unwrap();
    let plan = dataframe.create_physical_plan().await.unwrap();
    let prepared = edinburgh_granular_v3::Prepared {
        spec: QuerySpec {
            query: "Q1".into(),
            scale_factor: 1,
            memory_mb: 1769,
            target_partitions: 1,
        },
        ctx: context,
        plan,
        snapshot: with_scope(|| json!({"plan":"execute-postplan-diagnostic"})),
        stages: with_scope(Default::default),
    };
    let executed = edinburgh_granular_v3::execute(prepared, None, &trace).await;
    assert_eq!(executed["query_success"], true);
    let executed_payload = executed["result_rows"][0]["payload"]
        .as_str()
        .unwrap()
        .as_ptr();
    assert!(!TEST_ALLOCATOR.owns_pointer(executed_payload));
    assert!(TEST_ALLOCATOR.owns_pointer(
        executed["feature_snapshots"]["postplan"]["plan"]
            .as_str()
            .unwrap()
            .as_ptr()
    ));

    let verification_root =
        std::env::temp_dir().join(format!("input-diagnostic-scope-{}", uuid::Uuid::new_v4()));
    std::fs::create_dir(&verification_root).unwrap();
    let missing_input = InputFile {
        table: "ownership_fixture".into(),
        size_bytes: 1,
        sha256: "00".repeat(32),
        rows: 1,
        columns: 1,
        key: "ownership_fixture.parquet".into(),
        version_id: None,
    };
    let verification_error = verify_declared_inputs(
        &verification_root,
        &[missing_input],
        &["ownership_fixture".into()],
    )
    .await
    .unwrap_err();
    let verification_records = &verification_error
        .downcast_ref::<edinburgh_granular_v3::InputVerificationError>()
        .unwrap()
        .records;
    let metadata_diagnostic = verification_records[0]["failure"]["message"]
        .as_str()
        .unwrap();
    assert!(!metadata_diagnostic.is_empty());
    assert!(TEST_ALLOCATOR.owns_pointer(metadata_diagnostic.as_ptr()));
    std::fs::remove_dir_all(verification_root).unwrap();

    drop(trace);
    recorder.finish().unwrap();
    std::fs::remove_dir_all(directory).unwrap();
}
