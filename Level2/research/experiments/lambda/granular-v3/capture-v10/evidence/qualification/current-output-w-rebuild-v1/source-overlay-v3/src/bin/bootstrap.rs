#[path = "../application_timing.rs"]
mod application_timing;
#[path = "../worker_chunk_ipc.rs"]
mod worker_chunk_ipc;
#[path = "worker_remote_trace.rs"]
mod worker_remote_trace;
use anyhow::{bail, Context, Result};
use edinburgh_granular_v3::telemetry_allocations::{
    AllocationScope, ScopedGlobalAlloc, WORKER_TELEMETRY_HEAP_BYTES,
};
use edinburgh_granular_v3::{
    elapsed, execute, prepare, resources, s3, sha256, verify_inputs, InputFile, QuerySpec,
};
use granular_trace::{PoolClass, PoolLease, TelemetryMemoryPool};
use lambda_runtime::{service_fn, LambdaEvent};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::{
    fs::File,
    io::{self, Read, Write},
    os::unix::fs::{MetadataExt, OpenOptionsExt},
    path::{Path, PathBuf},
    sync::{
        atomic::{AtomicBool, Ordering},
        Arc,
    },
    time::Instant,
};
const MAX_OBSERVATION_JSON_BYTES: u64 = 16 * 1024 * 1024;
const MAX_COMPLETION_JSON_BYTES: usize = 256 * 1024;
const MAX_COMPLETION_MARKER_BYTES: u64 = 1024 * 1024;
const MAX_REFERENCE_JSON_BYTES: usize = 128 * 1024;
const MAX_TELEMETRY_STATUS_JSON_BYTES: u64 = 256 * 1024;
const TRACE_CAP_FAULT_EVENT_COUNT: u64 = 50_000;

// Unit-test binaries use System unless a focused allocator test explicitly
// initializes a scoped allocator; Lambda production installs the fixed heap.
#[cfg_attr(not(test), global_allocator)]
static WORKER_ALLOCATOR: ScopedGlobalAlloc = ScopedGlobalAlloc::new();

struct CappedSha256Writer {
    hasher: Sha256,
    bytes: usize,
    cap: usize,
}

impl CappedSha256Writer {
    fn new(cap: usize) -> Self {
        Self {
            hasher: Sha256::new(),
            bytes: 0,
            cap,
        }
    }

    fn finish(self) -> String {
        format!("{:x}", self.hasher.finalize())
    }
}

impl Write for CappedSha256Writer {
    fn write(&mut self, bytes: &[u8]) -> io::Result<usize> {
        if self.bytes.saturating_add(bytes.len()) > self.cap {
            return Err(io::Error::other(
                "REFERENCE_TOO_LARGE: serialized reference exceeds frozen byte cap",
            ));
        }
        self.hasher.update(bytes);
        self.bytes += bytes.len();
        Ok(bytes.len())
    }

    fn flush(&mut self) -> io::Result<()> {
        Ok(())
    }
}

#[derive(Serialize)]
struct CompletionMarker<'a> {
    request_id: &'a str,
    application_future_returned: bool,
    application_result_ok: bool,
    application_completion: &'a Value,
    application_completion_json: &'a Option<String>,
    application_completion_identity: &'a Value,
    application_completion_artifact: &'a Value,
    application_completion_publication: &'a Value,
    application_completion_observer: &'a Value,
    utc_ms: String,
}

#[derive(Serialize)]
struct WorkerSetupSubsteps<'a> {
    clock_domain: WorkerClockDomain<'a>,
    semantics: &'static str,
    typed_request_deserialize_ns: u64,
    request_validation_ns: u64,
    correlation_encode_write_ns: u64,
    workspace_setup_ns: u64,
    remote_trace_begin_ns: u64,
    helper_sampler_start: &'static str,
    runtime_transport_json_parse: &'static str,
    typed_parse_boundary: &'static str,
}

struct WorkerClockDomain<'a>(&'a str);
impl Serialize for WorkerClockDomain<'_> {
    fn serialize<S: serde::Serializer>(
        &self,
        serializer: S,
    ) -> std::result::Result<S::Ok, S::Error> {
        const CAP: usize = 160;
        struct Buffer {
            bytes: [u8; CAP],
            len: usize,
        }
        impl std::fmt::Write for Buffer {
            fn write_str(&mut self, value: &str) -> std::fmt::Result {
                let end = self.len.checked_add(value.len()).ok_or(std::fmt::Error)?;
                if end > self.bytes.len() {
                    return Err(std::fmt::Error);
                }
                self.bytes[self.len..end].copy_from_slice(value.as_bytes());
                self.len = end;
                Ok(())
            }
        }
        let mut buffer = Buffer {
            bytes: [0; CAP],
            len: 0,
        };
        std::fmt::write(&mut buffer, format_args!("worker:{}", self.0))
            .map_err(serde::ser::Error::custom)?;
        let text =
            std::str::from_utf8(&buffer.bytes[..buffer.len]).map_err(serde::ser::Error::custom)?;
        serializer.serialize_str(text)
    }
}

#[derive(Serialize)]
struct StorageHeadroomMetadata {
    input_bytes: u64,
    output_fixture_bytes: u64,
    spill_allowance_bytes: u64,
    trace_allowance_bytes: u64,
    artifact_allowance_bytes: u64,
    safety_margin_bytes: u64,
    auxiliary_sort_allowance_bytes: u64,
    required_bytes: u64,
    scope: &'static str,
}

struct BoundedHashFileWriter {
    file: File,
    hasher: Sha256,
    bytes: u64,
    cap: u64,
}
impl BoundedHashFileWriter {
    fn new(file: File, cap: u64) -> Self {
        Self {
            file,
            hasher: Sha256::new(),
            bytes: 0,
            cap,
        }
    }
    fn finish(mut self) -> io::Result<(String, u64)> {
        self.file.flush()?;
        self.file.sync_all()?;
        Ok((format!("{:x}", self.hasher.finalize()), self.bytes))
    }
}
impl Write for BoundedHashFileWriter {
    fn write(&mut self, buffer: &[u8]) -> io::Result<usize> {
        if self.bytes.saturating_add(buffer.len() as u64) > self.cap {
            return Err(io::Error::other(
                "bounded telemetry artifact serialization cap exceeded",
            ));
        }
        let written = self.file.write(buffer)?;
        self.hasher.update(&buffer[..written]);
        self.bytes += written as u64;
        Ok(written)
    }
    fn flush(&mut self) -> io::Result<()> {
        self.file.flush()
    }
}

struct BoundedVecWriter {
    bytes: Vec<u8>,
    cap: usize,
}
impl BoundedVecWriter {
    fn new(cap: usize) -> Self {
        Self {
            bytes: Vec::new(),
            cap,
        }
    }
}
impl Write for BoundedVecWriter {
    fn write(&mut self, buffer: &[u8]) -> io::Result<usize> {
        if self.bytes.len().saturating_add(buffer.len()) > self.cap {
            return Err(io::Error::other(
                "bounded completion serialization cap exceeded",
            ));
        }
        self.bytes
            .try_reserve_exact(buffer.len())
            .map_err(io::Error::other)?;
        self.bytes.extend_from_slice(buffer);
        Ok(buffer.len())
    }
    fn flush(&mut self) -> io::Result<()> {
        Ok(())
    }
}
#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct OutputFixtureDescriptor {
    schema_version: u32,
    fixture_id: String,
    manifest_sha256: String,
    catalog_sha256: String,
    bucket: String,
    key: String,
    version_id: Option<String>,
    storage_identity_mode: String,
    version_state: String,
    etag: String,
    bytes: u64,
    sha256: String,
    row_count: u64,
    schema: Value,
    logical_digest: Value,
    logical_digest_sha256: String,
    dataset_manifest_sha256: String,
    workload_catalog_sha256: String,
    reference_sha256: String,
    sql_sha256: String,
    archive_receipt_sha256: String,
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Request {
    schema_version: u32,
    application_timing_contract: String,
    campaign_id: String,
    block: String,
    cell_id: String,
    attempt_id: String,
    mode: String,
    trace_enabled: bool,
    spec: QuerySpec,
    input_bucket: String,
    inputs: Vec<InputFile>,
    artifact_bucket: String,
    artifact_prefix: String,
    #[serde(default)]
    reference: Option<Value>,
    #[serde(default)]
    reference_json: Option<String>,
    #[serde(default)]
    fault_case: Option<String>,
    #[serde(default)]
    auxiliary_cell_id: Option<String>,
    #[serde(default)]
    output_capture_contract: Option<String>,
    #[serde(default)]
    output_fixture: Option<OutputFixtureDescriptor>,
    #[serde(default)]
    reference_key: Option<String>,
    #[serde(default = "minimum_spill_allowance")]
    spill_allowance_bytes: u64,
    expected_identities: Value,
    #[serde(default)]
    preinvoke_snapshot: Value,
}
fn validate_archived_output_descriptor(r: &Request, is_output: bool) -> Result<()> {
    if is_output {
        let fixture = r.output_fixture.as_ref().context("OUTPUT_FIXTURE_DESCRIPTOR_REQUIRED")?;
        let fixture_value = serde_json::to_value(fixture)?;
        edinburgh_granular_v3::auxiliary::validate_output_fixture_request(
            r.auxiliary_cell_id.as_deref().context("output auxiliary cell missing")?,
            &r.input_bucket,
            &fixture_value,
            &r.expected_identities,
        )?;
        if r.expected_identities["output_fixture_archive_receipt"].as_str()
            != Some(fixture.archive_receipt_sha256.as_str())
        {
            bail!("OUTPUT_FIXTURE_ARCHIVE_RECEIPT_IDENTITY_MISMATCH")
        }
    } else if r.output_fixture.is_some() {
        bail!("OUTPUT_FIXTURE_FOR_NON_OUTPUT_REQUEST")
    }
    Ok(())
}

