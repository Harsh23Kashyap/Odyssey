//! Granular v3 worker. Native metrics and trace spans retain their overlap semantics.
use anyhow::{bail, Context, Result};
use datafusion::{
    execution::runtime_env::RuntimeEnvBuilder,
    physical_plan::{collect, displayable, metrics::MetricValue, ExecutionPlan},
    prelude::*,
};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::{
    collections::{BTreeMap, HashMap, VecDeque},
    path::Path,
    sync::Arc,
    time::Instant,
};
pub mod input_verification;
pub use input_verification::{verify_declared_inputs, InputVerificationError};
pub mod auxiliary;
pub mod auxiliary_output;
pub mod memory;
pub mod resources;
#[cfg(feature = "lambda")]
pub mod s3;
pub mod telemetry_allocations;
pub const SCHEMA_VERSION: u32 = 3;
/// Bound the complete inline result representation before parsing it into a row tree.
/// The observation encoder has a 16 MiB limit, so reserve at most half of that for
/// query rows; oversized results remain visible as typed failures.
const MAX_RESULT_JSON_BYTES: usize = 8 * 1024 * 1024;
const MAX_RESULT_ROWS: usize = 50_000;

struct CappedResultWriter {
    bytes: Vec<u8>,
    cap: usize,
}

impl CappedResultWriter {
    fn new(cap: usize) -> Self {
        Self {
            bytes: Vec::new(),
            cap,
        }
    }

    fn into_inner(self) -> Vec<u8> {
        self.bytes
    }
}

struct CappedByteCounter {
    bytes: usize,
    cap: usize,
}

impl std::io::Write for CappedByteCounter {
    fn write(&mut self, bytes: &[u8]) -> std::io::Result<usize> {
        let next = self.bytes.saturating_add(bytes.len());
        if next > self.cap {
            return Err(std::io::Error::other(
                "RESULT_TOO_LARGE: normalized JSON byte cap exceeded",
            ));
        }
        self.bytes = next;
        Ok(bytes.len())
    }

    fn flush(&mut self) -> std::io::Result<()> {
        Ok(())
    }
}

impl std::io::Write for CappedResultWriter {
    fn write(&mut self, bytes: &[u8]) -> std::io::Result<usize> {
        if self.bytes.len().saturating_add(bytes.len()) > self.cap {
            return Err(std::io::Error::other(
                "RESULT_TOO_LARGE: inline JSON byte cap exceeded",
            ));
        }
        self.bytes
            .try_reserve_exact(bytes.len())
            .map_err(std::io::Error::other)?;
        self.bytes.extend_from_slice(bytes);
        Ok(bytes.len())
    }

    fn flush(&mut self) -> std::io::Result<()> {
        Ok(())
    }
}

fn canonical_rows_digest(rows: &[BTreeMap<String, Value>]) -> Result<String> {
    let mut hasher = Sha256::new();
    hasher.update(b"[");
    for (index, row) in rows.iter().enumerate() {
        if index > 0 {
            hasher.update(b",");
        }
        serde_json::to_writer(&mut hasher, row)?;
    }
    hasher.update(b"]");
    Ok(format!("{:x}", hasher.finalize()))
}

fn rows_into_json(rows: Vec<BTreeMap<String, Value>>) -> Value {
    Value::Array(
        rows.into_iter()
            .map(|row| Value::Object(row.into_iter().collect()))
            .collect(),
    )
}

/// Assemble telemetry fields under the worker allocation scope, then move the
/// workload-owned result tree into the observation without serializing it.
#[doc(hidden)]
pub fn assemble_execute_observation(
    spec: QuerySpec,
    query_success: bool,
    correctness_success: bool,
    stages: BTreeMap<String, u64>,
    snapshot: Value,
    nodes: Vec<Value>,
    result_digest: Value,
    result_rows: Value,
    error: Value,
) -> Value {
    let mut observation = telemetry_allocations::with_scope(|| {
        let mut object = serde_json::Map::new();
        object.insert("schema_version".into(), json!(3));
        object.insert("spec".into(), serde_json::to_value(spec).expect("QuerySpec serialization"));
        object.insert("query_success".into(), json!(query_success));
        object.insert("correctness_success".into(), json!(correctness_success));
        object.insert("stages_ns".into(), serde_json::to_value(stages).expect("stage serialization"));
        object.insert("feature_snapshots".into(), json!({"postplan":snapshot}));
        let nodes = Value::Array(nodes);
        object.insert("operator_metrics".into(), nodes.clone());
        object.insert("nodes".into(), nodes);
        object.insert("result_digest".into(), result_digest);
        object.insert("failure".into(), error);
        Value::Object(object)
    });
    telemetry_allocations::with_scope(|| {
        observation
            .as_object_mut()
            .expect("observation object")
            .insert("result_rows".into(), result_rows);
    });
    observation
}

fn materialize_result_batches(
    batches: &[datafusion::arrow::record_batch::RecordBatch],
    schema: &datafusion::arrow::datatypes::Schema,
) -> Result<Vec<BTreeMap<String, Value>>> {
    materialize_result_batches_with_limits(batches, schema, MAX_RESULT_JSON_BYTES, MAX_RESULT_ROWS)
}

fn materialize_result_batches_with_limits(
    batches: &[datafusion::arrow::record_batch::RecordBatch],
    schema: &datafusion::arrow::datatypes::Schema,
    max_bytes: usize,
    max_rows: usize,
) -> Result<Vec<BTreeMap<String, Value>>> {
    let mut rows = Vec::new();
    let mut encoded_bytes = 0usize;
    for batch in batches {
        if rows.len().saturating_add(batch.num_rows()) > max_rows {
            bail!("RESULT_TOO_LARGE: row cap exceeded ({max_rows})")
        }
        let remaining = max_bytes.saturating_sub(encoded_bytes);
        let writer = CappedResultWriter::new(remaining);
        let mut writer = arrow_json::ArrayWriter::new(writer);
        writer.write_batches(&[batch])?;
        writer.finish()?;
        let bytes = writer.into_inner().into_inner();
        let mut batch_rows: Vec<BTreeMap<String, Value>> = serde_json::from_slice(&bytes)?;
        // The parsed row maps replace this batch's JSON staging buffer. Drop
        // it before decimal normalization and final-size accounting so those
        // allocations do not overlap the encoded batch bytes.
        drop(bytes);
        for row in &mut batch_rows {
            for field in schema.fields() {
                let value = row.entry(field.name().clone()).or_insert(Value::Null);
                if matches!(
                    field.data_type(),
                    datafusion::arrow::datatypes::DataType::Decimal128(_, _)
                        | datafusion::arrow::datatypes::DataType::Decimal256(_, _)
                ) && !value.is_null()
                {
                    let decimal = value
                        .as_str()
                        .map(str::to_string)
                        .unwrap_or_else(|| value.to_string());
                    *value = json!({"decimal":decimal});
                }
            }
        }
        // Decimal normalization wraps strings in an object and can increase
        // the serialized size. Count the final wire representation, not only
        // Arrow JSON before normalization.
        let mut normalized = CappedByteCounter {
            bytes: 0,
            cap: max_bytes.saturating_sub(encoded_bytes),
        };
        serde_json::to_writer(&mut normalized, &batch_rows)
            .map_err(|error| anyhow::anyhow!("RESULT_TOO_LARGE: {error}"))?;
        encoded_bytes = encoded_bytes.saturating_add(normalized.bytes);
        rows.extend(batch_rows);
    }
    Ok(rows)
}

