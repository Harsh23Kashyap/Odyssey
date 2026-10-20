//! Local proof that the vendored Lambda runtime charges buffered response
//! serialization to the installed worker telemetry heap.

use edinburgh_granular_v3::telemetry_allocations::{
    ScopedGlobalAlloc, WORKER_TELEMETRY_HEAP_BYTES,
};
use lambda_runtime::{service_fn, Error, LambdaEvent};
use serde::{ser::SerializeStruct, Serialize, Serializer};
use serde_json::{json, Value};
use std::{
    net::{Ipv4Addr, SocketAddrV4},
    sync::atomic::{AtomicUsize, Ordering},
};
use telemetry_fixed_heap::HeapSnapshot;

const SUCCESS_PAYLOAD_BYTES: usize = 64 * 1024;
const ERROR_MESSAGE_BYTES: usize = 256 * 1024;

#[global_allocator]
static WORKER_ALLOCATOR: ScopedGlobalAlloc = ScopedGlobalAlloc::new();

static SUCCESS_HANDLER_LIVE: AtomicUsize = AtomicUsize::new(0);
static SUCCESS_SERIALIZE_ENTRY_LIVE: AtomicUsize = AtomicUsize::new(0);
static SUCCESS_SERIALIZE_END_LIVE: AtomicUsize = AtomicUsize::new(0);
static SUCCESS_SERIALIZE_END_PEAK: AtomicUsize = AtomicUsize::new(0);
static ERROR_HANDLER_PEAK: AtomicUsize = AtomicUsize::new(0);
static SUCCESS_CALLS: AtomicUsize = AtomicUsize::new(0);
static ERROR_CALLS: AtomicUsize = AtomicUsize::new(0);
static ERROR_FORMAT_CALLS: AtomicUsize = AtomicUsize::new(0);
static ERROR_FORMAT_ALLOCATOR_OWNS: AtomicUsize = AtomicUsize::new(0);

fn heap_snapshot() -> HeapSnapshot {
    WORKER_ALLOCATOR
        .heap()
        .expect("worker telemetry heap initialized")
        .snapshot()
}

struct ProbeSuccess {
    payload: String,
}

impl Serialize for ProbeSuccess {
    fn serialize<S>(&self, serializer: S) -> Result<S::Ok, S::Error>
    where
        S: Serializer,
    {
        // lambda_runtime::requests enters AllocationScope around the complete
        // serde_json::to_vec call, including its initial Vec allocation.
        let heap = WORKER_ALLOCATOR
            .heap()
            .expect("worker telemetry heap initialized");
        let entry = heap.snapshot();
        SUCCESS_SERIALIZE_ENTRY_LIVE.store(entry.requested_live_bytes, Ordering::SeqCst);

        let mut state = serializer.serialize_struct("ProbeSuccess", 2)?;
        state.serialize_field("kind", "success")?;
        state.serialize_field("payload", &self.payload)?;
        let result = state.end();

        let end = heap.snapshot();
        SUCCESS_SERIALIZE_END_LIVE.store(end.requested_live_bytes, Ordering::SeqCst);
        SUCCESS_SERIALIZE_END_PEAK.store(end.charged_peak_bytes, Ordering::SeqCst);
        result
    }
}

#[derive(Debug)]
struct ProbeError(String);

impl std::fmt::Display for ProbeError {
    fn fmt(&self, formatter: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        ERROR_FORMAT_CALLS.fetch_add(1, Ordering::SeqCst);
        let witness = vec![b'W'];
        if WORKER_ALLOCATOR.owns_pointer(witness.as_ptr()) {
            ERROR_FORMAT_ALLOCATOR_OWNS.store(1, Ordering::SeqCst);
        }
        formatter.write_str(&self.0)
    }
}

impl std::error::Error for ProbeError {}

async fn handler(event: LambdaEvent<Value>) -> Result<ProbeSuccess, Error> {
    match event.payload["mode"].as_str() {
        Some("success") => {
            // This result buffer belongs to handler/query output and is
            // deliberately built before runtime response serialization.
            let payload = "S".repeat(SUCCESS_PAYLOAD_BYTES);
            let before = heap_snapshot();
            SUCCESS_HANDLER_LIVE.store(before.requested_live_bytes, Ordering::SeqCst);
            SUCCESS_CALLS.fetch_add(1, Ordering::SeqCst);
            Ok(ProbeSuccess { payload })
        }
        Some("error") => {
            // The diagnostic string is also constructed before the runtime's
            // guarded error-response serialization.
            let message = "E".repeat(ERROR_MESSAGE_BYTES);
            let before = heap_snapshot();
            ERROR_HANDLER_PEAK.store(before.charged_peak_bytes, Ordering::SeqCst);
            ERROR_CALLS.fetch_add(1, Ordering::SeqCst);
            Err(Box::new(ProbeError(message)))
        }
        other => Err(Box::new(ProbeError(format!(
            "unexpected fixture mode: {other:?}"
        )))),
    }
}