fn minimum_spill_allowance() -> u64 {
    64 * 1024 * 1024
}
fn upload_journal_status(archived: bool, observed_upload_records: Option<usize>) -> &'static str {
    if archived {
        "ARCHIVED"
    } else if observed_upload_records.is_none() {
        "UPLOAD_RECORD_INDEX_UNAVAILABLE"
    } else if observed_upload_records != Some(0) {
        "MISSING_AFTER_UPLOAD_ATTEMPT"
    } else {
        "NOT_CREATED_BY_RECORDER"
    }
}

#[cfg(test)]
fn trace_index_value(
    summary: granular_trace::TraceSummary,
    context: granular_trace::TraceContext,
) -> serde_json::Result<(Value, bool)> {
    let complete = summary.complete;
    let value = serde_json::to_value(summary)?;
    drop(context);
    Ok((value, complete))
}

/// Consume the reference payload carried in the invocation request. The
/// controller currently supplies `reference_json`; parsing it necessarily
/// overlaps its source string with the constructed JSON tree briefly, but the
/// source string is dropped before query planning/execution. If an inline
/// Value is supplied, serialize it directly into the hasher and move it rather
/// than cloning the complete reference tree.
fn take_request_reference(
    reference_json: &mut Option<String>,
    reference: &mut Option<Value>,
    expected_sha256: Option<&str>,
) -> Result<Option<Value>> {
    if let Some(raw) = reference_json.take() {
        // If both encodings were accidentally supplied, discard the unused
        // Value before parsing to avoid holding two reference trees at once.
        reference.take();
        if raw.len() > MAX_REFERENCE_JSON_BYTES {
            bail!("REFERENCE_TOO_LARGE: raw reference exceeds frozen byte cap")
        }
        let actual = edinburgh_granular_v3::telemetry_allocations::with_scope(|| {
            sha256(raw.as_bytes())
        });
        if expected_sha256 != Some(actual.as_str()) {
            bail!("reference hash mismatch")
        }
        let parsed = edinburgh_granular_v3::telemetry_allocations::with_scope(|| {
            serde_json::from_str(&raw)
        })?;
        drop(raw);
        return Ok(Some(parsed));
    }
    let Some(value) = reference.take() else {
        return Ok(None);
    };
    let actual = edinburgh_granular_v3::telemetry_allocations::with_scope(|| -> Result<String> {
        let mut hasher = CappedSha256Writer::new(MAX_REFERENCE_JSON_BYTES);
        serde_json::to_writer(&mut hasher, &value)?;
        Ok(hasher.finish())
    })?;
    if expected_sha256 != Some(actual.as_str()) {
        bail!("inline compact reference hash mismatch")
    }
    Ok(Some(value))
}

fn auxiliary_snapshot_sink(
    attempt: String,
    key: String,
    path: PathBuf,
) -> edinburgh_granular_v3::auxiliary::SnapshotSink {
    edinburgh_granular_v3::telemetry_allocations::with_scope(
        || -> edinburgh_granular_v3::auxiliary::SnapshotSink {
            Box::new(move |snapshot| {
                edinburgh_granular_v3::telemetry_allocations::with_scope(
                    || -> futures::future::BoxFuture<'static, Result<Value>> {
                        let attempt = attempt.clone();
                        let key = key.clone();
                        let path = path.clone();
                        Box::pin(async move {
                            write_telemetry_json(&path, &snapshot)?;
                            upload_telemetry_artifact(&path, key, &attempt)
                        })
                    },
                )
            })
        },
    )
}

fn upload_telemetry_artifact(path: &Path, key: String, attempt_id: &str) -> Result<Value> {
    let _telemetry_scope = AllocationScope::enter();
    use std::os::unix::fs::OpenOptionsExt;
    let before = std::fs::symlink_metadata(path)?;
    if !before.file_type().is_file() || before.len() == 0 {
        bail!(
            "telemetry artifact is not a non-empty regular file: {}",
            path.display()
        );
    }
    if before.len() > worker_chunk_ipc::ARTIFACT_CAP {
        bail!("telemetry artifact exceeds IPC cap: {}", path.display());
    }
    let mut file = std::fs::OpenOptions::new()
        .read(true)
        .custom_flags(libc::O_NOFOLLOW | libc::O_CLOEXEC)
        .open(path)?;
    let mut hasher = CappedSha256Writer::new(worker_chunk_ipc::ARTIFACT_CAP as usize);
    let bytes = std::io::copy(&mut file, &mut hasher)?;
    let digest = hasher.finish();
    if bytes != before.len() {
        bail!(
            "telemetry artifact changed while hashing: {}",
            path.display()
        );
    }
    let request = worker_chunk_ipc::WorkerArtifactUpload {
        attempt_id: attempt_id.to_owned(),
        path: path.to_path_buf(),
        key,
        bytes,
        sha256: digest,
    };
    let encoded = worker_chunk_ipc::upload_artifact(&request)?;
    Ok(serde_json::from_str(&encoded).context("extension returned invalid artifact reference")?)
}

fn write_telemetry_json(path: &Path, value: &Value) -> Result<(u64, u64)> {
    let _telemetry_scope = AllocationScope::enter();
    let started = Instant::now();
    if let Some(parent) = path.parent() {
        std::fs::create_dir_all(parent)?;
    }
    let file = File::create(path)?;
    let mut writer = BoundedHashFileWriter::new(file, MAX_OBSERVATION_JSON_BYTES);
    serde_json::to_writer(&mut writer, value)?;
    let (_digest, bytes) = writer.finish()?;
    Ok((bytes, elapsed(started)))
}

fn read_json_nofollow_capped(path: &Path, cap: u64) -> Result<Value> {
    let before = std::fs::symlink_metadata(path)?;
    if !before.file_type().is_file() || before.len() == 0 || before.len() > cap {
        bail!("TELEMETRY_STATUS_FILE_INVALID")
    }
    let mut file = std::fs::OpenOptions::new()
        .read(true)
        .custom_flags(libc::O_NOFOLLOW | libc::O_CLOEXEC)
        .open(path)?;
    let opened = file.metadata()?;
    if !opened.file_type().is_file()
        || opened.dev() != before.dev()
        || opened.ino() != before.ino()
        || opened.len() != before.len()
    {
        bail!("TELEMETRY_STATUS_FILE_CHANGED_DURING_OPEN")
    }
    let mut bytes = Vec::with_capacity(before.len() as usize);
    file.take(cap + 1).read_to_end(&mut bytes)?;
    if bytes.len() as u64 != before.len() || bytes.len() as u64 > cap {
        bail!("TELEMETRY_STATUS_FILE_OVERSIZED_OR_CHANGED")
    }
    Ok(serde_json::from_slice(&bytes)?)
}

struct Worker {
    client: aws_sdk_s3::Client,
    process: String,
    first: AtomicBool,
    campaign: String,
    telemetry_heap: &'static telemetry_fixed_heap::FixedHeap,
    telemetry_pool: Arc<TelemetryMemoryPool>,
    _result_index_reservation: PoolLease,
}