pub async fn traced<F: std::future::Future>(name: &'static str, future: F) -> F::Output {
    if let Some(context) = granular_trace::current() {
        context.instrument(name, future).await
    } else {
        future.await
    }
}
pub fn sha256(bytes: &[u8]) -> String {
    format!("{:x}", Sha256::digest(bytes))
}
pub const PLAN_CANONICALIZATION_VERSION: &str = "canonical-input-files-v2";
/// Normalize only complete input locations inside the pinned file-group display.
/// Object-store paths omit the leading slash. Expressions and byte ranges remain exact.
pub fn canonical_physical_plan(
    physical: &str,
    root: &Path,
    inputs: &[InputFile],
) -> Result<String> {
    let root_text = root.to_str().context("non UTF8 input root")?;
    if !root.is_absolute() || root_text.trim_end_matches('/').is_empty() {
        bail!("canonical plan requires an absolute, non-root input directory")
    }
    let mut replacements = Vec::new();
    for input in inputs {
        if input.table.is_empty()
            || !input
                .table
                .bytes()
                .all(|b| b.is_ascii_alphanumeric() || b == b'_')
        {
            bail!("canonical plan requires a simple table filename")
        }
        let path = root.join(format!("{}.parquet", input.table));
        let absolute = path.to_str().context("non UTF8 input file")?;
        if absolute.contains(['[', ']', '{', '}', ',', ':', '\n', '\r']) {
            bail!("ambiguous input location in physical-plan display")
        }
        let replacement = format!("<INPUT_ROOT>/{}.parquet", input.table);
        replacements.push((absolute.to_string(), replacement.clone()));
        replacements.push((absolute.trim_start_matches('/').to_string(), replacement));
    }
    replacements.sort_by(|a, b| b.0.len().cmp(&a.0.len()).then(a.0.cmp(&b.0)));
    let mut output = String::with_capacity(physical.len());
    for line in physical.split_inclusive('\n') {
        if !line
            .trim_start()
            .starts_with("DataSourceExec: file_groups={")
        {
            output.push_str(line);
            continue;
        }
        let start = line.find("file_groups={").unwrap() + "file_groups={".len();
        let end = start
            + line[start..]
                .find('}')
                .context("unterminated file-group display")?;
        let mut groups = line[start..end].to_string();
        for (location, replacement) in &replacements {
            let mut revised = String::with_capacity(groups.len());
            let mut copied = 0;
            for (offset, _) in groups.match_indices(location) {
                let before = &groups[..offset];
                let after = &groups[offset + location.len()..];
                let starts_file = before.ends_with('[') || before.ends_with(", ");
                let ends_file = after.starts_with([':', ']', ',']);
                if starts_file && ends_file {
                    revised.push_str(&groups[copied..offset]);
                    revised.push_str(replacement);
                    copied = offset + location.len();
                }
            }
            revised.push_str(&groups[copied..]);
            groups = revised;
        }
        output.push_str(&line[..start]);
        output.push_str(&groups);
        output.push_str(&line[end..]);
    }
    Ok(output)
}
pub fn elapsed(start: Instant) -> u64 {
    start.elapsed().as_nanos().min(u64::MAX as u128) as u64
}
/// Preserve concrete resource failures before the display string loses their type.
/// Engine reservation exhaustion is distinct from a process terminated by the OS.
pub fn execution_failure_category(error: &(dyn std::error::Error + 'static)) -> &'static str {
    use datafusion::common::DataFusionError;
    let mut current = Some(error);
    for _ in 0..256 {
        let Some(cause) = current else { break };
        let engine = cause.downcast_ref::<DataFusionError>().or_else(|| {
            cause
                .downcast_ref::<Arc<DataFusionError>>()
                .map(Arc::as_ref)
        });
        if matches!(engine, Some(DataFusionError::ResourcesExhausted(_))) {
            return "ENGINE_MEMORY_EXHAUSTED";
        }
        if let Some(io) = cause.downcast_ref::<std::io::Error>() {
            if io.kind() == std::io::ErrorKind::StorageFull || io.raw_os_error() == Some(28) {
                return "LOCAL_STORAGE_EXHAUSTED";
            }
        }
        current = cause.source();
    }
    "EXECUTION_ERROR"
}
pub fn sql_for(query: &str) -> Result<&'static str> {
    Ok(match query {
        "Q1" => include_str!("../config/sql/Q1.sql"),
        "Q3" => include_str!("../config/sql/Q3.sql"),
        "Q6" => include_str!("../config/sql/Q6.sql"),
        "Q9" => include_str!("../config/sql/Q9.sql"),
        "Q18" => include_str!("../config/sql/Q18.sql"),
        _ => bail!("unknown main query"),
    })
}
pub fn required_tables(query: &str) -> Result<&'static [&'static str]> {
    Ok(match query {
        "Q1" | "Q6" => &["lineitem"],
        "Q3" | "Q18" => &["customer", "orders", "lineitem"],
        "Q9" => &[
            "part", "supplier", "lineitem", "partsupp", "orders", "nation",
        ],
        _ => bail!("unknown main query"),
    })
}
#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct QuerySpec {
    pub query: String,
    pub scale_factor: u32,
    pub memory_mb: u32,
    pub target_partitions: usize,
}
impl QuerySpec {
    pub fn validate(&self) -> Result<()> {
        required_tables(&self.query)?;
        if ![1, 2, 5, 10].contains(&self.scale_factor)
            || ![1769, 3072, 6144, 10240].contains(&self.memory_mb)
            || ![1, 2].contains(&self.target_partitions)
        {
            bail!("unsupported configuration")
        };
        Ok(())
    }
}
#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct InputFile {
    pub table: String,
    pub size_bytes: u64,
    pub sha256: String,
    pub rows: u64,
    pub columns: usize,
    #[serde(default)]
    pub key: String,
    #[serde(default)]
    pub version_id: Option<String>,
}
pub fn input_identity(inputs: &[InputFile]) -> Result<String> {
    let mut v = inputs.to_vec();
    v.sort_by(|a, b| a.table.cmp(&b.table));
    Ok(sha256(&serde_json::to_vec(&v)?))
}
/// Validate the full declared subset against bytes compiled into this worker before any file path or network use.
pub fn validate_frozen_inputs(
    inputs: &[InputFile],
    expected: &[String],
    scale: u32,
    prefix: &str,
) -> Result<()> {
    let manifest: Value = serde_json::from_str(include_str!("../config/dataset-manifest.json"))?;
    if inputs.len() != expected.len() || inputs.is_empty() {
        bail!("INPUT_IDENTITY: required table count mismatch")
    }
    let mut seen = std::collections::BTreeSet::new();
    for input in inputs {
        if !expected.contains(&input.table)
            || !seen.insert(&input.table)
            || !input
                .table
                .bytes()
                .all(|b| b.is_ascii_alphanumeric() || b == b'_')
        {
            bail!("INPUT_IDENTITY: unexpected/duplicate/unsafe table")
        }
        let row = manifest["files"]
            .as_array()
            .context("frozen files")?
            .iter()
            .find(|row| row["table"] == input.table && row["scale_factor"] == scale)
            .context("INPUT_IDENTITY: frozen input absent")?;
        let expected_key = format!(
            "{}/{}",
            prefix,
            row["s3_key"].as_str().context("input key")?
        );
        if row["sha256"] != input.sha256
            || row["size_bytes"] != input.size_bytes
            || row["rows"] != input.rows
            || row["columns"] != input.columns
            || input.key != expected_key
            || row
                .get("version_id")
                .and_then(Value::as_str)
                .is_some_and(|v| Some(v) != input.version_id.as_deref())
        {
            bail!("INPUT_IDENTITY: manifest mismatch for {}", input.table)
        }
    }
    Ok(())
}
pub async fn verify_inputs(root: &Path, inputs: &[InputFile], query: &str) -> Result<Value> {
    let expected = telemetry_allocations::with_scope(|| {
        required_tables(query).map(|tables| tables.iter().map(|s| s.to_string()).collect::<Vec<_>>())
    })?;
    verify_declared_inputs(root, inputs, &expected).await
}
fn family(name: &str) -> &'static str {
    if name.contains("Join") {
        "join"
    } else if name.contains("Aggregate") {
        "aggregate"
    } else if name.contains("Sort") {
        "sort"
    } else if name.contains("Repartition") {
        "repartition"
    } else if name.contains("DataSource") || name.contains("Scan") {
        "scan"
    } else if name.contains("Filter") {
        "filter"
    } else if name.contains("Projection") {
        "projection"
    } else {
        "other"
    }
}
/// Native timestamps preserve absence and integer precision, and custom variants preserve display.
fn metric_value(value: &MetricValue) -> Value {
    let (variant, unit, v, availability) = match value {
        MetricValue::StartTimestamp(t) | MetricValue::EndTimestamp(t) => (
            if matches!(value, MetricValue::StartTimestamp(_)) {
                "StartTimestamp"
            } else {
                "EndTimestamp"
            },
            "unix_ns",
            t.value()
                .and_then(|v| v.timestamp_nanos_opt())
                .map(|v| json!(v.to_string()))
                .unwrap_or(Value::Null),
            if t.value().is_some() {
                "MEASURED"
            } else {
                "NOT_MEASURED"
            },
        ),
        MetricValue::ElapsedCompute(t) => (
            "ElapsedCompute",
            "ns",
            json!(t.value().to_string()),
            if t.value() == 0 {
                "NOT_MEASURED"
            } else {
                "MEASURED"
            },
        ),
        MetricValue::Time { time, .. } => (
            "Time",
            "ns",
            json!(time.value().to_string()),
            if time.value() == 0 {
                "NOT_MEASURED"
            } else {
                "MEASURED"
            },
        ),
        MetricValue::OutputRows(v) => (
            "OutputRows",
            "rows",
            json!(v.value().to_string()),
            "MEASURED",
        ),
        MetricValue::SpillCount(v) => (
            "SpillCount",
            "count",
            json!(v.value().to_string()),
            "MEASURED",
        ),
        MetricValue::SpilledBytes(v) => (
            "SpilledBytes",
            "bytes",
            json!(v.value().to_string()),
            "MEASURED",
        ),
        MetricValue::SpilledRows(v) => (
            "SpilledRows",
            "rows",
            json!(v.value().to_string()),
            "MEASURED",
        ),
        MetricValue::CurrentMemoryUsage(v) => (
            "CurrentMemoryUsage",
            "bytes",
            json!(v.value().to_string()),
            "MEASURED",
        ),
        MetricValue::Count { count, .. } => (
            "Count",
            "native_count",
            json!(count.value().to_string()),
            "MEASURED",
        ),
        MetricValue::Gauge { gauge, .. } => (
            "Gauge",
            "native_gauge",
            json!(gauge.value().to_string()),
            "MEASURED",
        ),
        MetricValue::Custom { value, .. } => (
            "Custom",
            "UNDECLARED",
            json!({"display":value.to_string(),"as_usize":value.as_usize().to_string()}),
            "MEASURED",
        ),
    };
    // Pinned native Time reserves zero for an unrecorded timer; preserve raw evidence
    // while preventing downstream models from treating absent time as a zero target.
    let native_value = v.clone();
    let v = if availability == "MEASURED" {
        v
    } else {
        Value::Null
    };
    json!({"native_name":value.name(),"name":value.name(),"variant":variant,"unit":unit,"value":v,"native_value":native_value,"availability":availability,"display":value.to_string(),"semantics":if unit=="ns"{"overlapping_elapsed_work"}else{"native"}})
}
pub fn snapshot_plan(plan: &Arc<dyn ExecutionPlan>) -> Vec<Value> {
    let _telemetry_allocations = telemetry_allocations::AllocationScope::enter();
    fn walk(
        plan: &Arc<dyn ExecutionPlan>,
        parent: Option<usize>,
        seen: &mut HashMap<usize, usize>,
        out: &mut Vec<Value>,
    ) {
        let ptr = Arc::as_ptr(plan) as *const () as usize;
        if let Some(id) = seen.get(&ptr).copied() {
            if let Some(p) = parent {
                out[id]["parent_ids"].as_array_mut().unwrap().push(json!(p));
            }
            return;
        }
        let id = out.len();
        seen.insert(ptr, id);
        let mut metrics = vec![];
        if let Some(set) = plan.metrics() {
            for metric in set.iter() {
                let mut record = metric_value(metric.value());
                record["partition_id"] = json!(metric.partition());
                record["labels"] = json!(metric
                    .labels()
                    .iter()
                    .map(|l| json!({"name":l.name(),"value":l.value()}))
                    .collect::<Vec<_>>());
                metrics.push(record);
            }
        }
        let stats=plan.partition_statistics(None).ok().map(|s|json!({"num_rows":format!("{:?}",s.num_rows),"total_byte_size":format!("{:?}",s.total_byte_size),"columns":format!("{:?}",s.column_statistics)}));
        out.push(json!({"node_id":id,"parent_ids":parent.into_iter().collect::<Vec<_>>(),"name":plan.name(),"family":family(plan.name()),"partition_count":plan.properties().output_partitioning().partition_count(),"properties":format!("{:?}",plan.properties()),"schema":format!("{:?}",plan.schema()),"estimates":stats,"metrics":metrics,"static_features":{"partition_count":plan.properties().output_partitioning().partition_count(),"estimated_rows":plan.partition_statistics(None).ok().and_then(|s|s.num_rows.get_value().copied()),"estimated_bytes":plan.partition_statistics(None).ok().and_then(|s|s.total_byte_size.get_value().copied())},"static_feature_availability":"WORKER_PRECOLLECTION","target_status":"NATIVE_OVERLAPPING_METRICS_REQUIRE_DECLARED_MAPPING"}));
        for child in plan.children() {
            walk(child, Some(id), seen, out)
        }
    }
    let mut out = vec![];
    walk(plan, None, &mut HashMap::new(), &mut out);
    out
}
fn decimal_canonical(s: &str) -> Option<String> {
    let negative = s.starts_with('-');
    let s = s.trim_start_matches(['-', '+']);
    let (mantissa, exponent) = s
        .split_once(['e', 'E'])
        .map(|(m, e)| Some((m, e.parse::<i32>().ok()?)))
        .unwrap_or(Some((s, 0)))?;
    let (whole, fraction) = mantissa.split_once('.').unwrap_or((mantissa, ""));
    if !whole
        .bytes()
        .chain(fraction.bytes())
        .all(|c| c.is_ascii_digit())
    {
        return None;
    }
    let mut digits = format!("{whole}{fraction}");
    let mut scale = fraction.len() as i32 - exponent;
    while digits.ends_with('0') {
        digits.pop();
        scale -= 1
    }
    let digits = digits.trim_start_matches('0');
    if digits.is_empty() {
        return Some("0".into());
    }
    Some(format!(
        "{}{}e{}",
        if negative { "-" } else { "" },
        digits,
        -scale
    ))
}
pub fn compare_number(a: &Value, b: &Value) -> bool {
    if let Some(decimal) = a.get("decimal").and_then(Value::as_str) {
        if let Value::Number(expected) = b {
            if expected.is_i64() || expected.is_u64() {
                return decimal_canonical(decimal) == decimal_canonical(&expected.to_string());
            }
            return decimal
                .parse::<f64>()
                .ok()
                .zip(expected.as_f64())
                .is_some_and(|(a, b)| {
                    a.is_finite() && b.is_finite() && (a - b).abs() <= 1e-6 + 1e-8 * b.abs()
                });
        }
    }
    if let Some(expected) = b.get("decimal").and_then(Value::as_str) {
        let actual = match a {
            Value::String(v) => Some(v.clone()),
            Value::Number(v) => Some(v.to_string()),
            Value::Object(v) => v.get("decimal").and_then(Value::as_str).map(str::to_string),
            _ => None,
        };
        return actual
            .and_then(|s| decimal_canonical(&s))
            .is_some_and(|s| Some(s) == decimal_canonical(expected));
    }

    match (a, b) {
        (Value::Number(x), Value::Number(y)) => {
            if y.is_i64() || y.is_u64() {
                return decimal_canonical(&x.to_string()) == decimal_canonical(&y.to_string());
            }
            match (x.as_f64(), y.as_f64()) {
                (Some(x), Some(y)) => {
                    x.is_finite() && y.is_finite() && (x - y).abs() <= 1e-6 + 1e-8 * y.abs()
                }
                _ => false,
            }
        }
        _ => a == b,
    }
}
fn same_row_json(a: &BTreeMap<String, Value>, b: &Value) -> bool {
    let Some(object) = b.as_object() else {
        return false;
    };
    a.len() == object.len()
        && a.iter().all(|(key, value)| {
            object
                .get(key)
                .is_some_and(|expected| compare_number(value, expected))
        })
}
fn match_rows(actual: &[BTreeMap<String, Value>], expected: &[Value], subset: bool) -> bool {
    if actual.len() > expected.len() || (!subset && actual.len() != expected.len()) {
        return false;
    }
    let mut assigned = vec![None; expected.len()];
    let mut seen_left = vec![0usize; actual.len()];
    let mut seen_right = vec![0usize; expected.len()];
    let mut parent_left = vec![None; actual.len()];
    let mut parent_right = vec![None; expected.len()];
    let mut queue = VecDeque::with_capacity(actual.len());
    let mut generation = 0usize;

    for root in 0..actual.len() {
        generation = generation.wrapping_add(1);
        if generation == 0 {
            seen_left.fill(0);
            seen_right.fill(0);
            generation = 1;
        }
        queue.clear();
        queue.push_back(root);
        seen_left[root] = generation;
        parent_left[root] = None;
        let mut free_right = None;

        'search: while let Some(left) = queue.pop_front() {
            for right in 0..expected.len() {
                if seen_right[right] == generation
                    || !same_row_json(&actual[left], &expected[right])
                {
                    continue;
                }
                seen_right[right] = generation;
                parent_right[right] = Some(left);
                if let Some(matched_left) = assigned[right] {
                    if seen_left[matched_left] != generation {
                        seen_left[matched_left] = generation;
                        parent_left[matched_left] = Some(right);
                        queue.push_back(matched_left);
                    }
                } else {
                    free_right = Some(right);
                    break 'search;
                }
            }
        }

        let Some(mut right) = free_right else {
            return false;
        };
        loop {
            let left = parent_right[right].expect("augmenting path has a parent");
            let previously_matched = parent_left[left];
            assigned[right] = Some(left);
            if let Some(previous_right) = previously_matched {
                right = previous_right;
            } else {
                break;
            }
        }
    }
    true
}
pub fn validate_rows(rows: &[BTreeMap<String, Value>], reference: &Value) -> Result<()> {
    let expected = reference["rows"]
        .as_array()
        .context("reference rows must be an array")?;
    if rows.len() != expected.len() {
        bail!("reference row count mismatch")
    }
    if let Some(groups) = reference["tie_groups"].as_array().filter(|g| !g.is_empty()) {
        let mut covered = 0;
        for group in groups {
            let start = group["start"].as_u64().context("tie-group start")? as usize;
            let count = group["required_count"].as_u64().context("tie-group size")? as usize;
            if start != covered || start + count > rows.len() {
                bail!("invalid tie partition")
            };
            let oracle = group["rows"]
                .as_array()
                .context("reference tie-group rows must be an array")?;
            if !match_rows(
                &rows[start..start + count],
                &oracle,
                group["boundary_tie"] == true,
            ) {
                bail!("reference tie group mismatch at {start}")
            };
            covered += count
        }
        if covered != rows.len() {
            bail!("tie groups do not cover result")
        };
        return Ok(());
    }
    let policy = &reference["order_policy"];
    let unordered = policy["kind"] == "unordered"
        || policy["kind"] == "unordered_multiset"
        || policy["mode"] == "unordered";
    if unordered {
        if !match_rows(rows, &expected, false) {
            bail!("unordered reference value/multiplicity mismatch")
        };
        return Ok(());
    }
    let keys: Vec<String> = policy["keys"]
        .as_array()
        .map(|v| {
            v.iter()
                .filter_map(|k| {
                    k.as_str().map(str::to_string).or_else(|| {
                        k.get(0)
                            .and_then(Value::as_str)
                            .or_else(|| k.get("column").and_then(Value::as_str))
                            .map(str::to_string)
                    })
                })
                .collect()
        })
        .unwrap_or_default();
    let mut i = 0;
    while i < rows.len() {
        let mut end = i + 1;
        if !keys.is_empty() {
            while end < expected.len()
                && keys
                    .iter()
                    .all(|k| expected[i].get(k) == expected[end].get(k))
            {
                end += 1
            }
        }
        if !match_rows(&rows[i..end], &expected[i..end], false) {
            bail!("ordered reference mismatch at {i}")
        };
        i = end
    }
    Ok(())
}