fn set_fixture_environment(endpoint: SocketAddrV4) {
    std::env::set_var("AWS_LAMBDA_RUNTIME_API", format!("http://{endpoint}"));
    std::env::set_var("AWS_LAMBDA_FUNCTION_NAME", "runtime-response-scope-probe");
    std::env::set_var("AWS_LAMBDA_FUNCTION_MEMORY_SIZE", "128");
    std::env::set_var("AWS_LAMBDA_FUNCTION_VERSION", "$LATEST");
    std::env::set_var("AWS_LAMBDA_LOG_GROUP_NAME", "/local/runtime-response-probe");
    std::env::set_var("AWS_LAMBDA_LOG_STREAM_NAME", "loopback-fixture");
}

fn parse_endpoint() -> anyhow::Result<SocketAddrV4> {
    let mut args = std::env::args().skip(1);
    let endpoint = args
        .next()
        .ok_or_else(|| anyhow::anyhow!("expected literal 127.0.0.1:PORT endpoint"))?;
    anyhow::ensure!(args.next().is_none(), "unexpected arguments");
    let endpoint: SocketAddrV4 = endpoint.parse()?;
    anyhow::ensure!(
        *endpoint.ip() == Ipv4Addr::LOCALHOST && endpoint.port() != 0,
        "runtime endpoint must be literal 127.0.0.1 with a nonzero port"
    );
    Ok(endpoint)
}

fn report(runtime_error: &str) -> Value {
    let heap = heap_snapshot();
    json!({
        "schema_version": 1,
        "status": "RUNTIME_STOPPED_AFTER_TWO_RESPONSES",
        "runtime_stop_error": runtime_error,
        "success_calls": SUCCESS_CALLS.load(Ordering::SeqCst),
        "error_calls": ERROR_CALLS.load(Ordering::SeqCst),
        "error_format_calls": ERROR_FORMAT_CALLS.load(Ordering::SeqCst),
        "error_format_allocator_owns_witness": ERROR_FORMAT_ALLOCATOR_OWNS.load(Ordering::SeqCst) == 1,
        "success_payload_bytes": SUCCESS_PAYLOAD_BYTES,
        "error_message_bytes": ERROR_MESSAGE_BYTES,
        "success_handler_requested_live_bytes": SUCCESS_HANDLER_LIVE.load(Ordering::SeqCst),
        "success_serialize_entry_requested_live_bytes": SUCCESS_SERIALIZE_ENTRY_LIVE.load(Ordering::SeqCst),
        "success_serialize_end_requested_live_bytes": SUCCESS_SERIALIZE_END_LIVE.load(Ordering::SeqCst),
        "success_serialize_end_charged_peak_bytes": SUCCESS_SERIALIZE_END_PEAK.load(Ordering::SeqCst),
        "error_handler_charged_peak_bytes": ERROR_HANDLER_PEAK.load(Ordering::SeqCst),
        "heap": {
            "capacity_bytes": heap.capacity_bytes,
            "requested_live_bytes": heap.requested_live_bytes,
            "requested_peak_bytes": heap.requested_peak_bytes,
            "charged_live_bytes": heap.charged_live_bytes,
            "charged_peak_bytes": heap.charged_peak_bytes,
            "denied_allocations": heap.denied_allocations,
        },
        "scope": "Local Lambda runtime response serialization probe only; no AWS provider, service, or non-loopback endpoint.",
    })
}

fn main() -> anyhow::Result<()> {
    let endpoint = parse_endpoint()?;
    WORKER_ALLOCATOR.initialize(WORKER_TELEMETRY_HEAP_BYTES)?;
    set_fixture_environment(endpoint);

    let runtime = tokio::runtime::Builder::new_multi_thread()
        .worker_threads(2)
        .enable_all()
        .build()?;
    let runtime_result = runtime.block_on(lambda_runtime::run(service_fn(handler)));
    anyhow::ensure!(
        runtime_result.is_err()
            && SUCCESS_CALLS.load(Ordering::SeqCst) == 1
            && ERROR_CALLS.load(Ordering::SeqCst) == 1,
        "loopback stop sentinel did not end runtime after both invocations"
    );
    let runtime_error = runtime_result.unwrap_err().to_string();
    println!("RUNTIME_RESPONSE_PROBE {}", report(&runtime_error));
    Ok(())
}