fn worker_heap_observation(snapshot: telemetry_fixed_heap::HeapSnapshot) -> Value {
    json!({
        "capacity_bytes": snapshot.capacity_bytes,
        "fixed_metadata_bytes": snapshot.fixed_metadata_bytes,
        "allocatable_bytes": snapshot.allocatable_bytes,
        "requested_live_bytes": snapshot.requested_live_bytes,
        "requested_peak_bytes": snapshot.requested_peak_bytes,
        "charged_live_bytes": snapshot.charged_live_bytes,
        "charged_peak_bytes": snapshot.charged_peak_bytes,
        "denied_allocations": snapshot.denied_allocations,
        "measurement_scope": "WORKER_PROCESS_LIFETIME_CUMULATIVE",
        "peak_scope": "PROCESS_LIFETIME_NOT_QUERY",
        "snapshot_boundary": "AFTER_TRACE_FINALIZATION_BEFORE_OBSERVATION_SERIALIZATION_AND_UPLOAD",
        "live_values_are_per_query": false
    })
}
fn safe_id(v: &str) -> bool {
    !v.is_empty()
        && v.len() <= 160
        && v.bytes()
            .all(|b| b.is_ascii_alphanumeric() || b"_- .".contains(&b))
        && !v.contains(' ')
}
fn require_inline_reference_json(reference_json: Option<&str>) -> Result<()> {
    let raw = reference_json.context("INLINE_REFERENCE_REQUIRED: frozen campaign requests must carry reference_json")?;
    if raw.len() > MAX_REFERENCE_JSON_BYTES {
        bail!("REFERENCE_TOO_LARGE: raw reference exceeds frozen byte cap")
    }
    Ok(())
}
/// Bind telemetry provenance to the compiled capture profile, not request input.
fn checked_platform_capture(
    frozen_config: &Value,
    expected_identities: &Value,
    actual_telemetry_build: Option<&str>,
) -> Result<Value> {
    let profile = frozen_config
        .get("platform_capture")
        .cloned()
        .unwrap_or_else(|| {
            json!({"mode":"telemetry_api","external_extension":"REQUIRED_EXTERNAL_PROCESS",
            "external_extension_semantics":"REQUIREMENT_ONLY_ACTUAL_DEPLOYMENT_PROVEN_BY_DEPLOYMENT_AND_READINESS_RECEIPTS",
            "raw_telemetry_api_events":"REQUIRED"})
        });
    match profile["mode"].as_str() {
        Some("cloudwatch_only") => {
            if expected_identities.get("telemetry") != Some(&Value::Null)
                || actual_telemetry_build.is_some_and(|value| !value.is_empty())
            {
                bail!(
                    "cloudwatch-only profile requires explicit null telemetry identity and no telemetry build"
                )
            }
            if profile["external_extension"] != "NOT_DEPLOYED"
                || profile["raw_telemetry_api_events"] != "NOT_INSTRUMENTED_BY_PROFILE"
            {
                bail!("cloudwatch-only frozen platform availability mismatch")
            }
        }
        Some("telemetry_api") | Some("telemetry_api_internal") => {
            if profile["mode"] == "telemetry_api"
                && (profile["external_extension"] != "REQUIRED_EXTERNAL_PROCESS"
                    || profile["external_extension_semantics"]
                        != "REQUIREMENT_ONLY_ACTUAL_DEPLOYMENT_PROVEN_BY_DEPLOYMENT_AND_READINESS_RECEIPTS")
            {
                bail!("external telemetry extension profile must state requirement, not deployment state")
            }
            if profile["mode"] == "telemetry_api_internal"
                && (expected_identities.get("telemetry") != expected_identities.get("build")
                    || profile["external_extension"] != "NOT_DEPLOYED"
                    || profile["internal_extension"] != "REQUIRED_RUNTIME_THREADS"
                    || profile["raw_telemetry_api_events"] != "REQUIRED")
            {
                bail!("internal telemetry must be embedded in the identified worker package")
            }
            let expected = expected_identities
                .get("telemetry")
                .and_then(Value::as_str)
                .context("full platform capture requires telemetry build identity")?;
            if expected.len() != 64
                || !expected.bytes().all(|byte| byte.is_ascii_hexdigit())
                || actual_telemetry_build != Some(expected)
            {
                bail!("telemetry implementation identity mismatch")
            }
        }
        _ => bail!("unsupported frozen platform capture mode"),
    }
    Ok(profile)
}
fn failure_category(stage: &str, message: &str) -> &'static str {
    if message.contains("STORAGE_EXHAUSTED") || message.contains("No space left") {
        "LOCAL_STORAGE_EXHAUSTED"
    } else if message.contains("checksum mismatch") || message.contains("size mismatch") {
        "INPUT_CHECKSUM_MISMATCH"
    } else if message.contains("reference hash mismatch") {
        "REFERENCE_IDENTITY_MISMATCH"
    } else if stage == "s3_transfer" {
        "INPUT_TRANSFER_FAILURE"
    } else if stage == "query_prepare" {
        "PLANNING_ERROR"
    } else if message.contains("Resources exhausted") || message.contains("Failed to allocate") {
        "ENGINE_MEMORY_EXHAUSTED"
    } else {
        "WORKER_FAILURE"
    }
}
impl Worker {
    async fn invoke(
        &self,
        event: LambdaEvent<Value>,
        application_clock: &application_timing::ApplicationClock,
    ) -> Result<Value> {
        let total = application_clock.start_instant();
        let (request_value, aws) = event.into_parts();
        let parse_start = Instant::now();
        let mut r: Request = edinburgh_granular_v3::telemetry_allocations::with_scope(|| {
            serde_json::from_value(request_value)
        })?;
        let typed_request_deserialize_ns = elapsed(parse_start);
        require_inline_reference_json(r.reference_json.as_deref())?;
        let validation_start = Instant::now();
        let actual_memory: u32 = edinburgh_granular_v3::telemetry_allocations::with_scope(|| -> Result<_> {
            Ok(std::env::var("AWS_LAMBDA_FUNCTION_MEMORY_SIZE")?.parse()?)
        })?;
        if r.schema_version != 3
            || r.campaign_id != self.campaign
            || r.spec.memory_mb != actual_memory
            || ![&r.campaign_id, &r.block, &r.cell_id, &r.attempt_id]
                .iter()
                .all(|id| safe_id(id))
        {
            bail!("invocation identity/configuration mismatch")
        }
        if !["capture_only", "query", "fetch_only", "auxiliary"].contains(&r.mode.as_str()) {
            bail!("unsupported mode")
        };
        if let Some(cell_id) = &r.auxiliary_cell_id {
            if r.mode != "auxiliary" || r.block != "auxiliary" {
                bail!("auxiliary block mismatch")
            };
            let cell = edinburgh_granular_v3::auxiliary::frozen_cell(cell_id)?;
            if cell["scale_factor"] != r.spec.scale_factor
                || cell["memory_mb"] != r.spec.memory_mb
                || cell["target_partitions"] != r.spec.target_partitions
            {
                bail!("auxiliary frozen resource mismatch")
            }
        } else {
            r.spec.validate()?;
        }
        let expected_artifact_prefix = edinburgh_granular_v3::telemetry_allocations::with_scope(|| format!(
                "campaigns/{}/{}/{}/{}",
                r.campaign_id,
                if r.block == "reserve" {
                    "sealed-reserve"
                } else {
                    &r.block
                },
                r.cell_id,
                r.attempt_id
            ));
        if r.artifact_prefix != expected_artifact_prefix {
            bail!("artifact prefix must be exact unique attempt identity")
        }
        let (build_id, config_id) = edinburgh_granular_v3::telemetry_allocations::with_scope(|| {
            (std::env::var("BUILD_ID"), std::env::var("CONFIG_ID"))
        });
        if r.expected_identities["build"].as_str() != Some(build_id?.as_str())
            || r.expected_identities["config"].as_str() != Some(config_id?.as_str())
        {
            bail!("worker build/config identity mismatch")
        }
        let frozen_config: Value = edinburgh_granular_v3::telemetry_allocations::with_scope(|| {
            serde_json::from_str(include_str!("../../config/campaign.json"))
        })?;
        if r.application_timing_contract != application_timing::CONTRACT
            || frozen_config["application_timing_contract"] != application_timing::CONTRACT
        {
            bail!("application timing contract mismatch")
        }
        let is_output = edinburgh_granular_v3::telemetry_allocations::with_scope(|| -> Result<_> {
            match &r.auxiliary_cell_id {
                Some(cell) => Ok(edinburgh_granular_v3::auxiliary::frozen_cell(cell)?["kind"] == "output"),
                None => Ok(false),
            }
        })?;
        edinburgh_granular_v3::auxiliary_output::request_contract(
            is_output,
            r.output_capture_contract.as_deref(),
            frozen_config["instrumentation_revision"]["output_failure_retention_contract"].as_str(),
        )?;
        validate_archived_output_descriptor(&r, is_output)?;
        let telemetry_build = match edinburgh_granular_v3::telemetry_allocations::with_scope(|| {
            std::env::var("TELEMETRY_BUILD_ID")
        }) {
            Ok(value) => Some(value),
            Err(std::env::VarError::NotPresent) => None,
            Err(error) => return Err(error.into()),
        };
        let platform_capture = edinburgh_granular_v3::telemetry_allocations::with_scope(|| {
            checked_platform_capture(
                &frozen_config,
                &r.expected_identities,
                telemetry_build.as_deref(),
            )
        })?;
        let frozen_manifest = include_bytes!("../../config/dataset-manifest.json");
        let data_id = edinburgh_granular_v3::telemetry_allocations::with_scope(|| {
            std::env::var("DATA_ID")
        })?;
        let manifest_hash = edinburgh_granular_v3::telemetry_allocations::with_scope(|| {
            sha256(frozen_manifest)
        });
        if r.expected_identities["data"].as_str() != Some(data_id.as_str())
            || r.expected_identities["data"].as_str() != Some(manifest_hash.as_str())
        {
            bail!("INPUT_IDENTITY: data manifest hash mismatch")
        }
        let bucket = edinburgh_granular_v3::telemetry_allocations::with_scope(|| {
            std::env::var("CAMPAIGN_BUCKET")
        })?;
        if r.input_bucket != bucket || r.artifact_bucket != bucket {
            bail!("input/artifact bucket mismatch")
        }
        let expected_tables = edinburgh_granular_v3::telemetry_allocations::with_scope(|| -> Result<_> {
            if let Some(cell) = &r.auxiliary_cell_id {
                edinburgh_granular_v3::auxiliary::required_tables(cell)
            } else {
                Ok(edinburgh_granular_v3::required_tables(&r.spec.query)?
                    .iter()
                    .map(|s| s.to_string())
                    .collect())
            }
        })?;
        if is_output {
            anyhow::ensure!(r.inputs.is_empty(), "OUTPUT_FIXTURE_SOURCE_INPUTS_MUST_BE_EMPTY");
        } else {
            edinburgh_granular_v3::telemetry_allocations::with_scope(|| {
                edinburgh_granular_v3::validate_frozen_inputs(
                    &r.inputs, &expected_tables, r.spec.scale_factor,
                    frozen_config["aws"]["input_prefix"].as_str().context("frozen input prefix")?,
                )
            })?;
        }
        let request_validation_ns = elapsed(validation_start);
        let correlation_start = Instant::now();
        let original_identities = edinburgh_granular_v3::telemetry_allocations::with_scope(|| {
            r.expected_identities.clone()
        });
        let original_inputs = edinburgh_granular_v3::telemetry_allocations::with_scope(|| {
            serde_json::to_value(&r.inputs)
        })?;
        std::fs::create_dir_all("/tmp/granular-correlations")?;
        edinburgh_granular_v3::telemetry_allocations::with_scope(|| -> Result<()> {
            let path = format!("/tmp/granular-correlations/{}.json", aws.request_id);
            let bytes = serde_json::to_vec(
                &json!({"artifact_prefix":r.artifact_prefix,"attempt_id":r.attempt_id,"request_id":aws.request_id}),
            )?;
            std::fs::write(path, bytes)?;
            Ok(())
        })?;
        let correlation_encode_write_ns = elapsed(correlation_start);
        if let Some(fault) = r.fault_case.as_deref() {
            if r.block != "faults"
                || ![
                    "checksum_mismatch",
                    "input_corruption",
                    "storage_guard",
                    "trace_cap",
                    "collector_sink_failure",
                    "incorrect_reference",
                    "missing_object",
                    "reference_hash_mismatch",
                ]
                .contains(&fault)
            {
                bail!("unsupported fault injection scope")
            };
            edinburgh_granular_v3::telemetry_allocations::with_scope(|| {
                if fault == "checksum_mismatch" {
                    r.inputs[0].sha256 = "0".repeat(64)
                }
                if fault == "missing_object" {
                    r.inputs[0].key = format!("{}/deliberately-absent-input", r.artifact_prefix)
                }
                if fault == "reference_hash_mismatch" {
                    r.expected_identities["reference"] = json!("0".repeat(64));
                }
            });
        }
        let trace_fault_case = match r.fault_case.as_deref() {
            Some("trace_cap") => Some(worker_chunk_ipc::TraceFault::TraceCap),
            Some("collector_sink_failure") => {
                Some(worker_chunk_ipc::TraceFault::CollectorSinkFailure)
            }
            _ => None,
        };
        if trace_fault_case.is_some() {
            if !r.trace_enabled {
                bail!("FAULT_TRACE_REQUIRES_TRACE_ENABLED")
            }
            if r.artifact_prefix.split('/').nth(2) != Some("faults") {
                bail!("FAULT_TRACE_PREFIX_INVALID")
            }
        }
        let workspace_start = Instant::now();
        let cold = self.first.swap(false, Ordering::SeqCst);
        let work = edinburgh_granular_v3::telemetry_allocations::with_scope(|| {
            PathBuf::from("/tmp").join(format!("harsh-granular-v3-{}", r.attempt_id))
        });
        let target = edinburgh_granular_v3::telemetry_allocations::with_scope(|| {
            resources::discover_target_identity(std::process::id())
        })?;
        let recorder_start = Instant::now();
        let remote_trace = edinburgh_granular_v3::telemetry_allocations::with_scope(|| {
            worker_remote_trace::RemoteTrace::begin_with_fault(
                &r.attempt_id,
                &aws.request_id,
                &r.artifact_prefix,
                r.trace_enabled,
                target.pid,
                target.start_ticks,
                trace_fault_case,
            )
        })?;
        let recorder_start_ns = elapsed(recorder_start);
        let workspace_setup_ns = elapsed(workspace_start);
        // Resource sampling is helper-owned and continues beyond handler return
        // until the extension confirms the exact runtimeDone worker identity.
        let sampler_start_ns = 0;
        let context = remote_trace.context();
        match trace_fault_case {
            Some(worker_chunk_ipc::TraceFault::TraceCap) => {
                for ordinal in 0..TRACE_CAP_FAULT_EVENT_COUNT {
                    context.event(
                        "fault.trace_cap.synthetic",
                        granular_trace::Outcome::Ok,
                        ordinal,
                        0,
                    );
                }
            }
            Some(worker_chunk_ipc::TraceFault::CollectorSinkFailure) => {
                context.event(
                    "fault.collector_sink_failure.synthetic",
                    granular_trace::Outcome::Ok,
                    1,
                    0,
                );
            }
            None => {}
        }
        let setup_substeps = WorkerSetupSubsteps {
            clock_domain: WorkerClockDomain(&r.attempt_id),
            semantics: "Sequential setup observations already included in handler other_sequential_ns; never add these again",
            typed_request_deserialize_ns,
            request_validation_ns,
            correlation_encode_write_ns,
            workspace_setup_ns,
            remote_trace_begin_ns: recorder_start_ns,
            helper_sampler_start: "HELPER_BEGIN_ACK_ONLY; sampler is helper-owned",
            runtime_transport_json_parse: "NOT_INSTRUMENTED_OUTSIDE_HANDLER",
            typed_parse_boundary: "serde_json::from_value after Lambda runtime JSON-value deserialization",
        };
        context.metadata_ref("worker_setup_substeps", &setup_substeps);
        let mut stages =
            edinburgh_granular_v3::telemetry_allocations::with_scope(serde_json::Map::new);
        let mut failure_stage = "setup";
        let operation:Result<Value>=context.instrument("application.handler",async{
  if r.spill_allowance_bytes<minimum_spill_allowance(){bail!("spill headroom below contract minimum")}
  let sort_allowance=if let Some(cell)=&r.auxiliary_cell_id{let cell=edinburgh_granular_v3::auxiliary::frozen_cell(cell)?;let rows=if cell["kind"]=="output"{cell["row_count"].as_u64().unwrap_or(0)}else{r.inputs.iter().map(|f|f.rows).max().unwrap_or(0)};rows.saturating_mul(64).min(8u64<<30)}else{0};
  let input_bytes=if is_output{0}else{r.inputs.iter().map(|f|f.size_bytes).sum::<u64>()};let output_fixture_bytes=if is_output{r.output_fixture.as_ref().map(|x|x.bytes).unwrap_or(0)}else{0};let normal_needed=input_bytes.saturating_add(output_fixture_bytes).saturating_add((512+64+256)*1024*1024).saturating_add(r.spill_allowance_bytes).saturating_add(sort_allowance);
  let storage_headroom = StorageHeadroomMetadata {
    input_bytes,
    output_fixture_bytes,
    spill_allowance_bytes: r.spill_allowance_bytes,
    trace_allowance_bytes: 512u64 << 20,
    artifact_allowance_bytes: 64u64 << 20,
    safety_margin_bytes: 256u64 << 20,
    auxiliary_sort_allowance_bytes: sort_allowance,
    required_bytes: normal_needed,
    scope: "pre-query guard, not a guarantee of future spill size",
  };
  context.metadata_ref("storage_headroom_contract", &storage_headroom);
  let needed=if r.fault_case.as_deref()==Some("storage_guard"){resources::free_bytes(Path::new("/tmp"))?.saturating_add(1)}else{normal_needed};
  if resources::free_bytes(Path::new("/tmp"))?<needed{bail!("STORAGE_EXHAUSTED: insufficient input/spill/trace headroom")}
  let sql_hash=edinburgh_granular_v3::telemetry_allocations::with_scope(|| -> Result<String> {Ok(if let Some(cell_id)=&r.auxiliary_cell_id{let cell=edinburgh_granular_v3::auxiliary::frozen_cell(cell_id)?;let sql=if cell["kind"]=="output"{cell["fixture_sql"].as_str()}else{cell["template"]["sql"].as_str()}.context("auxiliary SQL")?;sha256(sql.as_bytes())}else{sha256(edinburgh_granular_v3::sql_for(&r.spec.query)?.as_bytes())})})?;if r.expected_identities["sql"].as_str()!=Some(&sql_hash){bail!("SQL identity mismatch")}
  resources::boundary("setup_end");failure_stage="s3_transfer";let fetch=if is_output{json!({"success":true,"status":"NOT_APPLICABLE_ARCHIVED_FIXTURE_ONLY","objects":[]})}else{let t=Instant::now();let fetched=s3::download(&self.client,&r.input_bucket,&r.inputs,&work,&context).await?;edinburgh_granular_v3::telemetry_allocations::with_scope(||stages.insert("fetch_ns".into(),json!(elapsed(t))));fetched};context.metadata_ref("input_objects",&fetch);resources::boundary("fetch_end");if fetch["success"]!=true{bail!("S3 input transfer failed")}
  if r.fault_case.as_deref()==Some("input_corruption"){use tokio::io::AsyncWriteExt;let path=edinburgh_granular_v3::telemetry_allocations::with_scope(||work.join(format!("{}.parquet",r.inputs[0].table)));let mut file=tokio::fs::OpenOptions::new().write(true).open(path).await?;file.write_all(b"BAD!").await?;file.flush().await?;}
  failure_stage="input_verify";let verification=if is_output{json!({"status":"NOT_APPLICABLE_ARCHIVED_FIXTURE_ONLY","source_inputs":0})}else{let t=Instant::now();let result=if let Some(cell)=&r.auxiliary_cell_id{let tables=edinburgh_granular_v3::auxiliary::required_tables(cell)?;edinburgh_granular_v3::verify_declared_inputs(&work,&r.inputs,&tables).await}else{verify_inputs(&work,&r.inputs,&r.spec.query).await};edinburgh_granular_v3::telemetry_allocations::with_scope(||stages.insert("input_verify_ns".into(),json!(elapsed(t))));result?};edinburgh_granular_v3::telemetry_allocations::with_scope(||context.metadata("input_verification",verification));resources::boundary("verification_end");
  if r.mode=="fetch_only"{return Ok(edinburgh_granular_v3::telemetry_allocations::with_scope(||json!({"query_success":true,"correctness_success":true,"mode":"fetch_only"})))}
  failure_stage="reference_load";let t=Instant::now();let expected_reference_hash=r.expected_identities["reference"].as_str();let from_request=take_request_reference(&mut r.reference_json,&mut r.reference,expected_reference_hash)?;let mut reference=if let Some(reference)=from_request{reference}else{let key=r.reference_key.as_ref().context("reference required")?;let obj=self.client.get_object().bucket(&r.input_bucket).key(key).send().await?;let content_length=obj.content_length().context("reference object content length missing")?;if content_length<0||content_length as usize>MAX_REFERENCE_JSON_BYTES{bail!("REFERENCE_TOO_LARGE: S3 reference exceeds frozen byte cap")};let body=obj.body.collect().await?.into_bytes();if body.len()>MAX_REFERENCE_JSON_BYTES{bail!("REFERENCE_TOO_LARGE: S3 reference body exceeds frozen byte cap")};let actual=edinburgh_granular_v3::telemetry_allocations::with_scope(||sha256(&body));if expected_reference_hash!=Some(actual.as_str()){bail!("reference hash mismatch")};edinburgh_granular_v3::telemetry_allocations::with_scope(||serde_json::from_slice(&body))?};edinburgh_granular_v3::telemetry_allocations::with_scope(||stages.insert("reference_load_ns".into(),json!(elapsed(t))));
  if r.fault_case.as_deref()==Some("incorrect_reference"){edinburgh_granular_v3::telemetry_allocations::with_scope(||{if let Some(row)=reference["rows"].as_array_mut().and_then(|rows|rows.first_mut()).and_then(Value::as_object_mut){if let Some(key)=row.keys().next().cloned(){row.insert(key,json!("FAULT_INJECTED_WRONG_RESULT"));}}reference["tie_groups"]=json!([]);});}
  if let Some(cell)=&r.auxiliary_cell_id{
   failure_stage="auxiliary_execution";
   let sink_attempt=edinburgh_granular_v3::telemetry_allocations::with_scope(||r.attempt_id.clone());let sink_key=edinburgh_granular_v3::telemetry_allocations::with_scope(||format!("{}/pre-collection.json",r.artifact_prefix));let sink_path=edinburgh_granular_v3::telemetry_allocations::with_scope(||work.join("pre-collection.json"));let spill_dir=edinburgh_granular_v3::telemetry_allocations::with_scope(||work.join("spill"));let auxiliary_dir=edinburgh_granular_v3::telemetry_allocations::with_scope(||work.join("auxiliary"));
   let snapshot_sink=auxiliary_snapshot_sink(sink_attempt,sink_key,sink_path);
   let mut result=if is_output {
    let fixture=r.output_fixture.as_ref().context("OUTPUT_FIXTURE_DESCRIPTOR_REQUIRED")?;
    let fixture_path=edinburgh_granular_v3::telemetry_allocations::with_scope(||work.join("output-fixture.arrow"));
    let started=Instant::now();
    let fetch_result=edinburgh_granular_v3::s3::download_output_fixture(&self.client,&fixture.bucket,&fixture.key,
        fixture.version_id.as_deref(),&fixture.version_state,&fixture.storage_identity_mode,&fixture.etag,
        &fixture_path,fixture.bytes,&fixture.sha256,&context).await;
    edinburgh_granular_v3::telemetry_allocations::with_scope(||stages.insert("output_fixture_fetch_ns".into(),elapsed(started).into()));
    let fetch=fetch_result?;
    edinburgh_granular_v3::telemetry_allocations::with_scope(||context.metadata("output_fixture_fetch",fetch));
    let descriptor=serde_json::to_value(fixture)?;
    edinburgh_granular_v3::auxiliary::run_archived_output_fixture_only(cell,&auxiliary_dir,
        Some(&reference),Some(&snapshot_sink),&fixture_path,&descriptor).await?
   } else {
    edinburgh_granular_v3::auxiliary::run(cell,&work,&spill_dir,&auxiliary_dir,&r.inputs,&context,Some(&reference),Some(&snapshot_sink)).await?
   };
   if is_output {
    let client=self.client.clone();let bucket=r.artifact_bucket.clone();let upload_context=context.clone();
    result=edinburgh_granular_v3::auxiliary_output::publish(result,&auxiliary_dir,&r.artifact_bucket,&r.artifact_prefix,
        move|key,bytes|async move{s3::put_workload_output(&client,&bucket,&key,bytes,&upload_context).await}).await;
   }
   return Ok(result)
  }
  failure_stage="query_prepare";let spill_dir=edinburgh_granular_v3::telemetry_allocations::with_scope(||work.join("spill"));let prepared=prepare(r.spec.clone(),&work,&spill_dir,&r.inputs).await?;
  let snapshot_path=edinburgh_granular_v3::telemetry_allocations::with_scope(||work.join("pre-collection.json"));let (_snapshot_bytes,serialization_ns)=write_telemetry_json(&snapshot_path,&prepared.snapshot)?;let t=Instant::now();let precollection_key=edinburgh_granular_v3::telemetry_allocations::with_scope(||format!("{}/pre-collection.json",r.artifact_prefix));let receipt=upload_telemetry_artifact(&snapshot_path,precollection_key,&r.attempt_id)?;edinburgh_granular_v3::telemetry_allocations::with_scope(||{stages.insert("pre_execution_serialize_ns".into(),json!(serialization_ns));stages.insert("pre_execution_persist_ns".into(),json!(elapsed(t)));});
  failure_stage="query_collect";let mut result=execute(prepared,Some(&reference),&context).await;edinburgh_granular_v3::telemetry_allocations::with_scope(||result["pre_collection_artifact"]=receipt);Ok(result)
 }).await;
        let mut observation = edinburgh_granular_v3::telemetry_allocations::with_scope(|| {
            match operation {
                Ok(v) => v,
                Err(e) => {
                    json!({"query_success":false,"correctness_success":false,"input_verification":e.downcast_ref::<edinburgh_granular_v3::InputVerificationError>().map(|v|v.records.clone()),"failure":{"category":failure_category(failure_stage,&format!("{e:#}")),"stage":failure_stage,"message":format!("{e:#}")}})
                }
            }
        });
        // Preserve every measured inner stopwatch before assembling disjoint
        // outer stages. Stream/sink intervals overlap and remain diagnostic only.
        edinburgh_granular_v3::telemetry_allocations::with_scope(|| {
            observation["raw_execution_stages_ns"] = observation["stages_ns"].clone();
            let mut overlapping_details = serde_json::Map::new();
            for key in ["stream_next_elapsed_ns", "sink_schema_digest_ns"] {
                if let Some(value) = observation["stages_ns"].get(key) {
                    overlapping_details.insert(key.into(), value.clone());
                }
            }
            observation["overlapping_stage_details_ns"] = Value::Object(overlapping_details);
            observation["overlapping_stage_details_semantics"] = json!(
                "Original inclusive auxiliary stopwatches; retained without adding to disjoint handler stages. Absent keys were not produced by this execution mode or failed path."
            );
            if let Some(inner) = observation["stages_ns"].as_object() {
                for (k, v) in inner {
                    if !["stream_next_elapsed_ns", "sink_schema_digest_ns"].contains(&k.as_str()) {
                        stages.insert(k.clone(), v.clone());
                    }
                }
            }
        });
        let compatibility = elapsed(total);
        let t = Instant::now();
        let mut cleanup_errors = vec![];
        for f in &r.inputs {
            let path = edinburgh_granular_v3::telemetry_allocations::with_scope(|| {
                work.join(format!("{}.parquet", f.table))
            });
            if path.exists() {
                if let Err(e) = context
                    .instrument("cleanup.input_delete", tokio::fs::remove_file(path))
                    .await
                {
                    edinburgh_granular_v3::telemetry_allocations::with_scope(|| {
                        cleanup_errors.push(e.to_string())
                    })
                }
            }
        }
        let spill_path = edinburgh_granular_v3::telemetry_allocations::with_scope(|| {
            work.join("spill")
        });
        if spill_path.exists() {
            if let Err(e) = context
                .instrument(
                    "cleanup.spill_delete",
                    tokio::fs::remove_dir_all(spill_path),
                )
                .await
            {
                edinburgh_granular_v3::telemetry_allocations::with_scope(|| {
                    cleanup_errors.push(e.to_string())
                })
            }
        }
        // The terminal artifact assembly below is synchronous; keep this scope
        // away from query awaits and their DataFusion task allocations.
        let _terminal_telemetry_scope = AllocationScope::enter();
        stages.insert("cleanup_ns".into(), json!(elapsed(t)));
        let handler = application_clock.prefix_checkpoint()?;
        let accounted = stages.values().filter_map(Value::as_u64).sum::<u64>();
        if handler < accounted {
            bail!("outer stage accounting overlaps")
        };
        stages.insert("other_sequential_ns".into(), json!(handler - accounted));
        let trace_finalize_start = Instant::now();
        drop(context);
        let remote_trace_result =
            edinburgh_granular_v3::telemetry_allocations::with_scope(|| remote_trace.finish());
        let trace_seal = remote_trace_result.seal_ns;
        let trace_finalize_wait_ns = elapsed(trace_finalize_start);
        let trace_complete = remote_trace_result.trace_complete;
        let trace_archive_complete = remote_trace_result.archive_complete;
        let trace_status = remote_trace_result.status.clone();
        let trace_durable_chunks = remote_trace_result.durable_chunks;
        let trace_durable_bytes = remote_trace_result.durable_bytes;
        let trace_failure = remote_trace_result.failure.clone();
        let trace_index = remote_trace_result.index;
        let helper_trace_manifest = remote_trace_result.helper_manifest;
        let helper_trace_artifact_refs = remote_trace_result.artifact_refs;
        let collector_s3_status = remote_trace_result.collector_s3_status;
        let trace_upload_status = remote_trace_result.upload_status;
        observation["spill_allowance_bytes"] = json!(r.spill_allowance_bytes);
        observation["fault_case"] = json!(r.fault_case);
        observation["original_identities"] = original_identities;
        observation["original_inputs"] = original_inputs;
        observation["effective_inputs"] = json!(r.inputs);
        observation["schema_version"] = json!(3);
        observation["campaign_id"] = json!(r.campaign_id);
        observation["block"] = json!(r.block);
        observation["cell_id"] = json!(r.cell_id);
        observation["attempt_id"] = json!(r.attempt_id);
        observation["request_id"] = json!(aws.request_id);
        observation["spec"] = json!(r.spec);
        observation["identities"] = r.expected_identities;
        observation["stages_ns"] = Value::Object(stages);
        observation["stages_ns"]["handler_ns"] = json!(handler);
        observation["application_timing_contract"] = json!(application_timing::CONTRACT);
        observation["application_completion_status"] = json!("AWAITING_OUTER_FUTURE_RETURN");
        observation["legacy_v2_checkpoint_ns"] = json!(compatibility);
        observation["trace_seal_ns"] = json!(trace_seal);
        observation["trace_complete"] = json!(trace_complete);
        observation["trace_index"] = trace_index;
        observation["worker_telemetry_heap"] = worker_heap_observation(self.telemetry_heap.snapshot());
        observation["helper_trace_manifest_identity"] = helper_trace_manifest;
        observation["resources"] = json!({
            "availability":"HELPER_PENDING_RUNTIME_DONE",
            "complete":false,
            "sampler_start":"helper Begin acknowledged",
            "sampler_stop":"after exact AWS runtimeDone worker PID/starttime match",
            "artifact_key":format!("{}/trace/target-process.jsonl",r.artifact_prefix),
        });
        observation["remote_trace_status"] = json!({
            "state":trace_status,
            "durable_chunks":trace_durable_chunks,
            "durable_bytes":trace_durable_bytes,
            "trace_complete":trace_complete,
            "archive_complete":trace_archive_complete,
            "failure":trace_failure,
            "scope":"Trace-index terminal state, helper manifest, collector journal, and uploaded artifact references are reported independently; sampler remains pending until runtimeDone.",
        });
        observation["worker_setup_substeps"] = serde_json::to_value(&setup_substeps)?;
        observation["sampler_stop_ns"] = Value::Null;
        observation["helper_trace_finalize_wait_ns"] = json!(trace_finalize_wait_ns);
        observation["platform_capture"] = platform_capture;
        observation["telemetry_extension_checkpoint"] =
            if observation["platform_capture"]["mode"] == "cloudwatch_only" {
                Value::Null
            } else {
                read_json_nofollow_capped(
                    Path::new("/tmp/granular-telemetry-status.json"),
                    MAX_TELEMETRY_STATUS_JSON_BYTES,
                )
                .ok()
                .unwrap_or(Value::Null)
            };
        observation["cleanup_success"] = json!(cleanup_errors.is_empty());
        observation["cleanup_errors"] = json!(cleanup_errors);
        observation["lifecycle"] = json!(if cold { "cold" } else { "warm" });
        observation["process_uuid"] = json!(self.process);
        observation["actual_memory_mb"] = json!(actual_memory);
        observation["feature_snapshots"]["preinvoke"] = r.preinvoke_snapshot;
        observation["platform_join_complete"] = json!(false);
        observation["benchmark_eligible"] = json!(false);
        observation["plan_fingerprint"] =
            observation["feature_snapshots"]["postplan"]["plan_fingerprint"].clone();
        observation["plan_sha256"] =
            observation["feature_snapshots"]["postplan"]["plan_sha256"].clone();
        observation["physical_plan"] =
            observation["feature_snapshots"]["postplan"]["physical_plan"].clone();
        observation["outer_stage_names"] = json!(observation["stages_ns"]
            .as_object()
            .unwrap()
            .keys()
            .filter(|k| k.as_str() != "handler_ns")
            .collect::<Vec<_>>());
        observation["boundary"] = json!({"handler":"application_handler_prefix_v4: outer application-future entry through input/spill cleanup; excludes prefix resource sample, sampler stop, trace seal, final artifact serialization/upload and runtime return","legacy_v2_checkpoint":"application completion before cleanup; compatibility requires further target audit","final_suffix":"Direct application-future completion is joined from the separately published request-bound completion record; not yet available in this prefix artifact"});
        let mut artifacts = vec![];
        let artifact_export_costs: Vec<Value> = Vec::new();
        let observed_upload_records = observation["trace_index"]["sink_uploads"]
            .as_array()
            .map(Vec::len);
        // The helper owns trace chunks, the trace index, and process resources.
        // The worker only consumes the bounded local index after helper ACK;
        // it does not re-upload helper-owned files from the shared workspace.
        let extension_ack_journal = Path::new("/tmp/granular-correlations")
            .join(format!("{}.extension-artifact-acks.jsonl", r.attempt_id));
        let extension_ack_artifact = if extension_ack_journal.exists() {
            Some(upload_telemetry_artifact(
                &extension_ack_journal,
                format!("{}/trace/extension-artifact-acks.jsonl", r.artifact_prefix),
                &r.attempt_id,
            )?)
        } else {
            None
        };
        if let Some(artifact) = extension_ack_artifact.as_ref() {
            artifacts.push(artifact.clone());
        }
        let upload_journal_complete = trace_upload_status["complete"].as_bool() == Some(true);
        observation["trace_upload_journal"] = json!({
            "status":trace_upload_status,
            "observed_upload_records": observed_upload_records,
            "durable_chunks": trace_durable_chunks,
            "durable_bytes": trace_durable_bytes,
            "artifact_refs":helper_trace_artifact_refs.clone(),
            "scope":"Actual helper manifest references for trace index, finalization, chunks, upload journal, collector S3 journal, and durable chunks. Worker does not copy or re-upload helper-owned trace journals."
        });
        let collector_s3_complete = collector_s3_status["complete"].as_bool() == Some(true);
        observation["collector_s3_journal"] = json!({
            "status":collector_s3_status,
            "artifact_ref":helper_trace_artifact_refs.as_array().and_then(|refs| refs.iter().find(|item| item["key"].as_str().is_some_and(|key| key.ends_with("/trace/collector-s3.jsonl")))).cloned().unwrap_or(Value::Null),
            "scope":"Actual helper-owned nonrecursive trace chunk persistence and S3 SDK-attempt journal status."
        });
        observation["extension_artifact_ack_journal"] = json!({
            "artifact": extension_ack_artifact,
            "scope": "Durably fsynced extension upload ACK identities through the journal snapshot upload. The observation and completion uploads append later ACKs and therefore form a finite, explicitly reported suffix."
        });
        observation["artifacts"] = json!(artifacts);
        observation["artifact_export_costs"] = json!(artifact_export_costs);
        observation["archive_complete"] =
            json!(trace_archive_complete && upload_journal_complete && collector_s3_complete);
        let encode = Instant::now();
        let observation_path = work.join("observation.json");
        let observation_file = File::create(&observation_path)?;
        let mut observation_writer =
            BoundedHashFileWriter::new(observation_file, MAX_OBSERVATION_JSON_BYTES);
        serde_json::to_writer(&mut observation_writer, &observation)?;
        let (observation_sha256, observation_bytes) = observation_writer.finish()?;
        let observation_serialize_ns = elapsed(encode);
        let observation_upload_start = Instant::now();
        let artifact = upload_telemetry_artifact(
            &observation_path,
            format!("{}/observation.json", r.artifact_prefix),
            &r.attempt_id,
        )?;
        if artifact["sha256"].as_str() != Some(observation_sha256.as_str())
            || artifact["bytes"].as_u64() != Some(observation_bytes)
        {
            bail!("extension observation artifact identity mismatch")
        }
        let observation_upload_ns = elapsed(observation_upload_start);
        // The helper still owns the process sampler in this shared workspace
        // until runtimeDone. Cleanup is deferred to that exact lifecycle join.
        let final_workspace_cleanup_ns = 0u64;
        Ok(
            json!({"schema_version":3,"campaign_id":r.campaign_id,"block":r.block,"cell_id":r.cell_id,"attempt_id":r.attempt_id,"request_id":aws.request_id,"artifact":artifact,"query_success":observation["query_success"],"correctness_success":observation["correctness_success"],"trace_complete":observation["trace_complete"],"archive_complete":observation["archive_complete"],"platform_join_complete":false,"benchmark_eligible":false,"final_workspace_cleanup":false,"finalization":{"observation_serialize_ns":observation_serialize_ns,"observation_upload_ns":observation_upload_ns,"trace_seal_ns":trace_seal,"sampler_stop_ns":null,"workspace_cleanup_ns":final_workspace_cleanup_ns,"workspace_cleanup":"DEFERRED_TO_HELPER_AFTER_RUNTIME_DONE","runtime_response_serialization":"NOT_INSTRUMENTED_OUTSIDE_HANDLER","finite_suffix":"response construction/serialization/transport follows these checkpoints"},"lifecycle":observation["lifecycle"],"process_uuid":self.process}),
        )
    }
}
#[path = "telemetry_extension.rs"]
mod runtime_telemetry;