pub struct Prepared {
    pub spec: QuerySpec,
    pub ctx: SessionContext,
    pub plan: Arc<dyn ExecutionPlan>,
    pub snapshot: Value,
    pub stages: BTreeMap<String, u64>,
}
pub async fn prepare(
    spec: QuerySpec,
    root: &Path,
    spill: &Path,
    inputs: &[InputFile],
) -> Result<Prepared> {
    spec.validate()?;
    let sql = sql_for(&spec.query)?;
    let mut stages = telemetry_allocations::with_scope(BTreeMap::new);
    let t = Instant::now();
    let pool_bytes = spec.memory_mb as usize * 1024 * 1024 * 7 / 10;
    std::fs::create_dir_all(spill)?;
    let runtime = Arc::new(
        RuntimeEnvBuilder::new()
            .with_memory_pool(Arc::new(crate::memory::TracingMemoryPool::greedy(
                pool_bytes,
            )))
            .with_temp_file_path(spill.to_path_buf())
            .build()?,
    );
    let ctx = SessionContext::new_with_config_rt(
        SessionConfig::new()
            .with_target_partitions(spec.target_partitions)
            .with_information_schema(false),
        runtime,
    );
    telemetry_allocations::with_scope(|| {
        stages.insert("runtime_setup_ns".into(), elapsed(t));
    });
    resources::boundary("runtime_setup_end");
    let t = Instant::now();
    for table in required_tables(&spec.query)? {
        traced(
            "registration.table",
            ctx.register_parquet(
                *table,
                root.join(format!("{table}.parquet"))
                    .to_str()
                    .context("non UTF8 input path")?,
                ParquetReadOptions::default(),
            ),
        )
        .await?;
    }
    telemetry_allocations::with_scope(|| {
        stages.insert("table_register_ns".into(), elapsed(t));
    });
    resources::boundary("registration_end");
    let t = Instant::now();
    let df = traced("planning.sql_to_logical", ctx.sql(sql)).await?;
    let logical =
        telemetry_allocations::with_scope(|| df.logical_plan().display_indent_schema().to_string());
    let plan = traced("planning.logical_to_physical", df.create_physical_plan()).await?;
    // No further awaits: only the diagnostic representation and feature
    // snapshot are scoped, not the query plan's construction or execution.
    let _telemetry_allocations = telemetry_allocations::AllocationScope::enter();
    stages.insert("planning_ns".into(), elapsed(t));
    resources::boundary("planning_end");
    let t = Instant::now();
    let nodes = snapshot_plan(&plan);
    let physical = displayable(plan.as_ref()).indent(true).to_string();
    let canonical = canonical_physical_plan(&physical, root, inputs)?;
    let inputid = input_identity(inputs)?;
    let mut features = json!({"input_bytes":inputs.iter().map(|f|f.size_bytes).sum::<u64>(),"input_rows":inputs.iter().map(|f|f.rows).sum::<u64>(),"object_count":inputs.len(),"memory_mb":spec.memory_mb,"target_partitions":spec.target_partitions});
    for (f, key) in [
        ("scan", "scans"),
        ("join", "joins"),
        ("aggregate", "aggregates"),
        ("sort", "sorts"),
        ("repartition", "repartitions"),
    ] {
        features[key] = json!(nodes.iter().filter(|n| n["family"] == f).count())
    }
    let mut used = 0usize;
    let mut total = 0usize;
    fn projection_count(p: &Arc<dyn ExecutionPlan>, used: &mut usize, total: &mut usize) {
        if let Some(scan) = p
            .as_any()
            .downcast_ref::<datafusion::datasource::source::DataSourceExec>()
        {
            if let Some((cfg, _)) = scan
                .downcast_to_file_source::<datafusion::datasource::physical_plan::ParquetSource>()
            {
                let n = cfg.file_schema.fields().len();
                *total += n;
                *used += cfg
                    .projection
                    .as_ref()
                    .map_or(n, |c| c.iter().filter(|i| **i < n).count());
            }
        }
        for c in p.children() {
            projection_count(c, used, total)
        }
    }
    projection_count(&plan, &mut used, &mut total);
    features["projected_column_fraction"] = if total > 0 {
        json!(used as f64 / total as f64)
    } else {
        Value::Null
    };
    let snapshot = json!({"schema_version":3,"availability":"WORKER_PRECOLLECTION","values":features,"sql_sha256":sha256(sql.as_bytes()),"input_identity":inputid,"physical_plan":physical,"plan_sha256":sha256(canonical.as_bytes()),"plan_fingerprint":{"version":PLAN_CANONICALIZATION_VERSION,"sha256":sha256(canonical.as_bytes())},"canonical_physical_plan":canonical,"canonicalization_version":PLAN_CANONICALIZATION_VERSION,"logical_plan":logical,"nodes":nodes,"spec":spec,"pool_bytes":pool_bytes,"prediction":null,"prediction_status":"CAPTURE_ONLY"});
    stages.insert("feature_snapshot_ns".into(), elapsed(t));
    Ok(Prepared {
        spec,
        ctx,
        plan,
        snapshot,
        stages,
    })
}
pub async fn execute(
    prepared: Prepared,
    reference: Option<&Value>,
    trace: &granular_trace::TraceContext,
) -> Value {
    let Prepared {
        spec,
        ctx,
        plan,
        snapshot,
        mut stages,
    } = prepared;
    telemetry_allocations::with_scope(|| {
        datafusion::physical_plan::granular_instrumentation::register_plan(trace, plan.as_ref());
    });
    let t = Instant::now();
    let result = collect(plan.clone(), ctx.task_ctx()).await;
    // Keep the collected Arrow batches and all result materialization,
    // validation, and compatibility JSON rows on the workload allocator.
    telemetry_allocations::with_scope(|| {
        stages.insert("query_collect_ns".into(), elapsed(t));
    });
    resources::boundary("query_collection_end");
    let mut query_success = false;
    let mut correctness_success = false;
    let mut error = Value::Null;
    let mut result_digest = Value::Null;
    let mut result_rows = Value::Null;
    match result {
        Ok(batches) => {
            query_success = true;
            let t = Instant::now();
            let materialized: Result<Vec<BTreeMap<String, Value>>> = (|| {
                let _s = granular_trace::span("result.materialize");
                materialize_result_batches(&batches, plan.schema().as_ref())
            })();
            telemetry_allocations::with_scope(|| {
                stages.insert("result_materialize_ns".into(), elapsed(t));
            });
            match materialized {
                Ok(rows) => {
                    let t = Instant::now();
                    result_digest = telemetry_allocations::with_scope(|| {
                        json!(canonical_rows_digest(&rows).unwrap())
                    });
                    if let Some(reference) = reference {
                        match validate_rows(&rows, reference) {
                            Ok(()) => correctness_success = true,
                            Err(e) => {
                                error = telemetry_allocations::with_scope(|| {
                                    json!({"category":"CORRECTNESS_MISMATCH","message":e.to_string()})
                                })
                            }
                        }
                    } else {
                        error = telemetry_allocations::with_scope(|| {
                            json!({"category":"MISSING_REFERENCE"})
                        })
                    };
                    telemetry_allocations::with_scope(|| {
                        stages.insert("result_validate_ns".into(), elapsed(t));
                    });
                    // Validation and hashing are complete. Move the owned row
                    // keys and values into the compatibility JSON result tree
                    // rather than serializing and cloning the whole dataset.
                    result_rows = rows_into_json(rows);
                }
                Err(e) => {
                    error = telemetry_allocations::with_scope(|| {
                        let message = e.to_string();
                        let category = if message.contains("RESULT_TOO_LARGE") {
                            "RESULT_TOO_LARGE"
                        } else {
                            "RESULT_SERIALIZATION"
                        };
                        json!({"category":category,"message":message})
                    });
                }
            }
        }
        Err(e) => {
            error = telemetry_allocations::with_scope(|| {
                json!({"category":execution_failure_category(&e),"message":e.to_string()})
            });
        }
    }
    // collect has torn down the stream; keep the plan alive to harvest finalized native metrics.
    let t = Instant::now();
    let nodes = snapshot_plan(&plan);
    telemetry_allocations::with_scope(|| {
        stages.insert("metric_harvest_ns".into(), elapsed(t));
    });
    assemble_execute_observation(
        spec,
        query_success,
        correctness_success,
        stages,
        snapshot,
        nodes,
        result_digest,
        result_rows,
        error,
    )
}
#[cfg(test)]
mod tests {
    use super::*;
    use datafusion::arrow::{
        array::StringArray,
        datatypes::{DataType, Field, Schema},
        record_batch::RecordBatch,
    };

