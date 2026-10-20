use edinburgh_granular_v3::{
    assemble_execute_observation, telemetry_allocations::with_scope, verify_declared_inputs,
    InputFile, QuerySpec,
};
use serde_json::{json, Value};
use telemetry_fixed_heap::ScopedGlobalAlloc;

#[global_allocator]
static TEST_ALLOCATOR: ScopedGlobalAlloc = ScopedGlobalAlloc::new();

#[tokio::test(flavor = "current_thread")]
async fn result_rows_keep_workload_allocator_ownership_through_execution_and_assembly() {
    TEST_ALLOCATOR.initialize(1024 * 1024).unwrap();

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

    let verification_root = std::env::temp_dir().join(format!(
        "input-diagnostic-scope-{}",
        uuid::Uuid::new_v4()
    ));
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