fn main() -> Result<()> {
    let worker_heap = WORKER_ALLOCATOR.initialize(WORKER_TELEMETRY_HEAP_BYTES)?;
    if worker_heap.capacity() != WORKER_TELEMETRY_HEAP_BYTES {
        bail!("worker fixed heap capacity disagrees with frozen 16 MiB contract")
    }
    let frozen: Value = edinburgh_granular_v3::telemetry_allocations::with_scope(|| {
        serde_json::from_str(include_str!("../../config/campaign.json"))
    })?;
    if frozen["telemetry_resource_contract"]["request_reference_cap_bytes"].as_u64()
        != Some(MAX_REFERENCE_JSON_BYTES as u64)
    {
        bail!("frozen request reference byte cap disagrees with worker implementation")
    }
    let (telemetry_pool, result_index_reservation) =
        edinburgh_granular_v3::telemetry_allocations::with_scope(|| -> Result<_> {
            let pool = TelemetryMemoryPool::approved_v1()?;
            let reservation = pool.reserve(PoolClass::ResultIndex, 1024 * 1024)?;
            Ok((pool, reservation))
        })?;
    let internal_collector = if frozen["platform_capture"]["mode"] == "telemetry_api_internal" {
        Some(Arc::new(
            edinburgh_granular_v3::telemetry_allocations::with_scope(|| {
                runtime_telemetry::start_internal(telemetry_pool.clone())
            })?,
        ))
    } else {
        None
    };
    edinburgh_granular_v3::telemetry_allocations::with_scope(|| {
        datafusion::physical_plan::granular_instrumentation::install().map_err(anyhow::Error::msg)
    })?;
    tokio::runtime::Builder::new_multi_thread()
        .worker_threads(2)
        .enable_all()
        .build()?
        .block_on(async {
            let config = aws_config::defaults(aws_config::BehaviorVersion::latest())
                .timeout_config(
                    aws_config::timeout::TimeoutConfig::builder()
                        .connect_timeout(std::time::Duration::from_secs(10))
                        .read_timeout(std::time::Duration::from_secs(30))
                        .operation_attempt_timeout(std::time::Duration::from_secs(45))
                        .operation_timeout(std::time::Duration::from_secs(90))
                        .build(),
                )
                .retry_config(aws_config::retry::RetryConfig::standard().with_max_attempts(3))
                .load()
                .await;
            let client = aws_sdk_s3::Client::new(&config);
            let worker = edinburgh_granular_v3::telemetry_allocations::with_scope(|| -> Result<_> {
                Ok(Arc::new(Worker {
                    client,
                    process: uuid::Uuid::new_v4().to_string(),
                    first: AtomicBool::new(true),
                    campaign: std::env::var("CAMPAIGN_ID")?,
                    telemetry_heap: worker_heap,
                    telemetry_pool: telemetry_pool.clone(),
                    _result_index_reservation: result_index_reservation,
                }))
            })?;
            lambda_runtime::run(service_fn(move |event:LambdaEvent<Value>| {
                let worker = worker.clone();
                let collector = internal_collector.clone();
                async move {
                    if collector.as_ref().is_some_and(|handle| handle.is_finished()) {
                        return Err(lambda_runtime::Error::from("internal telemetry collector terminated"));
                    }
                    let (request_id,attempt_id)=edinburgh_granular_v3::telemetry_allocations::with_scope(|| (
                        event.context.request_id.clone(),
                        event.payload["attempt_id"].as_str().unwrap_or("").to_owned(),
                    ));
                    let setup=edinburgh_granular_v3::telemetry_allocations::with_scope(|| -> Result<_> {
                        let frozen:Value=serde_json::from_str(include_str!("../../config/campaign.json"))?;
                        let destination=application_timing::observer_destination(&frozen,&event.payload,&request_id);
                        let identity=json!({"request_id":request_id,"campaign_id":event.payload["campaign_id"],"block":event.payload["block"],"cell_id":event.payload["cell_id"],"attempt_id":event.payload["attempt_id"],"process_uuid":worker.process,"build_id":std::env::var("BUILD_ID").ok(),"config_id":std::env::var("CONFIG_ID").ok(),"identities":event.payload["expected_identities"]});
                        Ok((frozen,destination,identity))
                    });
                    let (frozen,destination,identity)=edinburgh_granular_v3::telemetry_allocations::with_scope(|| {
                        setup.map_err(|error|lambda_runtime::Error::from(error.to_string()))
                    })?;
                    let clock=application_timing::ApplicationClock::start();
                    let mut result=worker.invoke(event,&clock).await;
                    let completed=Instant::now();
                    // Everything from completion publication through response
                    // assembly is synchronous telemetry materialization.
                    let _completion_telemetry_scope = AllocationScope::enter();
                    let completion=edinburgh_granular_v3::telemetry_allocations::with_scope(|| clock.completion(completed,&identity,result.is_ok()));
                    let mut completion_json:Option<String>=None;
                    let mut completion_identity=Value::Null;
                    let mut completion_artifact=Value::Null;
                    let mut observer=edinburgh_granular_v3::telemetry_allocations::with_scope(|| json!({"serialize_ns":null,"publish_ns":null,"marker_ns":null,"outside_application_future":true,"marker_clock_scope":"Response reports elapsed after marker publication; the marker itself cannot contain its own completed duration."}));
                    let publication=match (&completion,destination) {
                        (Ok(value),Ok((bucket,key)))=>{
                            let start=Instant::now();
                            let encoded=edinburgh_granular_v3::telemetry_allocations::with_scope(|| {
                                let mut writer=BoundedVecWriter::new(MAX_COMPLETION_JSON_BYTES);
                                serde_json::to_writer(&mut writer,value).map(|()|writer.bytes)
                            });
                            observer["serialize_ns"]=json!(elapsed(start));
                            match encoded {
                                Ok(bytes)=>{
                                    let completion_len=bytes.len();
                                    let completion_hash=sha256(&bytes);
                                    let serialized=String::from_utf8(bytes).expect("serde JSON UTF8");
                                    let directory=Path::new("/tmp/granular-correlations");
                                    std::fs::create_dir_all(directory)?;
                                    let path=directory.join(format!("{request_id}.completion.json"));
                                    let mut file=File::create(&path)?;
                                    file.write_all(serialized.as_bytes())?;
                                    file.sync_all()?;
                                    completion_json=Some(serialized);
                                    completion_identity=json!({"bucket":bucket,"key":key,"sha256":completion_hash,"bytes":completion_len});
                                    let start=Instant::now();let uploaded=upload_telemetry_artifact(&path,key.clone(),&attempt_id);observer["publish_ns"]=json!(elapsed(start));
                                    let _=std::fs::remove_file(path);
                                    match uploaded {Ok(artifact)=>{let status=if artifact["outcome"]=="ACKNOWLEDGED"{"ACKNOWLEDGED"}else{"RECONCILED"};completion_artifact=artifact;json!({"status":status})},Err(error)=>json!({"status":"FAILED","failure_phase":"publication","error":format!("{error:#}")})}
                                },
                                Err(error)=>json!({"status":"FAILED","failure_phase":"serialization","error":error.to_string()})
                            }
                        },
                        (Err(error),_)=>json!({"status":"FAILED","failure_phase":"completion","error":format!("{error:#}")}),
                        (_,Err(error))=>json!({"status":"FAILED","failure_phase":"destination_validation","error":format!("{error:#}")}),
                    };
                    let completion_value=completion.unwrap_or(Value::Null);
                    let marker_start=Instant::now();
                    let marker = edinburgh_granular_v3::telemetry_allocations::with_scope(|| (|| -> Result<()> {
                        let directory = Path::new("/tmp/granular-correlations");
                        std::fs::create_dir_all(directory)?;
                        let temporary = directory.join(format!("{request_id}.done.writing"));
                        let destination = directory.join(format!("{request_id}.done.json"));
                        let file = File::create(&temporary)?;
                        let mut writer =
                            BoundedHashFileWriter::new(file, MAX_COMPLETION_MARKER_BYTES);
                        let marker = CompletionMarker {
                            request_id: &request_id,
                            application_future_returned: true,
                            application_result_ok: result.is_ok(),
                            application_completion: &completion_value,
                            application_completion_json: &completion_json,
                            application_completion_identity: &completion_identity,
                            application_completion_artifact: &completion_artifact,
                            application_completion_publication: &publication,
                            application_completion_observer: &observer,
                            utc_ms: std::time::SystemTime::now()
                                .duration_since(std::time::UNIX_EPOCH)
                                .unwrap_or_default()
                                .as_millis()
                                .to_string(),
                        };
                        serde_json::to_writer(&mut writer, &marker)?;
                        let _ = writer.finish()?;
                        std::fs::rename(temporary, destination)?;
                        File::open(directory)?.sync_all()?;
                        Ok(())
                    })());
                    observer["marker_ns"]=json!(elapsed(marker_start));
                    observer["marker_success"]=json!(marker.is_ok());
                    if let Err(error)=marker{eprintln!("GRANULAR_HANDLER_TERMINAL_MARKER_FAILED {error:#}");observer["marker_error"]=json!(format!("{error:#}"));}
                    if let Ok(response)=&mut result {
                        response["application_completion"]=completion_value;
                        response["application_completion_json"]=json!(completion_json);
                        response["application_completion_identity"]=completion_identity;
                        response["application_completion_artifact"]=completion_artifact;
                        response["application_completion_publication"]=publication;
                        response["application_completion_observer"]=observer;
                    }
                    result.map_err(|e| lambda_runtime::Error::from(format!("{e:#}")))
                }
            }))
            .await
            .map_err(|e| anyhow::anyhow!(e.to_string()))
        })
}