    fn result_batch(values: Vec<&str>) -> (RecordBatch, Arc<Schema>) {
        let schema = Arc::new(Schema::new(vec![Field::new(
            "value",
            DataType::Utf8,
            false,
        )]));
        let array = Arc::new(StringArray::from(values));
        (
            RecordBatch::try_new(schema.clone(), vec![array]).unwrap(),
            schema,
        )
    }

    #[test]
    fn incremental_result_digest_matches_previous_canonical_serialization() {
        let (batch, schema) = result_batch(vec!["first", "second"]);
        let rows =
            materialize_result_batches_with_limits(&[batch], schema.as_ref(), 1024, 10).unwrap();
        let previous = sha256(&serde_json::to_vec(&rows).unwrap());
        assert_eq!(canonical_rows_digest(&rows).unwrap(), previous);
    }

    #[test]
    fn compatibility_result_json_moves_rows_without_changing_values_or_order() {
        let rows = vec![
            BTreeMap::from([("a".into(), json!(1)), ("z".into(), json!("first"))]),
            BTreeMap::from([("a".into(), Value::Null), ("z".into(), json!("second"))]),
        ];
        let encoded = rows_into_json(rows);
        assert_eq!(
            encoded,
            json!([
                {"a":1,"z":"first"},
                {"a":null,"z":"second"}
            ])
        );
    }

