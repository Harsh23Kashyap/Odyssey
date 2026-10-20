//! Campaign-local instrumentation. No optimizer nodes are inserted.
use std::{any::Any, pin::Pin, sync::{Arc, OnceLock}, task::{Context, Poll}};
use arrow::{datatypes::SchemaRef, record_batch::RecordBatch};
use datafusion_common::Result;
use datafusion_common_runtime::JoinSetTracer;
use datafusion_execution::{TaskContext, RecordBatchStream, SendableRecordBatchStream};
use futures::{future::BoxFuture, Stream};
use granular_trace::{Ids, Outcome, TraceContext};
use crate::ExecutionPlan;

struct ContextTracer;
static TRACER:ContextTracer=ContextTracer;
static INSTALLED:OnceLock<std::result::Result<(),String>>=OnceLock::new();

/// Install a stateless dispatcher once. Each spawned task captures its own context.
pub fn install()->std::result::Result<(),String>{INSTALLED.get_or_init(||datafusion_common_runtime::set_join_set_tracer(&TRACER).map_err(|e|e.to_string())).clone()}
impl JoinSetTracer for ContextTracer {
    fn trace_future(&self,future:BoxFuture<'static,Box<dyn Any+Send>>)->BoxFuture<'static,Box<dyn Any+Send>> {
        match granular_trace::current(){Some(context)=>granular_trace::telemetry_allocations(||Box::pin(context.child_task().instrument("datafusion.spawned_task",future))),None=>future}
    }
    fn trace_block(&self,block:Box<dyn FnOnce()->Box<dyn Any+Send>+Send>)->Box<dyn FnOnce()->Box<dyn Any+Send>+Send>{
        match granular_trace::current(){Some(context)=>{let context=context.child_task();granular_trace::telemetry_allocations(||Box::new(move||{let _entered=context.enter();let _scope=context.span("datafusion.blocking_task");block()}))},None=>block}
    }
}

/// Registers static IDs before execution, preserving shared nodes as a DAG.
pub fn register_plan(context:&TraceContext,plan:&dyn ExecutionPlan){
    fn visit(context:&TraceContext,plan:&dyn ExecutionPlan,seen:&mut std::collections::BTreeMap<usize,u64>,parent:Option<u64>,edge:usize){
        let address=plan as *const dyn ExecutionPlan as *const () as usize;
        if let Some(id)=seen.get(&address){context.metadata(format!("plan/edge/{parent:?}/{edge}"),serde_json::json!({"parent":parent,"child":id,"input_index":edge}));return;}
        let id=seen.len() as u64;seen.insert(address,id);context.register_node(address,id);
        context.metadata(format!("plan/node/{id}"),serde_json::json!({"node_id":id,"name":plan.name(),"parent":parent,"input_index":edge,"output_partitions":plan.properties().output_partitioning().partition_count()}));
        for (edge,child) in plan.children().into_iter().enumerate(){visit(context,child.as_ref(),seen,Some(id),edge);}
    }
    granular_trace::telemetry_allocations(|| visit(context,plan,&mut std::collections::BTreeMap::new(),None,0));
}

#[derive(serde::Serialize)]
struct ExecutionNodeMetadata<'a> {
    operator: &'a str,
    node_id: u64,
    partition: usize,
}

pub(crate) fn execute<P:ExecutionPlan+?Sized>(plan:&P,partition:usize,task_context:Arc<TaskContext>)->Result<SendableRecordBatchStream>{
    let Some(context)=granular_trace::current() else{return plan.execute(partition,task_context);};
    let address=plan as *const P as *const () as usize;
    let node=context.node_for(address);
    let context=context.with_ids(Ids{node:Some(node),partition:Some(partition as u64),..Ids::default()});
    context.metadata_ref(
        format_args!("execution/node/{node}/partition/{partition}"),
        &ExecutionNodeMetadata {
            operator: plan.name(),
            node_id: node,
            partition,
        },
    );
    let stream_id=context.allocate_identity();
    let mut span=context.span("operator.execute");
    granular_trace::counter("operator.stream_identity",stream_id,context.ids().task.unwrap_or(u64::MAX));
    let result=plan.execute(partition,task_context);
    if result.is_err(){span.error();}drop(span);
    result.map(|inner|granular_trace::telemetry_allocations(||Box::pin(TracedStream{schema:inner.schema(),inner,context,ended:false,batch:0,stream_id}) as SendableRecordBatchStream))
}

struct TracedStream{schema:SchemaRef,inner:SendableRecordBatchStream,context:TraceContext,ended:bool,batch:u64,stream_id:u64}
impl RecordBatchStream for TracedStream{fn schema(&self)->SchemaRef{self.schema.clone()}}
impl Stream for TracedStream{
    type Item=Result<RecordBatch>;
    fn poll_next(self:Pin<&mut Self>,cx:&mut Context<'_>)->Poll<Option<Self::Item>>{
        let this=self.get_mut();
        let base=granular_trace::current().filter(|c|c.invocation_id()==this.context.invocation_id()).unwrap_or_else(||this.context.clone());
        let context=base.with_ids(this.context.ids()).with_ids(Ids{batch:Some(this.batch),..Ids::default()});
        let mut span=context.span("operator.poll");
        granular_trace::counter("operator.stream_poll_identity",this.stream_id,this.batch);
        // Exactly one forwarding poll. Preserve the caller's waker and all results.
        let result=this.inner.as_mut().poll_next(cx);
        match &result{
            Poll::Pending=>span.outcome(Outcome::Pending),
            Poll::Ready(Some(Ok(batch)))=>{span.outcome(Outcome::Batch);span.values(batch.num_rows() as u64,batch.get_array_memory_size() as u64);this.batch+=1;},
            Poll::Ready(Some(Err(_)))=>{span.error();this.ended=true;},
            Poll::Ready(None)=>{span.outcome(Outcome::Eof);this.ended=true;},
        }
        result
    }
}
impl Drop for TracedStream{fn drop(&mut self){self.context.event("operator.stream_drop",if self.ended{Outcome::Returned}else{Outcome::Cancelled},self.batch,self.stream_id);}}