#[cfg(test)]
mod platform_capture_tests {
    #[test]
    fn auxiliary_snapshot_sink_defers_io_until_future_poll() {
        let path = std::env::temp_dir()
            .join(format!("snapshot-sink-{}.json", uuid::Uuid::new_v4()));
        let sink = super::auxiliary_snapshot_sink(
            "test-attempt".to_owned(),
            "test-prefix/pre-collection.json".to_owned(),
            path.clone(),
        );
        let future = sink(serde_json::json!({"test": true}));
        assert!(!path.exists());
        drop(future);
        assert!(!path.exists());
    }

    #[test]
    fn worker_heap_formatter_labels_process_lifetime_and_finite_boundary() {
        let value = super::worker_heap_observation(telemetry_fixed_heap::HeapSnapshot {
            capacity_bytes: 16 * 1024 * 1024,
            fixed_metadata_bytes: 4096,
            allocatable_bytes: 16 * 1024 * 1024 - 4096,
            requested_live_bytes: 512,
            requested_peak_bytes: 2048,
            charged_live_bytes: 1024,
            charged_peak_bytes: 4096,
            denied_allocations: 0,
        });
        assert_eq!(value["capacity_bytes"], 16 * 1024 * 1024);
        assert_eq!(value["requested_live_bytes"], 512);
        assert_eq!(value["charged_peak_bytes"], 4096);
        assert_eq!(value["denied_allocations"], 0);
        assert_eq!(value["measurement_scope"], "WORKER_PROCESS_LIFETIME_CUMULATIVE");
        assert_eq!(value["peak_scope"], "PROCESS_LIFETIME_NOT_QUERY");
        assert_eq!(value["snapshot_boundary"], "AFTER_TRACE_FINALIZATION_BEFORE_OBSERVATION_SERIALIZATION_AND_UPLOAD");
        assert_eq!(value["live_values_are_per_query"], false);
    }