    #[test]
    fn cross_batch_order_is_preserved_and_unordered_validation_matches_multiset() {
        let (first, schema) = result_batch(vec!["first"]);
        let (second, _) = result_batch(vec!["second", "first"]);
        let rows =
            materialize_result_batches_with_limits(&[first, second], schema.as_ref(), 1024, 10)
                .unwrap();
        assert_eq!(
            rows.iter()
                .map(|row| row["value"].as_str().unwrap())
                .collect::<Vec<_>>(),
            vec!["first", "second", "first"]
        );
        let reference = json!({
            "order_policy":{"kind":"unordered"},
            "rows":[{"value":"first"},{"value":"first"},{"value":"second"}]
        });
        assert!(validate_rows(&rows, &reference).is_ok());
    }

    #[test]
    fn result_materialization_fails_closed_when_byte_cap_is_exceeded() {
        let (batch, schema) = result_batch(vec!["a long enough value to exceed the cap"]);
        let error =
            materialize_result_batches_with_limits(&[batch], schema.as_ref(), 8, 10).unwrap_err();
        assert!(error.to_string().contains("RESULT_TOO_LARGE"));
    }

    #[test]
    fn result_materialization_fails_closed_when_row_cap_is_exceeded() {
        let (batch, schema) = result_batch(vec!["one", "two"]);
        let error =
            materialize_result_batches_with_limits(&[batch], schema.as_ref(), 1, 1).unwrap_err();
        assert!(error.to_string().contains("row cap exceeded"));
    }

