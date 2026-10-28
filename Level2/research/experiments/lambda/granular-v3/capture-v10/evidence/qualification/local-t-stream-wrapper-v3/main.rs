use anyhow::Result;
use edinburgh_granular_v3::{auxiliary::{frozen_cell, run}, sha256, verify_declared_inputs, InputFile};
use datafusion::arrow::{datatypes::DataType, record_batch::RecordBatch};
use parquet::arrow::ArrowWriter;
use serde_json::{json,Value};
use std::{path::PathBuf,fs::File,sync::Arc};
#[tokio::main(flavor = "multi_thread", worker_threads = 2)]
async fn main() -> Result<()> {
    use datafusion::arrow::{array::Int64Array, datatypes::{Field, Schema}};
    use granular_trace::{Recorder, TraceConfig};
    let witness_root = PathBuf::from(std::env::var("GRANULAR_LOCAL_T_WITNESS_ROOT")?);
    let reference_path = PathBuf::from(std::env::var("GRANULAR_LOCAL_T_WITNESS_REFERENCE")?);
    anyhow::ensure!(!witness_root.exists(), "create-only synthetic witness root");
    let reference: Value = serde_json::from_slice(&std::fs::read(&reference_path)?)?;
    anyhow::ensure!(reference["witness_identity"] == "SYNTHETIC_LOCAL_OPERATOR_CODEPATH_WITNESS"
        && reference["not_tpch_scale_factor"] == true && reference["not_campaign_cell"] == true,
        "synthetic identity required");
    std::fs::create_dir(&witness_root)?;
    let schema = Arc::new(Schema::new(vec![Field::new("l_orderkey", DataType::Int64, false)]));
    let batch = RecordBatch::try_new(schema.clone(), vec![Arc::new(Int64Array::from_iter_values(0..257))])?;
    let input_path = witness_root.join("lineitem.parquet");
    let mut writer = ArrowWriter::try_new(File::create(&input_path)?, schema, None)?;
    writer.write(&batch)?; writer.close()?;
    let bytes = std::fs::read(&input_path)?;
    let inputs = vec![InputFile {table:"lineitem".into(),size_bytes:bytes.len() as u64,sha256:sha256(&bytes),rows:257,columns:1,key:String::new(),version_id:None}];
    let recorder = Recorder::start(TraceConfig {enabled:true,invocation_id:"SYNTHETIC_LOCAL_OPERATOR_CODEPATH_WITNESS".into(),..Default::default()},witness_root.join("trace"))?;
    let context = recorder.context();
    datafusion::physical_plan::granular_instrumentation::install().map_err(anyhow::Error::msg)?;
    let verification = verify_declared_inputs(&witness_root, &inputs, &["lineitem".to_string()]).await?;
    // Frozen selector supplies only real production SQL/resource configuration.
    // Inputs/reference above are explicitly synthetic and never benchmark data.
    let cell = frozen_cell("T01-sf1-m1769-n1")?;
    anyhow::ensure!(cell["template"]["sql"] == "SELECT l_orderkey FROM lineitem", "frozen T01 SQL");
    let output = context.instrument("synthetic.local.t.witness", run("T01-sf1-m1769-n1", &witness_root, &witness_root.join("spill"), &witness_root.join("artifacts"), &inputs, &context, Some(&reference), None)).await?;
    anyhow::ensure!(output["query_success"] == true && output["correctness_success"] == true, "synthetic T streaming failed: {output}");
    let envelope = json!({"scope":"SYNTHETIC_LOCAL_OPERATOR_CODEPATH_WITNESS","benchmark_cell_executed":false,"tpch_scale_factor":null,"aws_invocations":0,"input_verification":verification,"result":output});
    std::fs::write(witness_root.join("synthetic-witness-result.json"),serde_json::to_vec_pretty(&envelope)?)?;
    let trace_summary = recorder.finish()?;
    std::fs::write(witness_root.join("synthetic-trace-summary.json"), serde_json::to_vec_pretty(&trace_summary)?)?;
    Ok(())
}