    #[test]
    fn terminal_trace_conversion_releases_recorder_reservation_before_finalization() {
        let pool = granular_trace::TelemetryMemoryPool::approved_v1().unwrap();
        let path = std::env::temp_dir().join(format!("trace-release-{}", uuid::Uuid::new_v4()));
        let config = granular_trace::TraceConfig {
            invocation_id: "release-test".into(),
            memory_budget_bytes: 1 << 20,
            telemetry_pool: Some(pool.clone()),
            chunk_bytes: 2048,
            control_reserve_bytes: 32 << 10,
            sink_reserve_bytes: 2048,
            spool_cap_bytes: 1 << 20,
            total_cap_bytes: 1 << 20,
            ..Default::default()
        };
        let recorder = granular_trace::Recorder::start(config, &path).unwrap();
        let context = recorder.context();
        context.metadata_ref("borrowed", &serde_json::json!({"rows": 7}));
        let summary = recorder.finish().unwrap();
        assert!(pool.snapshot().reserved_bytes > 0);
        let (value, complete) = super::trace_index_value(summary, context).unwrap();
        assert_eq!(value["complete"], complete);
        assert_eq!(value["metadata"]["borrowed"]["rows"], 7);
        assert_eq!(pool.snapshot().reserved_bytes, 0);
        std::fs::remove_dir_all(path).unwrap();
    }