    #[test]
    fn normalized_decimal_representation_is_included_in_byte_limit() {
        use datafusion::arrow::array::Decimal128Array;

        let values = Decimal128Array::from(vec![123i128])
            .with_precision_and_scale(10, 2)
            .unwrap();
        let schema = Arc::new(Schema::new(vec![Field::new(
            "amount",
            DataType::Decimal128(10, 2),
            false,
        )]));
        let batch = RecordBatch::try_new(schema.clone(), vec![Arc::new(values)]).unwrap();
        let error =
            materialize_result_batches_with_limits(&[batch], schema.as_ref(), 20, 10).unwrap_err();
        assert!(error.to_string().contains("RESULT_TOO_LARGE"));
    }

    #[test]
    fn typed_resource_errors_survive_execution_wrappers() {
        use datafusion::common::DataFusionError;
        let exhausted =
            DataFusionError::ResourcesExhausted("reservation denied".into()).context("collect");
        assert_eq!(
            execution_failure_category(&exhausted),
            "ENGINE_MEMORY_EXHAUSTED"
        );
        let shared = DataFusionError::Shared(Arc::new(exhausted));
        assert_eq!(
            execution_failure_category(&shared),
            "ENGINE_MEMORY_EXHAUSTED"
        );
        let full = DataFusionError::IoError(std::io::Error::from_raw_os_error(28)).context("spill");
        assert_eq!(execution_failure_category(&full), "LOCAL_STORAGE_EXHAUSTED");
        let other =
            DataFusionError::Execution("Resources exhausted is text, not a typed cause".into());
        assert_eq!(execution_failure_category(&other), "EXECUTION_ERROR");
    }
    #[test]
    fn numeric_contract() {
        assert!(compare_number(&json!(1.000001009), &json!(1.0)));
        assert!(!compare_number(&json!(1.00000102), &json!(1.0)));
        assert!(!compare_number(&json!(1), &json!(2)));
        assert!(!compare_number(&json!("1"), &json!(1)));
        assert!(!compare_number(&json!(1000000001.0), &json!(1000000000)));
        assert!(compare_number(&json!(1000000000.0), &json!(1000000000)));
        assert!(!compare_number(
            &json!(9007199254740992.0),
            &json!(9007199254740993u64)
        ));
    }
    #[test]
    fn ties_preserve_multiplicity() {
        let rows = vec![
            BTreeMap::from([("k".into(), json!(1)), ("v".into(), json!(2))]),
            BTreeMap::from([("k".into(), json!(1)), ("v".into(), json!(3))]),
        ];
        let reference = json!({"order_policy":{"keys":["k"]},"rows":[{"k":1,"v":3},{"k":1,"v":2}]});
        assert!(validate_rows(&rows, &reference).is_ok());
    }
    #[test]
    fn unordered_tolerant_matching_finds_augmenting_assignment_without_edge_matrix() {
        let actual = vec![
            BTreeMap::from([("x".into(), json!(0.00000075))]),
            BTreeMap::from([("x".into(), json!(-0.0000009))]),
        ];
        let reference = json!({
            "order_policy":{"kind":"unordered"},
            "rows":[{"x":0.0},{"x":0.0000015}]
        });
        assert!(validate_rows(&actual, &reference).is_ok());
    }
}

