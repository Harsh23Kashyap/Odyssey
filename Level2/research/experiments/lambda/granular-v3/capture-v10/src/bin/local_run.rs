use anyhow::{Context, Result};
use clap::Parser;
use edinburgh_granular_v3::{
    elapsed, execute, prepare, resources, verify_inputs, InputFile, QuerySpec,
};
use granular_trace::{Recorder, TraceConfig};
use serde_json::{json, Value};
use std::{path::PathBuf, time::Instant};
#[derive(Parser)]
struct Args {
    #[arg(long)]
    root: PathBuf,
    #[arg(long)]
    manifest: PathBuf,
    #[arg(long)]
    reference: Option<PathBuf>,
    #[arg(long)]
    output: PathBuf,
    #[arg(long, default_value = "Q6")]
    query: String,
    #[arg(long, default_value_t = 1)]
    scale: u32,
    #[arg(long, default_value_t = 10240)]
    memory: u32,
    #[arg(long, default_value_t = 1)]
    partitions: usize,
    #[arg(long)]
    trace_off: bool,
    #[arg(long)]
    plan_only: bool,
    #[arg(long)]
    auxiliary_cell_id: Option<String>,
}
fn main() -> Result<()> {
    let args = Args::parse();
    std::fs::create_dir_all(&args.output)?;
    let requestid = uuid::Uuid::new_v4().to_string();
    let trace = Recorder::start(
        TraceConfig {
            enabled: !args.trace_off,
            invocation_id: requestid.clone(),
            ..Default::default()
        },
        args.output.join("trace"),
    )?;
    let ctx = trace.context();
    datafusion::physical_plan::granular_instrumentation::install().map_err(anyhow::Error::msg)?;
    let sampler = resources::Sampler::start(args.output.join("resources.jsonl"))?;
    let timer = Instant::now();
    let reference: Option<Value> = args
        .reference
        .as_ref()
        .map(|p| std::fs::read(p).and_then(|b| serde_json::from_slice(&b).map_err(Into::into)))
        .transpose()?;
    let runtime = tokio::runtime::Builder::new_multi_thread()
        .worker_threads(2)
        .enable_all()
        .build()?;
    let result:Result<Value>=runtime.block_on(ctx.instrument("application.local",async{
  let manifest:Value=serde_json::from_slice(&tokio::fs::read(&args.manifest).await?)?;
  let needed:Vec<String>=if let Some(cell_id)=&args.auxiliary_cell_id {
    let cell=edinburgh_granular_v3::auxiliary::frozen_cell(cell_id)?;
    anyhow::ensure!(cell["scale_factor"].as_u64()==Some(args.scale as u64)&&cell["memory_mb"].as_u64()==Some(args.memory as u64)&&cell["target_partitions"].as_u64()==Some(args.partitions as u64),"auxiliary arguments differ from frozen cell");
    edinburgh_granular_v3::auxiliary::required_tables(cell_id)?
  }else{edinburgh_granular_v3::required_tables(&args.query)?.iter().map(|name|name.to_string()).collect()};
  let inputs:Vec<InputFile>=manifest["files"].as_array().context("manifest files")?.iter().filter(|f|f["scale_factor"].as_u64()==Some(args.scale as u64)&&needed.iter().any(|table|Some(table.as_str())==f["table"].as_str())).map(|f|serde_json::from_value(f.clone())).collect::<Result<_,_>>()?;
  if let Some(cell_id)=&args.auxiliary_cell_id {
    if !args.plan_only {
      anyhow::ensure!(reference.is_some(), "local auxiliary execution requires independent reference");
      let verify=Instant::now();
      let verification=edinburgh_granular_v3::verify_declared_inputs(&args.root,&inputs,&needed).await?;
      let verify_ns=elapsed(verify);
      let mut result=edinburgh_granular_v3::auxiliary::run(cell_id,&args.root,&args.output.join("spill"),&args.output.join("auxiliary"),&inputs,&ctx,reference.as_ref(),None).await?;
      result["input_verification"]=verification;result["stages_ns"]["input_verify_ns"]=json!(verify_ns);
      result["execution_requested"]=json!(true);result["validation_scope"]=json!("LOCAL_DEBUG_CORRECTNESS_ONLY");
      result["output_publication"]=json!({"status":"NOT_APPLICABLE_LOCAL_ONLY","aws_calls":false});
      return Ok(result);
    }
    let mut result=edinburgh_granular_v3::auxiliary::plan_only(cell_id,&args.root,&args.output.join("spill"),&args.output.join("auxiliary"),&inputs,&ctx).await?;
    anyhow::ensure!(result["query_executed"]==false&&result["execution_status"]=="NOT_STARTED","auxiliary plan-only did not stop before execution");
    result["feature_snapshots"]["postplan"]["availability"]=json!("PREINVOKE");
    result["feature_snapshots"]["postplan"]["available_at"]=json!("PREINVOKE");
    result["planning_success"]=json!(true);result["plan_only"]=json!(true);result["planning_only"]=json!(true);
    return Ok(result);
  }
  let verify=Instant::now();let verification=if args.plan_only{json!({"status":"METADATA_ONLY_PLAN_BUILD","query_executed":false,"full_checksum_verification":"REFERENCE_PREPARATION_AND_WORKER"})}else{verify_inputs(&args.root,&inputs,&args.query).await?};let verify_ns=elapsed(verify);
  let spec=QuerySpec{query:args.query.clone(),scale_factor:args.scale,memory_mb:args.memory,target_partitions:args.partitions};let prepared=prepare(spec,&args.root,&args.output.join("spill"),&inputs).await?;
  std::fs::write(args.output.join("pre-collection.json"),serde_json::to_vec_pretty(&prepared.snapshot)?)?;
  if args.plan_only{let mut snapshot=prepared.snapshot;snapshot["availability"]=json!("PREINVOKE");snapshot["available_at"]=json!("PREINVOKE");return Ok(json!({"query_success":true,"correctness_success":false,"planning_only":true,"plan_only":true,"query_executed":false,"feature_snapshot":snapshot}))}
  let mut result=execute(prepared,reference.as_ref(),&ctx).await;result["input_verification"]=verification;result["stages_ns"]["input_verify_ns"]=json!(verify_ns);Ok(result)
 }));
    let mut response = match result {
        Ok(v) => v,
        Err(e) => {
            json!({"query_success":false,"correctness_success":false,"failure":{"category":"LOCAL_SETUP_OR_EXECUTION","message":format!("{e:#}")}})
        }
    };
    response["application_handler_wall_ns"] = json!(elapsed(timer));
    response["request_id"] = json!(requestid);
    response["environment"] = json!("LOCAL_NOT_LAMBDA");
    response["trace_recording_enabled"] = json!(!args.trace_off);
    response["build_profile"] = json!(if cfg!(debug_assertions) {
        "DEBUG"
    } else {
        "RELEASE"
    });
    response["performance_claim"] = json!(false);
    response["sampler"] = sampler.finish()?;
    let finish = Instant::now();
    let summary = trace.finish()?;
    response["trace_complete"] = json!(summary.complete);
    response["trace_seal_ns"] = json!(elapsed(finish));
    response["trace_index"] = serde_json::to_value(summary)?;
    std::fs::write(
        args.output.join("observation.json"),
        serde_json::to_vec_pretty(&response)?,
    )?;
    println!(
        "{}",
        json!({"query_success":response["query_success"],"correctness_success":response["correctness_success"],"trace_complete":response["trace_complete"],"output":args.output,"environment":"LOCAL_NOT_LAMBDA","failure":response["failure"]})
    );
    if (response["query_success"] != true && response["planning_success"] != true)
        || response["trace_complete"] != true
        || reference.is_some() && !args.plan_only && response["correctness_success"] != true
    {
        anyhow::bail!("local validation did not pass")
    };
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn auxiliary_local_execution_no_longer_requires_plan_only() {
        let args = Args::try_parse_from([
            "local-run",
            "--root",
            "/input",
            "--manifest",
            "/manifest",
            "--output",
            "/out",
            "--auxiliary-cell-id",
            "T07-sf1-m10240-n2",
            "--reference",
            "/reference",
            "--trace-off",
        ])
        .unwrap();
        assert!(!args.plan_only);
        assert!(args.reference.is_some());
        assert!(args.trace_off);
    }
    #[test]
    fn auxiliary_metadata_only_remains_explicit_and_reference_free() {
        let args = Args::try_parse_from([
            "local-run",
            "--root",
            "/input",
            "--manifest",
            "/manifest",
            "--output",
            "/out",
            "--auxiliary-cell-id",
            "T07-sf1-m10240-n2",
            "--plan-only",
            "--trace-off",
        ])
        .unwrap();
        assert!(args.plan_only);
        assert!(args.reference.is_none());
    }
}