    use super::*;

    #[test]
    fn request_reference_loader_consumes_raw_source_and_unused_duplicate() {
        let value = json!({"rows":[{"x":1}],"tie_groups":[]});
        let raw = serde_json::to_string(&value).unwrap();
        let expected = sha256(raw.as_bytes());
        let mut reference_json = Some(raw);
        let mut duplicate_value = Some(json!({"unused":"duplicate"}));

        let loaded =
            take_request_reference(&mut reference_json, &mut duplicate_value, Some(&expected))
                .unwrap()
                .unwrap();

        assert_eq!(loaded, value);
        assert!(reference_json.is_none());
        assert!(duplicate_value.is_none());
    }

    #[test]
    fn frozen_campaign_requires_bounded_inline_reference_json() {
        assert!(require_inline_reference_json(None)
            .unwrap_err()
            .to_string()
            .contains("INLINE_REFERENCE_REQUIRED"));
        assert!(require_inline_reference_json(Some("{}")).is_ok());
        let mut at_limit = "x".repeat(MAX_REFERENCE_JSON_BYTES);
        assert!(require_inline_reference_json(Some(&at_limit)).is_ok());
        at_limit.push('x');
        assert!(require_inline_reference_json(Some(&at_limit))
            .unwrap_err()
            .to_string()
            .contains("REFERENCE_TOO_LARGE"));
    }