#[cfg(test)]
mod input_contract_tests {
    use super::*;
    fn plan_input() -> Vec<InputFile> {
        vec![InputFile {
            table: "lineitem".into(),
            size_bytes: 100,
            sha256: String::new(),
            rows: 1,
            columns: 1,
            key: String::new(),
            version_id: None,
        }]
    }
    #[test]
    fn canonical_input_locations_match_across_hosts_and_keep_ranges() {
        let inputs = plan_input();
        let local = "DataSourceExec: file_groups={2 groups: [[Users/me/data/lineitem.parquet:0..50], [Users/me/data/lineitem.parquet:50..100]]}, projection=[x]\n";
        let absolute = local.replace("Users/me/data/", "/Users/me/data/");
        let cloud = local.replace("Users/me/data/", "tmp/attempt/input/");
        let expected = local.replace("Users/me/data/", "<INPUT_ROOT>/");
        assert_eq!(
            canonical_physical_plan(local, Path::new("/Users/me/data"), &inputs).unwrap(),
            expected
        );
        assert_eq!(
            canonical_physical_plan(&absolute, Path::new("/Users/me/data"), &inputs).unwrap(),
            expected
        );
        assert_eq!(
            canonical_physical_plan(&cloud, Path::new("/tmp/attempt/input"), &inputs).unwrap(),
            expected
        );
        assert_ne!(
            canonical_physical_plan(
                &cloud.replace("50..100", "51..100"),
                Path::new("/tmp/attempt/input"),
                &inputs
            )
            .unwrap(),
            expected
        );
    }
    #[test]
    fn canonical_input_locations_do_not_rewrite_expressions_or_siblings() {
        let physical = "ProjectionExec: expr=[Utf8(\"tmp/input/lineitem.parquet\")]\n  DataSourceExec: file_groups={1 group: [[tmp/input/lineitem.parquet:0..100, tmp/input-extra/lineitem.parquet:0..100, tmp/input/lineitem.parquet.backup]]}, predicate=x = Utf8(\"tmp/input/lineitem.parquet\")\nOtherExec: spill=tmp/input/file\n";
        let canonical =
            canonical_physical_plan(physical, Path::new("/tmp/input"), &plan_input()).unwrap();
        assert_eq!(
            canonical,
            physical.replacen(
                "[[tmp/input/lineitem.parquet:",
                "[[<INPUT_ROOT>/lineitem.parquet:",
                1
            )
        );
    }
    #[test]
    fn canonical_input_locations_reject_ambiguous_display_paths() {
        let inputs = plan_input();
        for root in [
            "/",
            "relative/path",
            "/tmp/input,ambiguous",
            "/tmp/input[ambiguous",
        ] {
            assert!(canonical_physical_plan("", Path::new(root), &inputs).is_err());
        }
    }
    #[test]
    fn frozen_manifest_rejects_path_substitution_and_content_drift() {
        let manifest: Value =
            serde_json::from_str(include_str!("../config/dataset-manifest.json")).unwrap();
        let row = manifest["files"]
            .as_array()
            .unwrap()
            .iter()
            .find(|r| r["table"] == "lineitem" && r["scale_factor"] == 1)
            .unwrap();
        let mut input = InputFile {
            table: "lineitem".into(),
            size_bytes: row["size_bytes"].as_u64().unwrap(),
            sha256: row["sha256"].as_str().unwrap().into(),
            rows: row["rows"].as_u64().unwrap(),
            columns: row["columns"].as_u64().unwrap() as usize,
            key: format!("prefix/{}", row["s3_key"].as_str().unwrap()),
            version_id: None,
        };
        let expected = vec!["lineitem".to_string()];
        assert!(validate_frozen_inputs(&[input.clone()], &expected, 1, "prefix").is_ok());
        input.table = "../escape".into();
        assert!(validate_frozen_inputs(&[input.clone()], &expected, 1, "prefix").is_err());
        input.table = "lineitem".into();
        input.sha256 = "0".repeat(64);
        assert!(validate_frozen_inputs(&[input], &expected, 1, "prefix").is_err());
        assert!(validate_frozen_inputs(&[], &expected, 1, "prefix").is_err());
    }
    #[test]
    fn exact_decimal_exponents() {
        assert!(compare_number(
            &json!({"decimal":"25.522005"}),
            &json!(25.522005853257337)
        ));
        assert!(!compare_number(
            &json!("25.522005"),
            &json!(25.522005853257337)
        ));
        assert!(compare_number(&json!("1000"), &json!({"decimal":"1e3"})));
        assert!(compare_number(&json!("10.00"), &json!({"decimal":"10"})));
        assert!(!compare_number(&json!("10.01"), &json!({"decimal":"10"})));
    }
}

#[cfg(test)]
mod native_metric_semantics_tests {
    use super::*;
    use datafusion::physical_plan::metrics::{Count, CustomMetricValue, Time, Timestamp};
    use std::{
        any::Any,
        fmt,
        sync::atomic::{AtomicUsize, Ordering},
        time::Duration,
    };

    #[derive(Debug, Default)]
    struct FutureMetric(AtomicUsize);
    impl fmt::Display for FutureMetric {
        fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
            write!(f, "future-code={}", self.0.load(Ordering::Relaxed))
        }
    }
    impl CustomMetricValue for FutureMetric {
        fn new_empty(&self) -> Arc<dyn CustomMetricValue> {
            Arc::new(Self::default())
        }
        fn aggregate(&self, other: Arc<dyn CustomMetricValue>) {
            let other = other.as_any().downcast_ref::<Self>().unwrap();
            self.0
                .fetch_add(other.0.load(Ordering::Relaxed), Ordering::Relaxed);
        }
        fn as_any(&self) -> &dyn Any {
            self
        }
        fn as_usize(&self) -> usize {
            self.0.load(Ordering::Relaxed)
        }
        fn is_eq(&self, other: &Arc<dyn CustomMetricValue>) -> bool {
            other
                .as_any()
                .downcast_ref::<Self>()
                .is_some_and(|other| self.as_usize() == other.as_usize())
        }
    }

    #[test]
    fn native_missing_zero_and_future_metrics_remain_distinct() {
        let start = metric_value(&MetricValue::StartTimestamp(Timestamp::new()));
        let end = metric_value(&MetricValue::EndTimestamp(Timestamp::new()));
        for value in [&start, &end] {
            assert_eq!(value["value"], Value::Null);
            assert_eq!(value["native_value"], Value::Null);
            assert_eq!(value["availability"], "NOT_MEASURED");
            assert_eq!(value["unit"], "unix_ns");
        }
        let unrecorded = metric_value(&MetricValue::Time {
            name: "future_timer".into(),
            time: Time::new(),
        });
        let unrecorded_compute = metric_value(&MetricValue::ElapsedCompute(Time::new()));
        for value in [&unrecorded, &unrecorded_compute] {
            assert_eq!(value["value"], Value::Null);
            assert_eq!(value["native_value"], "0");
            assert_eq!(value["availability"], "NOT_MEASURED");
            assert_eq!(value["unit"], "ns");
        }
        let measured_time = Time::new();
        measured_time.add_duration(Duration::ZERO);
        let measured = metric_value(&MetricValue::Time {
            name: "future_timer".into(),
            time: measured_time,
        });
        assert_eq!(measured["value"], "1");
        assert_eq!(measured["native_value"], "1");
        assert_eq!(measured["availability"], "MEASURED");
        let zero_count = metric_value(&MetricValue::Count {
            name: "future_zero_count".into(),
            count: Count::new(),
        });
        assert_eq!(zero_count["value"], "0");
        assert_eq!(zero_count["availability"], "MEASURED");
        let count = Count::new();
        count.add(37);
        let future_count = metric_value(&MetricValue::Count {
            name: "future_unrecognized_count_2040".into(),
            count,
        });
        assert_eq!(
            future_count["native_name"],
            "future_unrecognized_count_2040"
        );
        assert_eq!(future_count["name"], "future_unrecognized_count_2040");
        assert_eq!(future_count["variant"], "Count");
        assert_eq!(future_count["unit"], "native_count");
        assert_eq!(future_count["value"], "37");
        let future_custom = metric_value(&MetricValue::Custom {
            name: "future_unrecognized_custom_2040".into(),
            value: Arc::new(FutureMetric(AtomicUsize::new(41))),
        });
        assert_eq!(
            future_custom["native_name"],
            "future_unrecognized_custom_2040"
        );
        assert_eq!(future_custom["name"], "future_unrecognized_custom_2040");
        assert_eq!(future_custom["variant"], "Custom");
        assert_eq!(future_custom["unit"], "UNDECLARED");
        assert_eq!(
            future_custom["value"],
            json!({"display":"future-code=41","as_usize":"41"})
        );
        assert_eq!(future_custom["availability"], "MEASURED");
        if let Some(directory) = std::env::var_os("CAPTURE_FIXTURE_EVIDENCE_DIR") {
            let path =
                Path::new(&directory).join(format!("metric-semantics-{}", uuid::Uuid::new_v4()));
            std::fs::create_dir_all(&path).unwrap();
            let checked = json!({"missing_vs_zero":true,"unknown_native_metrics":true,
                "unset_timestamp_not_measured":true,"native_unrecorded_time_zero_preserved":true,
                "minimum_recorded_duration_preserved":true,"measured_zero_count_preserved":true,
                "future_count_preserved":true,"future_custom_preserved":true});
            std::fs::write(
                path.join("scenario-checks.json"),
                serde_json::to_vec_pretty(&checked).unwrap(),
            )
            .unwrap();
            std::fs::write(path.join("metric-records.json"), serde_json::to_vec_pretty(&json!({
                "unset_start":start,"unset_end":end,"unrecorded_time":unrecorded,
                "unrecorded_elapsed_compute":unrecorded_compute,"minimum_measured_time":measured,
                "measured_zero_count":zero_count,"future_count":future_count,"future_custom":future_custom,
                "native_contract":{"source":"vendor/datafusion-physical-plan-50.3.0/src/metrics/value.rs", "source_sha256":sha256(include_bytes!("../vendor/datafusion-physical-plan-50.3.0/src/metrics/value.rs")),
                    "time_unit":"nanoseconds", "time_zero":"native timer has no recorded duration", "add_duration_zero":"native API records at least one nanosecond"},
                "scope":"actual local native API serialization test; not AWS execution"})).unwrap()).unwrap();
            std::fs::write(
                path.join("fixture-passed.json"),
                b"{\"passed\":true,\"scope\":\"local native metric serialization\"}\n",
            )
            .unwrap();
            println!("RETAINED_FIXTURE {}", path.display());
        }
    }
}