    #[test]
    fn inline_reference_hashing_moves_value_without_serialized_byte_buffer() {
        let value = json!({"rows":[{"x":1},{"x":2}],"tie_groups":[]});
        let expected = sha256(&serde_json::to_vec(&value).unwrap());
        let mut reference_json = None;
        let mut inline = Some(value.clone());

        let loaded = take_request_reference(&mut reference_json, &mut inline, Some(&expected))
            .unwrap()
            .unwrap();

        assert_eq!(loaded, value);
        assert!(inline.is_none());
    }

    #[test]
    fn reference_loader_rejects_raw_and_inline_values_over_the_byte_cap() {
        let too_large_raw = format!("\"{}\"", "x".repeat(MAX_REFERENCE_JSON_BYTES));
        let mut raw = Some(too_large_raw);
        let mut inline = Some(json!({"unused":true}));
        let error = take_request_reference(&mut raw, &mut inline, Some("unused")).unwrap_err();
        assert!(error.to_string().contains("REFERENCE_TOO_LARGE"));
        assert!(raw.is_none());
        assert!(inline.is_none());

        let mut raw = None;
        let mut inline = Some(json!({"value":"x".repeat(MAX_REFERENCE_JSON_BYTES)}));
        let error = take_request_reference(&mut raw, &mut inline, Some("unused")).unwrap_err();
        assert!(error.to_string().contains("REFERENCE_TOO_LARGE"));
        assert!(inline.is_none());
    }

    fn cloudwatch_config() -> Value {
        json!({"platform_capture":{"mode":"cloudwatch_only",
            "external_extension":"NOT_DEPLOYED",
            "raw_telemetry_api_events":"NOT_INSTRUMENTED_BY_PROFILE",
            "cloudwatch_report_required":true,"worker_full_trace_required":true}})
    }

    #[test]
    fn upload_journal_availability_does_not_invent_missing_evidence() {
        assert_eq!(upload_journal_status(true, Some(3)), "ARCHIVED");
        assert_eq!(
            upload_journal_status(false, Some(3)),
            "MISSING_AFTER_UPLOAD_ATTEMPT"
        );
        assert_eq!(
            upload_journal_status(false, Some(0)),
            "NOT_CREATED_BY_RECORDER"
        );
        assert_eq!(
            upload_journal_status(false, None),
            "UPLOAD_RECORD_INDEX_UNAVAILABLE"
        );
    }

    #[test]
    fn cloudwatch_profile_requires_explicit_null_and_absent_or_empty_build() {
        let config = cloudwatch_config();
        for actual in [None, Some("")] {
            let profile =
                checked_platform_capture(&config, &json!({"telemetry":null}), actual).unwrap();
            assert_eq!(profile, config["platform_capture"]);
            for expected in [
                json!({}),
                json!({"telemetry":""}),
                json!({"telemetry":"a".repeat(64)}),
                json!({"telemetry":false}),
            ] {
                assert!(checked_platform_capture(&config, &expected, actual).is_err());
            }
        }
        assert!(checked_platform_capture(
            &config,
            &json!({"telemetry":null}),
            Some(&"a".repeat(64))
        )
        .is_err());
        assert!(checked_platform_capture(&config, &json!({"telemetry":null}), Some(" ")).is_err());
    }

    #[test]
    fn full_profile_still_requires_matching_sha_and_rejects_null_or_missing() {
        let expected = "a".repeat(64);
        let mismatched = "b".repeat(64);
        for config in [
            json!({}),
            json!({"platform_capture":{"mode":"telemetry_api",
                "external_extension":"REQUIRED_EXTERNAL_PROCESS",
                "external_extension_semantics":"REQUIREMENT_ONLY_ACTUAL_DEPLOYMENT_PROVEN_BY_DEPLOYMENT_AND_READINESS_RECEIPTS",
                "raw_telemetry_api_events":"REQUIRED"}}),
        ] {
            assert!(checked_platform_capture(
                &config,
                &json!({"telemetry":expected}),
                Some(&expected)
            )
            .is_ok());
            for actual in [None, Some(""), Some(mismatched.as_str())] {
                assert!(
                    checked_platform_capture(&config, &json!({"telemetry":expected}), actual)
                        .is_err()
                );
            }
            for identity in [
                json!({}),
                json!({"telemetry":null}),
                json!({"telemetry":""}),
            ] {
                assert!(checked_platform_capture(&config, &identity, Some(&expected)).is_err());
            }
            assert!(checked_platform_capture(
                &config,
                &json!({"telemetry":"not-a-sha"}),
                Some("not-a-sha")
            )
            .is_err());
        }
    }

    #[test]
    fn external_profile_requires_requirement_marker_and_receipt_semantics() {
        let expected = "a".repeat(64);
        for (external_extension, semantics) in [
            ("NOT_DEPLOYED", "REQUIREMENT_ONLY_ACTUAL_DEPLOYMENT_PROVEN_BY_DEPLOYMENT_AND_READINESS_RECEIPTS"),
            ("REQUIRED_EXTERNAL_PROCESS", "ACTUALLY_DEPLOYED"),
        ] {
            let config = json!({"platform_capture":{
                "mode":"telemetry_api",
                "external_extension":external_extension,
                "external_extension_semantics":semantics,
                "raw_telemetry_api_events":"REQUIRED"
            }});
            assert!(checked_platform_capture(
                &config,
                &json!({"telemetry":expected}),
                Some(&expected)
            )
            .is_err());
        }
    }

    #[test]
    fn malformed_profiles_fail_closed_and_compiled_profile_is_explicit() {
        for profile in [
            Value::Null,
            json!({}),
            json!({"mode":"unknown"}),
            json!({"mode":"cloudwatch_only"}),
            json!({"mode":"cloudwatch_only","external_extension":"DEPLOYED",
                "raw_telemetry_api_events":"NOT_INSTRUMENTED_BY_PROFILE"}),
        ] {
            assert!(checked_platform_capture(
                &json!({"platform_capture":profile}),
                &json!({"telemetry":null}),
                None
            )
            .is_err());
        }
        let frozen: Value =
            serde_json::from_str(include_str!("../../config/campaign.json")).unwrap();
        let expected = "a".repeat(64);
        let identity = if frozen["platform_capture"]["mode"] == "cloudwatch_only" {
            json!({"telemetry":null})
        } else {
            json!({"telemetry":expected,"build":expected})
        };
        let actual = if frozen["platform_capture"]["mode"] == "cloudwatch_only" {
            ""
        } else {
            &expected
        };
        let profile = checked_platform_capture(&frozen, &identity, Some(actual)).unwrap();
        assert_eq!(profile, frozen["platform_capture"]);
        assert_eq!(profile["worker_full_trace_required"], true);
        assert_eq!(
            profile["external_extension"],
            if profile["mode"] == "cloudwatch_only" {
                "NOT_DEPLOYED"
            } else if profile["mode"] == "telemetry_api_internal" {
                "NOT_DEPLOYED"
            } else {
                "REQUIRED_EXTERNAL_PROCESS"
            }
        );
        assert_eq!(
            profile["raw_telemetry_api_events"],
            if profile["mode"] == "cloudwatch_only" {
                "NOT_INSTRUMENTED_BY_PROFILE"
            } else {
                "REQUIRED"
            }
        );
    }

    #[test]
    fn output_fixture_interface_real_six_positive_requests_deserialize_and_preflight() {
        let cases: serde_json::Value = serde_json::from_str(include_str!("../../config/w-output-interface-regression-cases-v1.json")).unwrap();
        for value in cases["positive_requests"].as_array().unwrap() {
            let request: super::Request = serde_json::from_value(value.clone()).unwrap();
            assert!(request.output_fixture.is_some());
            assert!(request.inputs.is_empty());
            super::validate_archived_output_descriptor(&request, true).unwrap();
        }
    }
    #[test]
    fn output_fixture_interface_four_real_descriptor_mutations_refuse() {
        let cases: serde_json::Value = serde_json::from_str(include_str!("../../config/w-output-interface-regression-cases-v1.json")).unwrap();
        for name in ["bad_bytes", "bad_rows", "bad_schema", "bad_digest"] {
            let mut value = cases["positive_requests"][0].clone();
            match name {
                "bad_bytes" => value["output_fixture"]["bytes"] = (value["output_fixture"]["bytes"].as_u64().unwrap() + 1).into(),
                "bad_rows" => value["output_fixture"]["row_count"] = (value["output_fixture"]["row_count"].as_u64().unwrap() + 1).into(),
                "bad_schema" => value["output_fixture"]["schema"][0]["name"] = "tampered".into(),
                "bad_digest" => value["output_fixture"]["logical_digest"]["ordered_sha256"] = "0".repeat(64).into(),
                _ => unreachable!(),
            }
            let request: super::Request = serde_json::from_value(value).unwrap();
            assert!(super::validate_archived_output_descriptor(&request, true).is_err(), "negative {name}");
        }
    }

}
