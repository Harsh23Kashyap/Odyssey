//! Frozen auxiliary workloads. Their timings never enter the main confirmation cohort.
//! Streaming hashes preserve multiplicity probabilistically; they are not a numeric
//! tolerance check and never authorize floating-point correctness claims.
use crate::{elapsed, sha256, snapshot_plan, telemetry_allocations::with_scope, traced, InputFile};
use anyhow::{bail, Context, Result};
use datafusion::{
    arrow::{
        datatypes::DataType,
        ipc::{reader::FileReader, writer::FileWriter},
        record_batch::RecordBatch,
    },
    execution::runtime_env::RuntimeEnvBuilder,
    physical_plan::{
        displayable, execute_stream, repartition::RepartitionExec, ExecutionPlan, Partitioning,
    },
    prelude::*,
};
use futures::StreamExt;
use granular_trace::TraceContext;
use parquet::{
    arrow::{arrow_reader::ParquetRecordBatchReaderBuilder, ArrowWriter},
    basic::Compression,
    file::properties::WriterProperties,
};
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::{
    cmp::Reverse,
    collections::{BTreeMap, BinaryHeap},
    fs::{File, OpenOptions},
    io::{BufReader, BufWriter, Cursor, Read, Write},
    path::{Path, PathBuf},
    sync::Arc,
    time::Instant,
};

const CATALOG: &str = include_str!("../config/workloads.json");
const MAX_OUTPUT_BYTES: usize = 64 * 1024 * 1024;
const SORT_RUN_HASHES: usize = 8 * 1024 * 1024 / 32;
const SORT_DISK_CAP: u64 = 8 * 1024 * 1024 * 1024;
pub type SnapshotSink =
    Box<dyn Fn(Value) -> futures::future::BoxFuture<'static, Result<Value>> + Send + Sync>;

struct SortedHashes {
    root: PathBuf,
    buffer: Vec<[u8; 32]>,
    runs: Vec<PathBuf>,
    serial: u64,
    disk: u64,
    high: u64,
}
impl SortedHashes {
    fn new(root: PathBuf) -> Result<Self> {
        std::fs::create_dir(&root)?;
        Ok(Self {
            root,
            buffer: Vec::with_capacity(SORT_RUN_HASHES),
            runs: vec![],
            serial: 0,
            disk: 0,
            high: 0,
        })
    }
    fn path(&mut self) -> PathBuf {
        let path = self.root.join(format!("run-{:08}.bin", self.serial));
        self.serial += 1;
        path
    }
    fn reserve(&mut self, bytes: u64) -> Result<()> {
        if self.disk.saturating_add(bytes) > SORT_DISK_CAP {
            bail!("AUXILIARY_VALIDATION_STORAGE_CAP")
        };
        self.disk += bytes;
        self.high = self.high.max(self.disk);
        Ok(())
    }
    fn push(&mut self, hash: [u8; 32]) -> Result<()> {
        self.buffer.push(hash);
        if self.buffer.len() == SORT_RUN_HASHES {
            self.flush()?
        };
        Ok(())
    }
    fn flush(&mut self) -> Result<()> {
        if self.buffer.is_empty() {
            return Ok(());
        }
        let _span = granular_trace::span("aux.sink.external_sort.flush");
        self.buffer.sort_unstable();
        self.reserve(self.buffer.len() as u64 * 32)?;
        let path = self.path();
        let mut writer = BufWriter::with_capacity(
            64 * 1024,
            OpenOptions::new()
                .create_new(true)
                .write(true)
                .open(&path)?,
        );
        for hash in &self.buffer {
            writer.write_all(hash)?
        }
        writer.flush()?;
        writer.get_ref().sync_all()?;
        drop(writer);
        self.buffer.clear();
        self.runs.push(path);
        Ok(())
    }
    fn next(reader: &mut BufReader<File>) -> Result<Option<[u8; 32]>> {
        let mut value = [0; 32];
        let mut used = 0;
        loop {
            let n = reader.read(&mut value[used..])?;
            if n == 0 {
                if used == 0 {
                    return Ok(None);
                }
                bail!("truncated canonical hash run")
            };
            used += n;
            if used == 32 {
                return Ok(Some(value));
            }
        }
    }
    fn merge(&mut self, paths: &[PathBuf]) -> Result<PathBuf> {
        let _span = granular_trace::span("aux.sink.external_sort.merge");
        let size = paths
            .iter()
            .map(|p| std::fs::metadata(p).map(|m| m.len()))
            .collect::<std::io::Result<Vec<_>>>()?
            .into_iter()
            .sum();
        self.reserve(size)?;
        let path = self.path();
        let mut output = BufWriter::with_capacity(
            64 * 1024,
            OpenOptions::new()
                .create_new(true)
                .write(true)
                .open(&path)?,
        );
        let mut readers = paths
            .iter()
            .map(|p| File::open(p).map(|f| BufReader::with_capacity(64 * 1024, f)))
            .collect::<std::io::Result<Vec<_>>>()?;
        let mut heap = BinaryHeap::new();
        for (id, reader) in readers.iter_mut().enumerate() {
            if let Some(hash) = Self::next(reader)? {
                heap.push(Reverse((hash, id)))
            }
        }
        while let Some(Reverse((hash, id))) = heap.pop() {
            output.write_all(&hash)?;
            if let Some(hash) = Self::next(&mut readers[id])? {
                heap.push(Reverse((hash, id)))
            }
        }
        output.flush()?;
        output.get_ref().sync_all()?;
        drop(output);
        drop(readers);
        for source in paths {
            let n = std::fs::metadata(source)?.len();
            std::fs::remove_file(source)?;
            self.disk -= n;
        }
        Ok(path)
    }
    fn finish(mut self) -> Result<(String, u64)> {
        self.flush()?;
        while self.runs.len() > 1 {
            let old = std::mem::take(&mut self.runs);
            for group in old.chunks(32) {
                if group.len() == 1 {
                    self.runs.push(group[0].clone())
                } else {
                    let path = self.merge(group)?;
                    self.runs.push(path)
                }
            }
        }
        let mut hash = Sha256::new();
        let mut bytes = [0u8; 64 * 1024];
        if let Some(path) = self.runs.first() {
            let mut file = File::open(path)?;
            loop {
                let n = file.read(&mut bytes)?;
                if n == 0 {
                    break;
                };
                hash.update(&bytes[..n]);
            }
            drop(file);
            std::fs::remove_file(path)?;
        }
        std::fs::remove_dir(&self.root)?;
        Ok((hex(&hash.finalize()), self.high))
    }
}

pub fn frozen_cell(cell_id: &str) -> Result<Value> {
    let catalog: Value = serde_json::from_str(CATALOG)?;
    for kind in ["operator_cells", "output_cells"] {
        if let Some(cell) = catalog[kind]
            .as_array()
            .and_then(|v| v.iter().find(|c| c["cell_id"] == cell_id))
        {
            let mut cell = cell.clone();
            cell["kind"] = json!(if kind == "operator_cells" {
                "operator"
            } else {
                "output"
            });
            cell["catalog_file_sha256"] = json!(sha256(CATALOG.as_bytes()));
            if kind == "operator_cells" {
                cell["template"] = catalog["operator_templates"]
                    .as_array()
                    .and_then(|v| v.iter().find(|t| t["template_id"] == cell["template_id"]))
                    .context("missing frozen template")?
                    .clone();
                let sql = cell["template"]["sql"]
                    .as_str()
                    .context("template SQL absent")?;
                if cell["template"]["sql_sha256"] != sha256(sql.as_bytes()) {
                    bail!("frozen SQL hash mismatch")
                }
            }
            return Ok(cell);
        }
    }
    bail!("unknown frozen auxiliary cell {cell_id}")
}

/// Bind an output-fixture request to the worker-embedded archived catalog.
/// The catalog remains pending until immutable object identities and
/// full-object verification receipts exist; a request cannot invent them.
pub fn validate_output_fixture_request(
    cell_id: &str,
    bucket: &str,
    descriptor: &Value,
    expected_identities: &Value,
) -> Result<()> {
    const ARCHIVE_CATALOG: &str = include_str!("../config/output-fixture-catalog.json");
    let cell = frozen_cell(cell_id)?;
    if cell["kind"] != "output" {
        bail!("OUTPUT_FIXTURE_FOR_NON_OUTPUT_CELL")
    }
    let catalog: Value = serde_json::from_str(ARCHIVE_CATALOG)?;
    if catalog["schema_version"] != 1 || catalog["status"] != "ARCHIVED_FULL_OBJECT_GET_VERIFIED" {
        bail!("OUTPUT_FIXTURE_ARCHIVE_NOT_READY")
    }
    let manifest_sha = catalog["manifest_sha256"].as_str().context("fixture manifest SHA absent")?;
    let catalog_sha = sha256(ARCHIVE_CATALOG.as_bytes());
    if descriptor["schema_version"] != 1
        || descriptor["manifest_sha256"].as_str() != Some(manifest_sha)
        || descriptor["catalog_sha256"].as_str() != Some(catalog_sha.as_str())
        || expected_identities["output_fixture_manifest"].as_str() != Some(manifest_sha)
        || expected_identities["output_fixture_catalog"].as_str() != Some(catalog_sha.as_str())
    {
        bail!("OUTPUT_FIXTURE_CATALOG_IDENTITY_MISMATCH")
    }
    let row_count = cell["row_count"].as_u64().context("output row count absent")?;
    let fixture_id = format!("W{row_count}");
    let fixtures = catalog["fixtures"].as_array().context("fixture catalog entries absent")?;
    let matches = fixtures.iter().filter(|x| x["identity"] == fixture_id).collect::<Vec<_>>();
    if matches.len() != 1 {
        bail!("OUTPUT_FIXTURE_CATALOG_COVERAGE")
    }
    let entry = matches[0];
    let fields = [
        ("bucket", "bucket"),
        ("key", "key"),
        ("version_id", "version_id"),
        ("storage_identity_mode", "storage_identity_mode"),
        ("version_state", "version_state"),
        ("etag", "etag"),
        ("logical_digest_sha256", "logical_digest_sha256"),
        ("bytes", "artifact_bytes"),
        ("sha256", "artifact_sha256"),
        ("row_count", "row_count"),
        ("schema", "schema"),
        ("logical_digest", "logical_digest"),
        ("dataset_manifest_sha256", "dataset_manifest_sha256"),
        ("workload_catalog_sha256", "workload_catalog_sha256"),
        ("reference_sha256", "reference_sha256"),
        ("sql_sha256", "sql_sha256"),
        ("archive_receipt_sha256", "archive_receipt_sha256"),
    ];
    if descriptor["fixture_id"].as_str() != Some(fixture_id.as_str())
        || entry["bucket"].as_str() != Some(bucket)
        || descriptor["bucket"] != entry["bucket"]
        || descriptor["fixture_id"] != entry["identity"]
        || descriptor["row_count"].as_u64() != Some(row_count)
        || entry["row_count"].as_u64() != Some(row_count)
    {
        bail!("OUTPUT_FIXTURE_CELL_OR_BUCKET_MISMATCH")
    }
    for (descriptor_field, catalog_field) in fields {
        if descriptor[descriptor_field] != entry[catalog_field] {
            bail!("OUTPUT_FIXTURE_DESCRIPTOR_MISMATCH:{descriptor_field}")
        }
    }
    for (descriptor_key, identity_key) in [
        ("dataset_manifest_sha256", "data"),
        ("workload_catalog_sha256", "workloads"),
        ("reference_sha256", "reference"),
        ("sql_sha256", "sql"),
    ] {
        if descriptor[descriptor_key].as_str() != expected_identities[identity_key].as_str() {
            bail!("OUTPUT_FIXTURE_SOURCE_IDENTITY_MISMATCH:{descriptor_key}")
        }
    }
    let key = descriptor["key"].as_str().context("fixture key absent")?;
    let version = descriptor["version_id"].as_str();
    let mode = descriptor["storage_identity_mode"].as_str().context("fixture storage mode absent")?;
    let version_state = descriptor["version_state"].as_str().context("fixture version state absent")?;
    let etag = descriptor["etag"].as_str().context("fixture ETag absent")?;
    let bytes = descriptor["bytes"].as_u64().context("fixture byte length absent")?;
    let sha = descriptor["sha256"].as_str().context("fixture SHA absent")?;
    let version_binding_valid = match (mode, version_state, version) {
        ("VERSION_PINNED", "VERSIONED", Some(value)) => !value.is_empty() && value != "null" && value.len() <= 1024 && !value.chars().any(char::is_control),
        ("UNVERSIONED_CONTENT_ADDRESSED", "UNVERSIONED", None) => true,
        ("UNVERSIONED_CONTENT_ADDRESSED", "NULL_VERSION", Some("null")) => true,
        _ => false,
    };
    if key.is_empty() || key.len() > 1024 || key.chars().any(char::is_control)
        || !version_binding_valid || etag.is_empty() || etag.len() > 1024 || etag.chars().any(char::is_control)
        || bytes == 0 || bytes > MAX_OUTPUT_BYTES as u64 || !is_sha256(sha)
    {
        bail!("OUTPUT_FIXTURE_OBJECT_IDENTITY_INVALID")
    }
    if mode == "UNVERSIONED_CONTENT_ADDRESSED" {
        let frozen: Value = serde_json::from_str(include_str!("../config/campaign.json"))?;
        let prefix = frozen["aws"]["artifact_prefix"].as_str().context("artifact prefix absent")?;
        let expected_key = format!("{}/output-fixtures/sha256/{}", prefix.trim_end_matches('/'), sha);
        if key != expected_key {
            bail!("OUTPUT_FIXTURE_CONTENT_ADDRESS_KEY_MISMATCH")
        }
    }
    if descriptor["logical_digest"]["rows"].as_u64() != Some(row_count)
        || descriptor["schema"] != descriptor["logical_digest"]["schema"]
        || descriptor["schema"].as_array().map_or(true, |v| v.len() != 5)
        || !is_sha256(descriptor["archive_receipt_sha256"].as_str().unwrap_or(""))
        || !is_sha256(descriptor["logical_digest_sha256"].as_str().unwrap_or(""))
    {
        bail!("OUTPUT_FIXTURE_LOGICAL_DIGEST_OR_SCHEMA_INVALID")
    }
    Ok(())
}

fn is_sha256(value: &str) -> bool {
    value.len() == 64 && value.bytes().all(|b| b.is_ascii_hexdigit() && !b.is_ascii_uppercase())
}

/// Classify actual probe mechanisms, including explicit optimizer removal.
pub fn operator_presence(template_id: &str, nodes: &[Value]) -> Result<Value> {
    let expected: &[&str] = match template_id {
        "T01" | "T02" => &["DataSourceExec"],
        "T03" | "T04" | "T05" => &["DataSourceExec", "FilterExec"],
        "T06" | "T07" => &["DataSourceExec", "ProjectionExec"],
        "T08" | "T09" => &["DataSourceExec", "AggregateExec"],
        "T10" | "T11" => &["DataSourceExec", "HashJoinExec", "FilterExec"],
        "T12" => &["DataSourceExec", "SortExec"],
        "T13" => &["DataSourceExec", "SortExec(TopK)"],
        "T14" => &["DataSourceExec", "RepartitionExec"],
        _ => bail!("unknown operator probe"),
    };
    let entries: Vec<Value> = expected.iter().map(|name| {
        let ids: Vec<Value> = nodes.iter().filter(|n| n["name"] == *name).map(|n| n["node_id"].clone()).collect();
        json!({"operator":name,"status":if ids.is_empty(){"NOT_PRESENT_IN_PLAN"}else{"PRESENT_IN_PLAN"},"node_ids":ids})
    }).collect();
    Ok(
        json!({"protocol":"aux-operator-presence-v1","template_id":template_id,
        "all_expected_present":entries.iter().all(|r|r["status"]=="PRESENT_IN_PLAN"),"operators":entries,
        "absence_semantics":"Optimizer removal/fusion is explicit absence, not zero operator duration; query correctness is checked separately."}),
    )
}

pub fn required_tables(cell_id: &str) -> Result<Vec<String>> {
    let cell = frozen_cell(cell_id)?;
    if cell["kind"] == "output" {
        return Ok(vec!["lineitem".into()]);
    }
    cell["template"]["tables"]
        .as_array()
        .context("tables absent")?
        .iter()
        .map(|v| Ok(v.as_str().context("table name invalid")?.to_owned()))
        .collect()
}

fn family(t: &DataType) -> &'static str {
    match t {
        DataType::Int8
        | DataType::Int16
        | DataType::Int32
        | DataType::Int64
        | DataType::UInt8
        | DataType::UInt16
        | DataType::UInt32
        | DataType::UInt64 => "integer",
        DataType::Decimal128(..) | DataType::Decimal256(..) => "decimal",
        DataType::Utf8 | DataType::LargeUtf8 | DataType::Utf8View => "string",
        DataType::Date32 | DataType::Date64 => "date",
        DataType::Float16 | DataType::Float32 | DataType::Float64 => "float",
        DataType::Boolean => "boolean",
        _ => "unsupported",
    }
}

fn decimal(value: &Value) -> Result<String> {
    let raw = match value {
        Value::String(s) => s.clone(),
        Value::Number(n) => n.to_string(),
        _ => bail!("decimal value invalid"),
    };
    let negative = raw.starts_with('-');
    let raw = raw.trim_start_matches(['-', '+']);
    let (mantissa, exponent) = if let Some((m, e)) = raw.split_once(['e', 'E']) {
        (m, e.parse::<i32>()?)
    } else {
        (raw, 0)
    };
    let (whole, fraction) = mantissa.split_once('.').unwrap_or((mantissa, ""));
    if !whole
        .bytes()
        .chain(fraction.bytes())
        .all(|c| c.is_ascii_digit())
    {
        bail!("invalid decimal digits")
    }
    let mut digits = format!("{whole}{fraction}")
        .trim_start_matches('0')
        .to_owned();
    if digits.is_empty() {
        return Ok("0".into());
    }
    let mut power = exponent - fraction.len() as i32;
    while digits.ends_with('0') {
        digits.pop();
        power += 1;
    }
    Ok(format!(
        "{}{digits}e{power}",
        if negative { "-" } else { "" }
    ))
}

fn rows(batch: &RecordBatch) -> Result<Vec<BTreeMap<String, Value>>> {
    let mut writer = arrow_json::ArrayWriter::new(Vec::new());
    writer.write_batches(&[batch])?;
    writer.finish()?;
    let mut rows: Vec<BTreeMap<String, Value>> = serde_json::from_slice(&writer.into_inner())?;
    for row in &mut rows {
        for field in batch.schema().fields() {
            row.entry(field.name().clone()).or_insert(Value::Null);
        }
    }
    Ok(rows)
}

const ROUNDTRIP_ROW_WINDOW: usize = 128;

struct ExpectedBatchCursor<'a> {
    batches: std::slice::Iter<'a, RecordBatch>,
    current: Option<&'a RecordBatch>,
    offset: usize,
}

impl<'a> ExpectedBatchCursor<'a> {
    fn new(batches: &'a [RecordBatch]) -> Self {
        Self { batches: batches.iter(), current: None, offset: 0 }
    }

    fn next_window(&mut self) -> Result<Option<Vec<BTreeMap<String, Value>>>> {
        loop {
            if let Some(batch) = self.current {
                if self.offset < batch.num_rows() {
                    let count = (batch.num_rows() - self.offset).min(ROUNDTRIP_ROW_WINDOW);
                    let output = with_scope(|| rows(&batch.slice(self.offset, count)))?;
                    self.offset += count;
                    return Ok(Some(output));
                }
            }
            self.current = self.batches.next();
            self.offset = 0;
            if self.current.is_none() {
                return Ok(None);
            }
        }
    }
}

struct ActualBatchCursor<I> {
    batches: I,
    current: Option<RecordBatch>,
    offset: usize,
}

impl<I> ActualBatchCursor<I>
where
    I: Iterator<Item = std::result::Result<RecordBatch, datafusion::arrow::error::ArrowError>>,
{
    fn new(batches: I) -> Self {
        Self { batches, current: None, offset: 0 }
    }

    fn next_window(&mut self) -> Result<Option<Vec<BTreeMap<String, Value>>>> {
        loop {
            if let Some(batch) = self.current.as_ref() {
                if self.offset < batch.num_rows() {
                    let count = (batch.num_rows() - self.offset).min(ROUNDTRIP_ROW_WINDOW);
                    let output = with_scope(|| rows(&batch.slice(self.offset, count)))?;
                    self.offset += count;
                    return Ok(Some(output));
                }
            }
            self.current = with_scope(|| self.batches.next()).transpose()?;
            self.offset = 0;
            if self.current.is_none() {
                return Ok(None);
            }
        }
    }
}

fn validate_roundtrip<I>(
    expected: &[RecordBatch],
    actual: I,
) -> Result<()>
where
    I: Iterator<Item = std::result::Result<RecordBatch, datafusion::arrow::error::ArrowError>>,
{
    let mut expected = ExpectedBatchCursor::new(expected);
    let mut actual = ActualBatchCursor::new(actual);
    let mut expected_window = with_scope(Vec::new);
    let mut actual_window = with_scope(Vec::new);
    let mut expected_offset = 0;
    let mut actual_offset = 0;
    let ordered_reference = with_scope(|| json!({"order_policy":{"kind":"ordered"},"rows":[]}));

    loop {
        if expected_offset == expected_window.len() {
            expected_window = expected.next_window()?.unwrap_or_default();
            expected_offset = 0;
        }
        if actual_offset == actual_window.len() {
            actual_window = actual.next_window()?.unwrap_or_default();
            actual_offset = 0;
        }
        if expected_window.is_empty() || actual_window.is_empty() {
            if expected_window.is_empty() && actual_window.is_empty() {
                return Ok(());
            }
            bail!("reference row count mismatch");
        }
        let count = (expected_window.len() - expected_offset)
            .min(actual_window.len() - actual_offset);
        let reference = with_scope(|| json!({
            "order_policy": ordered_reference["order_policy"],
            "rows": expected_window[expected_offset..expected_offset + count].to_vec(),
        }));
        with_scope(|| {
            crate::validate_rows(
                &actual_window[actual_offset..actual_offset + count],
                &reference,
            )
        })?;
        expected_offset += count;
        actual_offset += count;
    }
}

fn add256(total: &mut [u8; 32], value: &[u8]) {
    let mut carry = 0u16;
    for i in (0..32).rev() {
        let sum = total[i] as u16 + value[i] as u16 + carry;
        total[i] = sum as u8;
        carry = sum >> 8;
    }
}
fn hex(bytes: &[u8]) -> String {
    bytes.iter().map(|b| format!("{b:02x}")).collect()
}

struct StreamingDigest {
    count: u64,
    batches: u64,
    bytes: u64,
    first: [u8; 32],
    second: [u8; 32],
    ordered: Sha256,
    schema: Value,
    supported: bool,
    sorted: SortedHashes,
}
impl StreamingDigest {
    fn schema(schema: &datafusion::arrow::datatypes::Schema) -> Value {
        json!(schema
            .fields()
            .iter()
            .map(|f| json!({"name":f.name(),"family":family(f.data_type())}))
            .collect::<Vec<_>>())
    }
    fn new(schema: &datafusion::arrow::datatypes::Schema, root: PathBuf) -> Result<Self> {
        let supported = schema
            .fields()
            .iter()
            .all(|f| !matches!(family(f.data_type()), "float" | "unsupported"));
        Ok(Self {
            count: 0,
            batches: 0,
            bytes: 0,
            first: [0; 32],
            second: [0; 32],
            ordered: Sha256::new(),
            schema: Self::schema(schema),
            supported,
            sorted: SortedHashes::new(root)?,
        })
    }
    fn batch(&mut self, batch: &RecordBatch) -> Result<()> {
        let actual = Self::schema(batch.schema().as_ref());
        if self.schema != actual {
            bail!("stream schema changed")
        }
        let mut offset = 0;
        while offset < batch.num_rows() {
            let count = (batch.num_rows() - offset).min(ROUNDTRIP_ROW_WINDOW);
            let window = batch.slice(offset, count);
            for row in rows(&window)? {
                let mut typed = Vec::with_capacity(batch.num_columns());
                for field in batch.schema().fields() {
                    let value = &row[field.name()];
                    let kind = family(field.data_type());
                    let cell = if value.is_null() {
                        json!(["null"])
                    } else {
                        match kind {
                            "decimal" => json!([kind, decimal(value)?]),
                            "integer" => {
                                if !(value.is_i64() || value.is_u64()) {
                                    bail!("integer lost exact representation")
                                };
                                json!([kind, value.to_string()])
                            }
                            "string" | "date" => json!([
                                kind,
                                value
                                    .as_str()
                                    .context("string/date representation invalid")?
                            ]),
                            _ => json!([kind, value]),
                        }
                    };
                    typed.push(cell);
                }
                let encoded = serde_json::to_vec(&typed)?;
                let mut h = Sha256::new();
                h.update(b"granular-v3-row-v1\0");
                h.update(&encoded);
                let first = h.finalize();
                let mut h = Sha256::new();
                h.update(b"granular-v3-row-v1-second\0");
                h.update(&encoded);
                let second = h.finalize();
                add256(&mut self.first, &first);
                add256(&mut self.second, &second);
                self.ordered.update(first);
                self.sorted.push(first.into())?;
                self.count += 1;
            }
            offset += count;
        }
        self.batches += 1;
        self.bytes += batch.get_array_memory_size() as u64;
        Ok(())
    }
    fn finish(self) -> Result<Value> {
        let (sorted, spool) = self.sorted.finish()?;
        Ok(
            json!({"algorithm":"v3-typed-row-v1","assurance":"PROBABILISTIC_DIGEST_SCREENING_ONLY","rows":self.count,"batches":self.batches,"batch_array_bytes_sum":self.bytes,"schema":self.schema,"exact_types_supported":self.supported,"sum_sha256_mod_2_256":hex(&self.first),"second_sum_sha256_mod_2_256":hex(&self.second),"sorted_row_hashes_sha256":sorted,"sort_spool_high_water_bytes":spool,"ordered_sha256":hex(&self.ordered.finalize())}),
        )
    }
}

fn reference_status(digest: &Value, reference: Option<&Value>, ordered: bool) -> Value {
    if digest["exact_types_supported"] != true {
        return json!({"status":"UNSUPPORTED_TOLERANT_VALIDATION","success":false,"reason":"floating or unsupported schema requires an independent value comparison"});
    }
    let Some(reference) = reference else {
        return json!({"status":"MISSING_INDEPENDENT_REFERENCE","success":false});
    };
    let reference = reference.get("digest").unwrap_or(reference);
    let mut fields = vec![
        "algorithm",
        "rows",
        "schema",
        "sorted_row_hashes_sha256",
        "sum_sha256_mod_2_256",
        "second_sum_sha256_mod_2_256",
    ];
    if ordered {
        fields.push("ordered_sha256")
    }
    let matches = fields
        .iter()
        .all(|k| !reference[*k].is_null() && digest[*k] == reference[*k]);
    json!({"status":if matches{"INDEPENDENT_DIGEST_SCREENING_PASSED"}else{"INDEPENDENT_DIGEST_MISMATCH"},"success":matches,"assurance":"probabilistic screening; not exhaustive exact comparison","ordered":ordered})
}

/// Uses only frozen catalog SQL and resource values. The caller verifies input hashes
/// and runs this future inside the invocation context before accepting any measurement.
pub async fn run(
    cell_id: &str,
    input_root: &Path,
    spill_root: &Path,
    artifact_root: &Path,
    inputs: &[InputFile],
    trace: &TraceContext,
    reference: Option<&Value>,
    snapshot_sink: Option<&SnapshotSink>,
) -> Result<Value> {
    run_mode(
        cell_id,
        input_root,
        spill_root,
        artifact_root,
        inputs,
        trace,
        reference,
        snapshot_sink,
        false,
        None,
    )
    .await
}

/// Execute an output cell from an already downloaded, version-pinned Arrow IPC
/// fixture. SQL planning remains available for precollection provenance, but
/// the fixture SQL plan is never executed or collected on this path.
pub async fn run_with_output_fixture(
    cell_id: &str,
    input_root: &Path,
    spill_root: &Path,
    artifact_root: &Path,
    inputs: &[InputFile],
    trace: &TraceContext,
    reference: Option<&Value>,
    snapshot_sink: Option<&SnapshotSink>,
    fixture_path: &Path,
    fixture_descriptor: &Value,
) -> Result<Value> {
    run_mode(
        cell_id, input_root, spill_root, artifact_root, inputs, trace,
        reference, snapshot_sink, false, Some((fixture_path, fixture_descriptor)),
    ).await
}

/// Execute only the archived fixture-backed output suite. This path deliberately
/// creates no Parquet registration, SQL plan, or DataFusion execution plan.
pub async fn run_archived_output_fixture_only(
    cell_id: &str,
    artifact_root: &Path,
    reference: Option<&Value>,
    snapshot_sink: Option<&SnapshotSink>,
    fixture_path: &Path,
    fixture_descriptor: &Value,
) -> Result<Value> {
    let cell = with_scope(|| frozen_cell(cell_id))?;
    anyhow::ensure!(cell["kind"] == "output", "OUTPUT_FIXTURE_FOR_NON_OUTPUT_CELL");
    std::fs::create_dir_all(artifact_root)?;
    let metadata = std::fs::metadata(fixture_path)?;
    let expected_bytes = fixture_descriptor["bytes"].as_u64().context("fixture bytes absent")?;
    anyhow::ensure!(metadata.is_file() && metadata.len() == expected_bytes,
                    "OUTPUT_FIXTURE_LOCAL_FILE_LENGTH_MISMATCH");
    let snapshot = with_scope(|| json!({
        "schema_version": 3,
        "availability": "OUTPUT_FIXTURE_DECLARED_PRECOLLECTION",
        "plan_status": "NOT_APPLICABLE_PREBUILT_OUTPUT_FIXTURE",
        "cell": cell,
        "sql_execution": false,
        "sql_sha256": fixture_descriptor["sql_sha256"],
        "nodes": [],
        "values": {
            "input_bytes": 0,
            "input_rows": 0,
            "object_count": 0,
            "fixture_arrow_bytes": expected_bytes,
            "fixture_rows": fixture_descriptor["row_count"],
            "memory_mb": cell["memory_mb"],
            "target_partitions": cell["target_partitions"]
        },
        "input_identity": {"availability":"NOT_APPLICABLE_FIXTURE_ONLY", "source_objects_fetched":false},
        "stage_availability": {
            "fetch_ns": "NOT_APPLICABLE_SOURCE_PARQUET_NOT_FETCHED",
            "input_verify_ns": "NOT_APPLICABLE_NO_SOURCE_PARQUET_INPUTS",
            "registration_ns": "NOT_APPLICABLE_NO_TABLE_REGISTRATION",
            "planning_ns": "NOT_APPLICABLE_NO_SQL_OR_PHYSICAL_PLAN"
        },
        "fixture_identity": {
            "fixture_id": fixture_descriptor["fixture_id"],
            "manifest_sha256": fixture_descriptor["manifest_sha256"],
            "catalog_sha256": fixture_descriptor["catalog_sha256"],
            "sha256": fixture_descriptor["sha256"],
            "bytes": expected_bytes,
            "version_id": fixture_descriptor["version_id"],
            "storage_identity_mode": fixture_descriptor["storage_identity_mode"],
            "version_state": fixture_descriptor["version_state"],
            "etag": fixture_descriptor["etag"],
            "schema": fixture_descriptor["schema"],
            "logical_digest": fixture_descriptor["logical_digest"],
            "logical_digest_sha256": fixture_descriptor["logical_digest_sha256"],
            "reference_sha256": fixture_descriptor["reference_sha256"]
        }
    }));
    let persist_started = Instant::now();
    let receipt = if let Some(sink) = snapshot_sink {
        traced("aux.pre_execution.persist", with_scope(|| sink(snapshot.clone()))).await?
    } else {
        let bytes = serde_json::to_vec(&snapshot)?;
        let path = artifact_root.join("pre-collection.json");
        let mut file = OpenOptions::new().create_new(true).write(true).open(&path)?;
        file.write_all(&bytes)?;
        file.sync_all()?;
        json!({"path":path,"sha256":sha256(&bytes),"bytes":bytes.len(),"durability":"LOCAL_ONLY"})
    };
    let mut stages = with_scope(BTreeMap::<String, u64>::new);
    with_scope(|| stages.insert("pre_execution_persist_ns".into(), elapsed(persist_started)));
    let mut query_success = false;
    let mut phase = "output_fixture_load";
    let outcome = run_output_inner(
        &cell, None, None, None, artifact_root, &snapshot, &mut stages,
        reference, &mut query_success, &mut phase, Some((fixture_path, fixture_descriptor)),
    ).await;
    let mut result = match outcome {
        Ok(result) => result,
        Err(error) => {
            let classified = if phase == "fixture_collect" {
                crate::execution_failure_category(error.as_ref())
            } else { "AUXILIARY_OUTPUT_FAILURE" };
            let category = if classified == "EXECUTION_ERROR" { "AUXILIARY_OUTPUT_FAILURE" } else { classified };
            let mut failure_snapshot = snapshot.clone();
            if query_success {
                failure_snapshot["availability"] = json!("OUTPUT_FIXTURE_DECODED_NO_QUERY_PLAN");
                failure_snapshot["decoded_fixture_schema"] = fixture_descriptor["schema"].clone();
                failure_snapshot["fixture_digest_validation"] = json!("MATCH");
            }
            json!({"schema_version":3,"scope":"auxiliary_output_only_not_main_confirmation",
                "cell":cell,"query_success":query_success,"correctness_success":false,
                "feature_snapshots":{"postplan":failure_snapshot},"stages_ns":stages,"nodes":[],
                "failure":{"category":category,"stage":phase,"message":format!("{error:#}")},
                "native_metrics_snapshot_status":if query_success{"after_fixture_stream_completion"}else{"partial_after_stream_drop"}})
        }
    };
    with_scope(|| {
        result["stages_ns"] = serde_json::to_value(&stages).unwrap_or_else(|_| json!({}));
        result["pre_collection_artifact"] = receipt;
    });
    Ok(result)
}

/// Prepare the identical frozen physical plan and persist it locally, without
/// creating an execution stream or collecting SQL result batches.
pub async fn plan_only(
    cell_id: &str,
    input_root: &Path,
    spill_root: &Path,
    artifact_root: &Path,
    inputs: &[InputFile],
    trace: &TraceContext,
) -> Result<Value> {
    run_mode(
        cell_id,
        input_root,
        spill_root,
        artifact_root,
        inputs,
        trace,
        None,
        None,
        true,
        None,
    )
    .await
}

fn precollection_values(
    inputs: &[InputFile],
    memory_mb: usize,
    target_partitions: usize,
) -> Result<Value> {
    let input_bytes = inputs.iter().try_fold(0_u64, |sum, file| {
        sum.checked_add(file.size_bytes)
            .context("auxiliary input byte sum overflow")
    })?;
    let input_rows = inputs.iter().try_fold(0_u64, |sum, file| {
        sum.checked_add(file.rows)
            .context("auxiliary input row sum overflow")
    })?;
    Ok(
        json!({"input_bytes":input_bytes,"input_rows":input_rows,"object_count":inputs.len(),
        "memory_mb":memory_mb,"target_partitions":target_partitions}),
    )
}

async fn run_mode(
    cell_id: &str,
    input_root: &Path,
    spill_root: &Path,
    artifact_root: &Path,
    inputs: &[InputFile],
    trace: &TraceContext,
    reference: Option<&Value>,
    snapshot_sink: Option<&SnapshotSink>,
    planning_only: bool,
    output_fixture: Option<(&Path, &Value)>,
) -> Result<Value> {
    let (cell, tables) = with_scope(|| -> Result<_> {
        Ok((frozen_cell(cell_id)?, required_tables(cell_id)?))
    })?;
    if inputs.len() != tables.len()
        || tables
            .iter()
            .any(|t| inputs.iter().filter(|f| &f.table == t).count() != 1)
    {
        bail!("auxiliary input identities do not match required tables")
    }
    let memory = cell["memory_mb"].as_u64().context("memory absent")? as usize;
    let partitions = cell["target_partitions"]
        .as_u64()
        .context("partitions absent")? as usize;
    std::fs::create_dir_all(spill_root)?;
    std::fs::create_dir_all(artifact_root)?;
    let runtime = Arc::new(
        RuntimeEnvBuilder::new()
            .with_memory_pool(crate::memory::TracingMemoryPool::greedy_shared(
                memory * 1024 * 1024 * 7 / 10,
            ))
            .with_temp_file_path(spill_root.to_path_buf())
            .build()?,
    );
    let ctx = SessionContext::new_with_config_rt(
        SessionConfig::new().with_target_partitions(partitions),
        runtime,
    );
    let mut stages = with_scope(BTreeMap::<String, u64>::new);
    let start = Instant::now();
    for table in tables {
        traced(
            "aux.registration.table",
            ctx.register_parquet(
                &table,
                input_root
                    .join(format!("{table}.parquet"))
                    .to_str()
                    .context("nonUTF8 input")?,
                ParquetReadOptions::default(),
            ),
        )
        .await?;
    }
    with_scope(|| stages.insert("registration_ns".into(), elapsed(start)));
    let output = cell["kind"] == "output";
    if output_fixture.is_some() && !output {
        bail!("OUTPUT_FIXTURE_FOR_NON_OUTPUT_CELL")
    }
    let sql = if output {
        cell["fixture_sql"].as_str()
    } else {
        cell["template"]["sql"].as_str()
    }
    .context("SQL absent")?;
    let start = Instant::now();
    let frame = traced("aux.planning.sql", ctx.sql(sql)).await?;
    let logical = with_scope(|| frame.logical_plan().display_indent_schema().to_string());
    let mut plan = traced("aux.planning.physical", frame.create_physical_plan()).await?;
    if !output && !cell["template"]["physical_override"].is_null() {
        if cell["template"]["physical_override"]["operator"] != "RepartitionExec" {
            bail!("unknown frozen physical override")
        }
        plan = Arc::new(RepartitionExec::try_new(
            plan,
            Partitioning::RoundRobinBatch(partitions),
        )?);
    }
    with_scope(|| stages.insert("planning_ns".into(), elapsed(start)));
    let physical = with_scope(|| displayable(plan.as_ref()).indent(true).to_string());
    let canonical = with_scope(|| crate::canonical_physical_plan(&physical, input_root, inputs))?;
    let mut snapshot = with_scope(|| -> Result<Value> { Ok(json!({"schema_version":3,"availability":"WORKER_PRECOLLECTION","cell":cell,"sql":sql,"sql_sha256":sha256(sql.as_bytes()),"logical_plan":logical,"physical_plan":physical,"plan_sha256":sha256(canonical.as_bytes()),"plan_fingerprint":{"version":crate::PLAN_CANONICALIZATION_VERSION,"sha256":sha256(canonical.as_bytes())},"canonical_physical_plan":canonical,"canonicalization_version":crate::PLAN_CANONICALIZATION_VERSION,"nodes":snapshot_plan(&plan),"values":precollection_values(inputs, memory, partitions)?,"input_identity":crate::input_identity(inputs)?})) })?;
    if !output {
        with_scope(|| -> Result<()> {
            snapshot["operator_probe_status"] = operator_presence(
                cell["template_id"].as_str().context("template id")?,
                snapshot["nodes"].as_array().context("plan nodes")?,
            )?;
            Ok(())
        })?;
    }
    datafusion::physical_plan::granular_instrumentation::register_plan(trace, plan.as_ref());
    let started = Instant::now();
    let persisted = if let Some(sink) = snapshot_sink {
        let future = with_scope(|| sink(snapshot.clone()));
        traced("aux.pre_execution.persist", future).await
    } else {
        granular_trace::measure("aux.pre_execution.persist_local", || {
            with_scope(|| -> Result<Value> {
                let bytes = serde_json::to_vec(&snapshot)?;
                let path = artifact_root.join("pre-collection.json");
                let mut file = OpenOptions::new()
                    .create_new(true)
                    .write(true)
                    .open(&path)?;
                file.write_all(&bytes)?;
                file.sync_all()?;
                Ok(json!({
                    "path": path,
                    "sha256": sha256(&bytes),
                    "bytes": bytes.len(),
                    "durability": "LOCAL_ONLY"
                }))
            })
        })
    };
    with_scope(|| stages.insert("pre_execution_persist_ns".into(), elapsed(started)));
    let receipt = match persisted {
        Ok(v) => v,
        Err(error) => {
            return Ok(with_scope(||
                json!({"schema_version":3,"scope":"auxiliary_only_not_main_confirmation","cell":cell,"query_success":false,"correctness_success":false,"execution_status":"NOT_STARTED","feature_snapshots":{"postplan":snapshot},"stages_ns":stages,"nodes":snapshot_plan(&plan),"failure":{"category":"PRE_EXECUTION_PERSIST_FAILURE","message":format!("{error:#}")}}),
            ))
        }
    };
    if planning_only {
        return Ok(with_scope(||
            json!({"schema_version":3,"scope":"auxiliary_preinvoke_metadata_only","cell":cell,"query_executed":false,"execution_status":"NOT_STARTED","pre_collection_artifact":receipt,"feature_snapshots":{"postplan":snapshot},"stages_ns":stages,"nodes":snapshot_plan(&plan)}),
        ));
    }
    if output {
        let mut result =
            run_output(cell, plan, ctx, artifact_root, snapshot, stages, reference, output_fixture).await?;
        with_scope(|| result["pre_collection_artifact"] = receipt);
        return Ok(result);
    }
    let mut digest = match with_scope(|| StreamingDigest::new(
        plan.schema().as_ref(),
        artifact_root.join("canonical-hash-sort"),
    )) {
        Ok(v) => v,
        Err(error) => {
            return Ok(with_scope(||
                json!({"schema_version":3,"scope":"auxiliary_only_not_main_confirmation","cell":cell,"query_success":false,"correctness_success":false,"execution_status":"NOT_STARTED","pre_collection_artifact":receipt,"feature_snapshots":{"postplan":snapshot},"stages_ns":stages,"nodes":snapshot_plan(&plan),"failure":{"category":"AUXILIARY_SINK_SETUP_FAILURE","message":format!("{error:#}")}}),
            ))
        }
    };
    let start = Instant::now();
    let mut sink_ns = 0u64;
    let mut next_ns = 0u64;
    let mut stream = match execute_stream(plan.clone(), ctx.task_ctx()) {
        Ok(stream) => stream,
        Err(error) => {
            with_scope(|| stages.insert("query_stream_with_sink_ns".into(), elapsed(start)));
            return Ok(with_scope(||
                json!({"schema_version":3,"scope":"auxiliary_only_not_main_confirmation","cell":cell,"query_success":false,"correctness_success":false,"pre_collection_artifact":receipt,"feature_snapshots":{"postplan":snapshot},"stages_ns":stages,"nodes":snapshot_plan(&plan),"failure":aux_execution_failure(&error,"stream_create"),"native_metrics_snapshot_status":"partial_after_stream_creation_failure"}),
            ));
        }
    };
    let mut execution_error: Option<Value> = None;
    loop {
        let t = Instant::now();
        let next = traced("aux.stream.next", stream.next()).await;
        next_ns += elapsed(t);
        match next {
            Some(Ok(batch)) => {
                let t = Instant::now();
                let result = granular_trace::measure("aux.sink.schema_and_digest", || {
                    with_scope(|| digest.batch(&batch))
                });
                sink_ns += elapsed(t);
                if let Err(e) = result {
                    execution_error = Some(with_scope(||
                        json!({"category":"AUXILIARY_VALIDATION_FAILURE","stage":"sink_schema_digest","message":format!("{e:#}")}),
                    ));
                    break;
                }
            }
            Some(Err(e)) => {
                execution_error = Some(with_scope(|| aux_execution_failure(&e, "stream_next")));
                break;
            }
            None => break,
        }
    }
    drop(stream);
    with_scope(|| {
        stages.insert("query_stream_with_sink_ns".into(), elapsed(start));
        stages.insert("stream_next_elapsed_ns".into(), next_ns);
        stages.insert("sink_schema_digest_ns".into(), sink_ns);
    });
    let partial_count = digest.count;
    let t = Instant::now();
    let digest = granular_trace::measure("aux.sink.external_sort.finalize", || {
        with_scope(|| digest.finish())
    });
    with_scope(|| stages.insert("sink_sort_finalize_ns".into(), elapsed(t)));
    let digest = match digest {
        Ok(v) => v,
        Err(e) => {
            let query_success = execution_error.is_none();
            let validation_failure = with_scope(|| json!({"category":"AUXILIARY_VALIDATION_FAILURE","stage":"sink_sort_finalize","message":format!("{e:#}")}));
            let failure = with_scope(|| execution_error.unwrap_or_else(|| validation_failure.clone()));
            return Ok(with_scope(||
                json!({"schema_version":3,"scope":"auxiliary_only_not_main_confirmation","cell":cell,"query_success":query_success,"correctness_success":false,"pre_collection_artifact":receipt,"feature_snapshots":{"postplan":snapshot},"stages_ns":stages,"nodes":snapshot_plan(&plan),"partial_rows":partial_count,"failure":failure,"sink_finalization_failure":validation_failure}),
            ));
        }
    };
    let validation = with_scope(|| reference_status(
        &digest,
        reference,
        cell["template"]["result_policy"] == "ordered",
    ));
    Ok(with_scope(||
        json!({"schema_version":3,"scope":"auxiliary_only_not_main_confirmation","cell":cell,"query_success":execution_error.is_none(),"correctness_success":validation["success"],"correctness":validation,"pre_collection_artifact":receipt,"feature_snapshots":{"postplan":snapshot},"stages_ns":stages,"digest":digest,"nodes":snapshot_plan(&plan),"failure":execution_error,"timing_semantics":{"query_stream_with_sink_ns":"wall elapsed including validation sink; not pure query processing","stream_next_elapsed_ns":"sum of sequential next awaits; includes waits and upstream work","sink_schema_digest_ns":"sequential sink wall elapsed; instrumentation CPU is not subtracted"}}),
    ))
}

fn aux_execution_failure(error: &(dyn std::error::Error + 'static), stage: &str) -> Value {
    with_scope(|| {
        let category = crate::execution_failure_category(error);
        json!({"category":if category=="EXECUTION_ERROR"{"AUXILIARY_EXECUTION"}else{category},"stage":stage,"message":error.to_string()})
    })
}

async fn run_output(
    cell: Value,
    plan: Arc<dyn ExecutionPlan>,
    ctx: SessionContext,
    artifact_root: &Path,
    snapshot: Value,
    mut stages: BTreeMap<String, u64>,
    reference: Option<&Value>,
    output_fixture: Option<(&Path, &Value)>,
) -> Result<Value> {
    let mut query_success = false;
    let mut phase = if output_fixture.is_some() { "output_fixture_load" } else { "fixture_collect" };
    let schema = plan.schema();
    let outcome = run_output_inner(
        &cell,
        Some(&plan),
        Some(ctx),
        Some(schema),
        artifact_root,
        &snapshot,
        &mut stages,
        reference,
        &mut query_success,
        &mut phase,
        output_fixture,
    )
    .await;
    match outcome {
        Ok(v) => Ok(v),
        Err(e) => {
            Ok(with_scope(|| {
                let classified = if phase == "fixture_collect" {
                    crate::execution_failure_category(e.as_ref())
                } else {
                    "AUXILIARY_OUTPUT_FAILURE"
                };
                let category = if classified == "EXECUTION_ERROR" {
                    "AUXILIARY_OUTPUT_FAILURE"
                } else {
                    classified
                };
                json!({"schema_version":3,"scope":"auxiliary_output_only_not_main_confirmation","cell":cell,"query_success":query_success,"correctness_success":false,"feature_snapshots":{"postplan":snapshot},"stages_ns":stages,"nodes":plan_nodes(Some(&plan)),"failure":{"category":category,"stage":phase,"message":format!("{e:#}")},"native_metrics_snapshot_status":if query_success{"after_fixture_stream_completion"}else{"partial_after_stream_drop"}})
            }))
        }
    }
}

fn plan_nodes(plan: Option<&Arc<dyn ExecutionPlan>>) -> Vec<Value> {
    plan.map(|value| snapshot_plan(value)).unwrap_or_default()
}

#[derive(serde::Serialize)]
struct ParquetOutputMetadata<'a> {
    id: u64,
    location: &'a str,
    role: &'static str,
}

async fn run_output_inner(
    cell: &Value,
    plan: Option<&Arc<dyn ExecutionPlan>>,
    ctx: Option<SessionContext>,
    schema: Option<datafusion::arrow::datatypes::SchemaRef>,
    artifact_root: &Path,
    snapshot: &Value,
    stages: &mut BTreeMap<String, u64>,
    reference: Option<&Value>,
    query_success: &mut bool,
    phase: &mut &'static str,
    output_fixture: Option<(&Path, &Value)>,
) -> Result<Value> {
    let (batches, count) = if let Some((path, descriptor)) = output_fixture {
        let start = Instant::now();
        *phase = "output_fixture_load";
        let expected_bytes = descriptor["bytes"].as_u64().context("fixture bytes absent")?;
        anyhow::ensure!(expected_bytes > 0 && expected_bytes <= MAX_OUTPUT_BYTES as u64,
                "OUTPUT_FIXTURE_SIZE_OUTSIDE_CAP");
        let metadata = std::fs::metadata(path)?;
        anyhow::ensure!(metadata.is_file() && metadata.len() == expected_bytes,
                "OUTPUT_FIXTURE_LOCAL_FILE_LENGTH_MISMATCH");
        let mut reader = FileReader::try_new(BufReader::new(File::open(path)?), None)?;
        let mut batches = Vec::new();
        let mut bytes = 0usize;
        let mut count = 0usize;
        loop {
            let next = granular_trace::measure("output.fixture.load_ipc_batch", || {
                Ok::<_, anyhow::Error>(reader.next())
            })?;
            let Some(batch) = next else {
                break;
            };
            let batch = batch?;
            bytes = bytes.saturating_add(batch.get_array_memory_size());
            count = count.saturating_add(batch.num_rows());
            anyhow::ensure!(bytes <= MAX_OUTPUT_BYTES, "OUTPUT_FIXTURE_MEMORY_CAP");
            batches.push(batch);
        }
        anyhow::ensure!(count as u64 == descriptor["row_count"].as_u64().unwrap_or(0),
                "OUTPUT_FIXTURE_ROW_COUNT_MISMATCH");
        with_scope(|| stages.insert("output_fixture_load_ns".into(), elapsed(start)));
        (batches, count)
    } else {
        let start = Instant::now();
        let plan = plan.context("OUTPUT_EXECUTION_PLAN_REQUIRED")?;
        let ctx = ctx.context("OUTPUT_SESSION_CONTEXT_REQUIRED")?;
        let mut stream = execute_stream(plan.clone(), ctx.task_ctx())?;
        let mut batches = vec![];
        let mut bytes = 0usize;
        let mut count = 0usize;
        while let Some(batch) = traced("output.fixture.next", stream.next()).await {
            let batch = batch?;
            bytes += batch.get_array_memory_size();
            count += batch.num_rows();
            if bytes > MAX_OUTPUT_BYTES { bail!("OUTPUT_FIXTURE_MEMORY_CAP") };
            batches.push(batch)
        }
        drop(stream);
        with_scope(|| stages.insert("fixture_prepare_collect_ns".into(), elapsed(start)));
        (batches, count)
    };
    let schema = match schema {
        Some(schema) => schema,
        None => batches.first().context("OUTPUT_FIXTURE_EMPTY")?.schema(),
    };
    *phase = "fixture_digest";
    if count as u64
        != cell["row_count"]
            .as_u64()
            .context("fixture rowcount absent")?
    {
        bail!("output fixture rowcount mismatch")
    }
    let t = Instant::now();
    let mut expected = with_scope(|| StreamingDigest::new(
        schema.as_ref(),
        artifact_root.join("fixture-hash-sort"),
    ))?;
    for batch in &batches {
        with_scope(|| expected.batch(batch))?;
    }
    let fixture_digest = with_scope(|| expected.finish())?;
    with_scope(|| stages.insert("fixture_digest_ns".into(), elapsed(t)));
    if let Some((_, descriptor)) = output_fixture {
        let logical = &descriptor["logical_digest"];
        let fields = ["algorithm", "rows", "schema", "sum_sha256_mod_2_256", "second_sum_sha256_mod_2_256",
                      "sorted_row_hashes_sha256", "ordered_sha256"];
        let mut canonical_logical = serde_json::to_vec(logical)?;
        canonical_logical.push(b'\n');
        anyhow::ensure!(descriptor["schema"] == fixture_digest["schema"]
            && fields.iter().all(|field| fixture_digest[*field] == logical[*field])
            && sha256(&canonical_logical) == descriptor["logical_digest_sha256"].as_str().unwrap_or(""),
            "OUTPUT_FIXTURE_LOGICAL_DIGEST_MISMATCH");
    }
    let mut output_snapshot = snapshot.clone();
    if output_fixture.is_some() {
        output_snapshot["availability"] = json!("OUTPUT_FIXTURE_DECODED_NO_QUERY_PLAN");
        output_snapshot["decoded_fixture_schema"] = fixture_digest["schema"].clone();
        output_snapshot["fixture_digest_validation"] = json!("MATCH");
        output_snapshot["stage_availability"] = json!({
            "fetch_ns": "NOT_APPLICABLE_SOURCE_PARQUET_NOT_FETCHED",
            "input_verify_ns": "NOT_APPLICABLE_NO_SOURCE_PARQUET_INPUTS",
            "registration_ns": "NOT_APPLICABLE_NO_TABLE_REGISTRATION",
            "planning_ns": "NOT_APPLICABLE_NO_SQL_OR_PHYSICAL_PLAN"
        });
    }
    *query_success = true;
    *phase = "encode";
    let format = cell["format"].as_str().context("format absent")?;
    let mut encoded = vec![];
    let start = Instant::now();
    match format {
        "ipc" => {
            let mut writer = granular_trace::measure("output.ipc.writer_setup", || {
                FileWriter::try_new(&mut encoded, schema.as_ref())
            })?;
            for batch in &batches {
                granular_trace::measure("output.ipc.batch_encode", || writer.write(batch))?;
            }
            granular_trace::measure("output.ipc.finish", || writer.finish())?;
        }
        "parquet" => {
            let properties = WriterProperties::builder()
                .set_compression(Compression::SNAPPY)
                .build();
            let mut writer = granular_trace::measure("output.parquet.writer_setup", || {
                ArrowWriter::try_new(&mut encoded, schema.clone(), Some(properties))
            })?;
            for batch in &batches {
                granular_trace::measure("output.parquet.batch_encode", || writer.write(batch))?;
            }
            granular_trace::measure("output.parquet.finish", || writer.close())?;
        }
        _ => bail!("unrecognized output format"),
    }
    with_scope(|| stages.insert("encode_in_memory_ns".into(), elapsed(start)));
    if encoded.len() > MAX_OUTPUT_BYTES {
        bail!("OUTPUT_ENCODED_MEMORY_CAP")
    }
    *phase = "local_write";
    let name = if format == "ipc" {
        "fixture.arrow"
    } else {
        "fixture.parquet"
    };
    let path = artifact_root.join(name);
    let start = Instant::now();
    let mut file = OpenOptions::new()
        .create_new(true)
        .write(true)
        .open(&path)?;
    granular_trace::measure("output.local.write", || file.write_all(&encoded))?;
    with_scope(|| stages.insert("local_create_write_ns".into(), elapsed(start)));
    *phase = "fsync";
    let start = Instant::now();
    granular_trace::measure("output.local.fsync", || file.sync_all())?;
    drop(file);
    with_scope(|| stages.insert("local_fsync_close_ns".into(), elapsed(start)));
    *phase = "hash";
    let start = Instant::now();
    let hash = granular_trace::measure("output.hash", || {
        with_scope(|| Ok::<_, anyhow::Error>(sha256(&encoded)))
    })?;
    with_scope(|| stages.insert("output_hash_ns".into(), elapsed(start)));
    *phase = "roundtrip_validation";
    let start = Instant::now();
    granular_trace::measure("output.roundtrip.decode", || -> Result<()> {
        if format == "ipc" {
            let reader = with_scope(|| FileReader::try_new(Cursor::new(&encoded), None))?;
            validate_roundtrip(&batches, reader)
        } else {
                let context = with_scope(|| granular_trace::current().map(|context| {
                    let location = path.to_string_lossy();
                    let id = granular_trace::boundary_id(&location);
                    context.metadata_ref(
                        format_args!("parquet/file/{id}"),
                        &ParquetOutputMetadata {
                            id,
                            location: location.as_ref(),
                            role: "output_roundtrip_validation",
                        },
                    );
                    let mut ids = context.ids();
                    ids.file = Some(id);
                    ids.row_group = None;
                    ids.column = None;
                    ids.page = None;
                    ids.batch = None;
                    context.with_exact_ids(ids)
                }));
                let _entered = context.as_ref().map(|c| c.enter());
                let builder = with_scope(|| {
                    ParquetRecordBatchReaderBuilder::try_new(File::open(&path)?)
                })?;
                // The approved output fixtures are smaller than the writer's
                // row-group limit. Verify this before giving a batch one group ID.
                if builder.metadata().num_row_groups() != 1 {
                    bail!("OUTPUT_ROUNDTRIP_EXPECTED_ONE_ROW_GROUP");
                }
                let group_context = with_scope(|| context.as_ref().map(|c| {
                    c.with_ids(granular_trace::Ids {
                        row_group: Some(0),
                        ..Default::default()
                    })
                }));
                let _group_entered = group_context.as_ref().map(|c| c.enter());
                let reader = with_scope(|| {
                    builder.with_batch_size(ROUNDTRIP_ROW_WINDOW).build()
                })?;
                validate_roundtrip(&batches, reader)
        }
    })?;
    with_scope(|| stages.insert("roundtrip_decode_validate_ns".into(), elapsed(start)));
    let fixture_validation = with_scope(|| reference_status(&fixture_digest, reference, true));
    let (fixture_source, assurance, timing_semantics) = if let Some((_, descriptor)) = output_fixture {
        (json!({"mode":"PREBUILT_ARCHIVED_ARROW_IPC","fixture_id":descriptor["fixture_id"],
            "manifest_sha256":descriptor["manifest_sha256"],"catalog_sha256":descriptor["catalog_sha256"],
            "source_sha256":descriptor["sha256"],"source_bytes":descriptor["bytes"],
            "source_version_id":descriptor["version_id"],"storage_identity_mode":descriptor["storage_identity_mode"],
            "version_state":descriptor["version_state"],"etag":descriptor["etag"],
            "archive_receipt_sha256":descriptor["archive_receipt_sha256"],
            "validation":"FULL_OBJECT_GET_STORAGE_IDENTITY_LENGTH_SHA256_AND_LOGICAL_DIGEST_VERIFIED"}),
         "decoded output values match the independently prepared and archived Arrow fixture; no fixture SQL was executed",
         json!({"output_fixture_load_ns":"bounded version-pinned IPC download decode and row materialization; excludes fetch timer",
             "fixture_digest_ns":"full logical digest over loaded Arrow batches",
             "encode_in_memory_ns":"encoding includes nested codec compression, not disk write",
             "roundtrip_decode_validate_ns":"post-encode validation overhead"}))
    } else {
        (json!({"mode":"PER_ATTEMPT_SQL_PREPARATION_LOCAL_ONLY"}),
         "decoded output values compared with a per-attempt prepared fixture; SQL preparation is reported separately",
         json!({"encode_in_memory_ns":"encoding includes nested codec compression, not disk write",
             "fixture_prepare_collect_ns":"per-attempt workload fixture SQL collection, excluded from encoding time",
             "roundtrip_decode_validate_ns":"post-encode validation overhead"}))
    };
    Ok(with_scope(|| {
        json!({"schema_version":3,"scope":"auxiliary_output_only_not_main_confirmation","cell":cell,"query_success":true,"correctness_success":fixture_validation["success"],"correctness":{"status":"ENCODING_ROUNDTRIP_VALIDATED","fixture_reference_validation":fixture_validation,"assurance":assurance},"output_fixture_source":fixture_source,"feature_snapshots":{"postplan":output_snapshot},"fixture_digest":fixture_digest,"stages_ns":stages,"nodes":plan_nodes(plan),"artifact":{"path":path,"bytes":encoded.len(),"sha256":hash,"format":format,"upload_status":"NOT_PERFORMED_BY_AUXILIARY_MODULE","size_ratio":{"encoded_bytes":encoded.len(),"fixture_arrow_array_bytes":fixture_digest["batch_array_bytes_sum"],"encoded_to_arrow_array_ratio":fixture_digest["batch_array_bytes_sum"].as_u64().filter(|n|*n>0).map(|n|encoded.len() as f64/n as f64),"semantics":"Output representation ratio against Arrow array memory; codec compression ratio must use direct codec input/output byte counters, not this denominator."}},"timing_semantics":timing_semantics})
    }))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn int_batch(values: Vec<i64>) -> RecordBatch {
        use datafusion::arrow::{array::Int64Array, datatypes::{Field, Schema}};
        let schema = Arc::new(Schema::new(vec![Field::new("value", DataType::Int64, false)]));
        RecordBatch::try_new(schema, vec![Arc::new(Int64Array::from(values))]).unwrap()
    }

    #[test]
    fn roundtrip_streaming_validation_handles_batch_boundaries_and_order() {
        let expected = vec![int_batch((0..129).collect()), int_batch(vec![129, 130])];
        let actual = vec![int_batch((0..64).collect()), int_batch((64..131).collect())];
        assert!(validate_roundtrip(&expected, actual.into_iter().map(Ok)).is_ok());

        let reordered = vec![int_batch((0..128).collect()), int_batch(vec![130, 129])];
        assert!(validate_roundtrip(&expected, reordered.into_iter().map(Ok)).is_err());
    }

    #[test]
    fn roundtrip_streaming_validation_rejects_missing_and_extra_rows() {
        let expected = vec![int_batch(vec![1, 2, 3])];
        assert!(validate_roundtrip(&expected, vec![int_batch(vec![1, 2])].into_iter().map(Ok)).is_err());
        assert!(validate_roundtrip(&expected, vec![int_batch(vec![1, 2, 3, 4])].into_iter().map(Ok)).is_err());
    }

    #[test]
    fn roundtrip_streaming_validation_keeps_null_string_and_float_tolerance() {
        use datafusion::arrow::{array::{Float64Array, StringArray}, datatypes::{Field, Schema}};
        let schema = Arc::new(Schema::new(vec![
            Field::new("label", DataType::Utf8, true),
            Field::new("score", DataType::Float64, false),
        ]));
        let expected = RecordBatch::try_new(schema.clone(), vec![
            Arc::new(StringArray::from(vec![Some("café"), None])),
            Arc::new(Float64Array::from(vec![10.0, 20.0])),
        ]).unwrap();
        let actual = RecordBatch::try_new(schema, vec![
            Arc::new(StringArray::from(vec![Some("café"), None])),
            Arc::new(Float64Array::from(vec![10.000001, 20.0])),
        ]).unwrap();
        assert!(validate_roundtrip(&[expected], std::iter::once(Ok(actual))).is_ok());
    }

    #[test]
    fn auxiliary_precollection_values_come_from_inputs_and_resources() {
        let input = InputFile {
            table: "lineitem".into(),
            size_bytes: 1234,
            rows: 99,
            sha256: "fixture".into(),
            columns: 2,
            key: "fixture-key".into(),
            version_id: None,
        };
        let values = precollection_values(&[input.clone(), input.clone()], 1769, 2).unwrap();
        assert_eq!(
            values,
            json!({"input_bytes":2468,"input_rows":198,"object_count":2,
            "memory_mb":1769,"target_partitions":2})
        );
        let mut too_large = input;
        too_large.size_bytes = u64::MAX;
        assert!(precollection_values(&[too_large.clone(), too_large], 1769, 1).is_err());
    }
    #[test]
    fn auxiliary_execution_preserves_typed_resource_failures() {
        let memory =
            datafusion::common::DataFusionError::ResourcesExhausted("fixture pool limit".into());
        assert_eq!(
            aux_execution_failure(&memory, "stream_next")["category"],
            "ENGINE_MEMORY_EXHAUSTED"
        );
        let disk = std::io::Error::from_raw_os_error(libc::ENOSPC);
        assert_eq!(
            aux_execution_failure(&disk, "stream_next")["category"],
            "LOCAL_STORAGE_EXHAUSTED"
        );
        let ordinary =
            datafusion::common::DataFusionError::Execution("fixture execution error".into());
        assert_eq!(
            aux_execution_failure(&ordinary, "stream_next")["category"],
            "AUXILIARY_EXECUTION"
        );
    }
    #[test]
    fn decimal_exact_canonicalization() {
        assert_eq!(decimal(&json!("100.00")).unwrap(), "1e2");
        assert_eq!(decimal(&json!("-1.20")).unwrap(), "-12e-1");
        assert_eq!(decimal(&json!("0.000")).unwrap(), "0");
    }
    #[test]
    fn actual_probe_presence_and_optimizer_absence_are_explicit() {
        let scan = json!({"node_id":0,"name":"DataSourceExec"});
        let absent = operator_presence("T03", &[scan.clone()]).unwrap();
        assert_eq!(absent["all_expected_present"], false);
        assert_eq!(absent["operators"][1]["status"], "NOT_PRESENT_IN_PLAN");
        let topk = operator_presence(
            "T13",
            &[scan.clone(), json!({"node_id":1,"name":"SortExec(TopK)"})],
        )
        .unwrap();
        assert_eq!(topk["all_expected_present"], true);
        assert_eq!(
            operator_presence("T12", &[scan, json!({"node_id":1,"name":"SortExec(TopK)"})])
                .unwrap()["all_expected_present"],
            false
        );
    }
    #[test]
    fn frozen_sql_and_cell_scope() {
        assert_eq!(
            required_tables("T10-sf1-m1769-n1").unwrap(),
            vec!["lineitem", "orders"]
        );
        assert!(frozen_cell("Q1-sf1-m1769-n1").is_err());
        assert!(frozen_cell("Wipc-1000-m1769").is_ok());
    }
    #[test]
    fn external_merge_preserves_duplicates_and_order() {
        let root = std::env::temp_dir().join(format!(
            "v3-sort-{}-{}",
            std::process::id(),
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        let mut sorter = SortedHashes::new(root).unwrap();
        for v in [3, 1, 3] {
            sorter.push([v; 32]).unwrap()
        }
        sorter.flush().unwrap();
        for v in [0, 2, 3] {
            sorter.push([v; 32]).unwrap()
        }
        sorter.flush().unwrap();
        let (digest, high) = sorter.finish().unwrap();
        let mut expected = Sha256::new();
        for v in [0, 1, 2, 3, 3, 3] {
            expected.update([v; 32]);
        }
        assert_eq!(digest, hex(&expected.finalize()));
        assert_eq!(high, 384);
    }
    #[test]
    fn arrow_decimal_utf8_date_null_matches_canonical_contract() {
        use datafusion::arrow::{
            array::{Date32Array, Decimal128Array, Int64Array, StringArray},
            datatypes::{Field, Schema},
        };
        let schema = Arc::new(Schema::new(vec![
            Field::new("i", DataType::Int64, false),
            Field::new("d", DataType::Decimal128(20, 2), true),
            Field::new("s", DataType::Utf8, true),
            Field::new("date", DataType::Date32, false),
        ]));
        let batch = RecordBatch::try_new(
            schema.clone(),
            vec![
                Arc::new(Int64Array::from(vec![1, 1, 1])),
                Arc::new(
                    Decimal128Array::from(vec![Some(-120), None, Some(-120)])
                        .with_precision_and_scale(20, 2)
                        .unwrap(),
                ),
                Arc::new(StringArray::from(vec![
                    Some("café\n"),
                    None,
                    Some("café\n"),
                ])),
                Arc::new(Date32Array::from(vec![0, 0, 0])),
            ],
        )
        .unwrap();
        let root = std::env::temp_dir().join(format!(
            "v3-digest-{}-{}",
            std::process::id(),
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        let mut digest = StreamingDigest::new(&schema, root).unwrap();
        digest.batch(&batch).unwrap();
        let digest = digest.finish().unwrap();
        let canonical = [
            json!([
                ["integer", "1"],
                ["decimal", "-12e-1"],
                ["string", "café\n"],
                ["date", "1970-01-01"]
            ]),
            json!([["integer", "1"], ["null"], ["null"], ["date", "1970-01-01"]]),
        ];
        let hash = |v: &Value| {
            let mut h = Sha256::new();
            h.update(b"granular-v3-row-v1\0");
            h.update(serde_json::to_vec(v).unwrap());
            <[u8; 32]>::from(h.finalize())
        };
        let a = hash(&canonical[0]);
        let b = hash(&canonical[1]);
        let mut ordered = Sha256::new();
        for v in [a, b, a] {
            ordered.update(v)
        }
        let mut sorted = [a, b, a];
        sorted.sort();
        let mut expected = Sha256::new();
        for v in sorted {
            expected.update(v)
        }
        assert_eq!(digest["rows"], 3);
        assert_eq!(digest["exact_types_supported"], true);
        assert_eq!(digest["ordered_sha256"], hex(&ordered.finalize()));
        assert_eq!(
            digest["sorted_row_hashes_sha256"],
            hex(&expected.finalize())
        );
    }

    #[test]
    fn prepared_ipc_fixtures_match_references_and_both_output_roundtrips() {
        let fixtures: [(&str, &[u8], &[u8], u64); 3] = [
            (
                "W1000",
                include_bytes!("../testdata/output-fixture/W1000.arrow"),
                include_bytes!("../testdata/output-fixture/W1000.json"),
                1000,
            ),
            (
                "W10000",
                include_bytes!("../testdata/output-fixture/W10000.arrow"),
                include_bytes!("../testdata/output-fixture/W10000.json"),
                10000,
            ),
            (
                "W100000",
                include_bytes!("../testdata/output-fixture/W100000.arrow"),
                include_bytes!("../testdata/output-fixture/W100000.json"),
                100000,
            ),
        ];
        for (identity, ipc, reference_bytes, rows_expected) in fixtures {
            let mut reader = FileReader::try_new(Cursor::new(ipc), None).unwrap();
            let batches = reader.by_ref().map(|batch| batch.unwrap()).collect::<Vec<_>>();
            assert!(!batches.is_empty(), "{identity}: empty fixture");
            let schema = batches[0].schema();
            let rows = batches.iter().map(RecordBatch::num_rows).sum::<usize>();
            assert_eq!(rows as u64, rows_expected, "{identity}: row count");
            assert!(batches.iter().all(|batch| batch.schema() == schema));

            let digest_root = std::env::temp_dir().join(format!(
                "output-fixture-digest-{}-{}-{}",
                std::process::id(),
                identity,
                std::time::SystemTime::now()
                    .duration_since(std::time::UNIX_EPOCH)
                    .unwrap()
                    .as_nanos()
            ));
            let mut digest = StreamingDigest::new(schema.as_ref(), digest_root).unwrap();
            for batch in &batches {
                digest.batch(batch).unwrap();
            }
            let digest = digest.finish().unwrap();
            let reference: Value = serde_json::from_slice(reference_bytes).unwrap();
            assert_eq!(reference_status(&digest, Some(&reference), true)["success"], true,
                "{identity}: prepared reference digest");

            let mut ipc_output = Vec::new();
            {
                let mut writer = FileWriter::try_new(&mut ipc_output, schema.as_ref()).unwrap();
                for batch in &batches {
                    writer.write(batch).unwrap();
                }
                writer.finish().unwrap();
            }
            let ipc_reader = FileReader::try_new(Cursor::new(ipc_output), None).unwrap();
            validate_roundtrip(&batches, ipc_reader).unwrap();

            let mut parquet_output = Vec::new();
            {
                let properties = WriterProperties::builder()
                    .set_compression(Compression::SNAPPY)
                    .build();
                let mut writer = ArrowWriter::try_new(
                    &mut parquet_output,
                    schema,
                    Some(properties),
                )
                .unwrap();
                for batch in &batches {
                    writer.write(batch).unwrap();
                }
                writer.close().unwrap();
            }
            let parquet_path = std::env::temp_dir().join(format!(
                "output-fixture-roundtrip-{}-{}-{}.parquet",
                std::process::id(),
                identity,
                std::time::SystemTime::now()
                    .duration_since(std::time::UNIX_EPOCH)
                    .unwrap()
                    .as_nanos()
            ));
            std::fs::write(&parquet_path, parquet_output).unwrap();
            let builder = ParquetRecordBatchReaderBuilder::try_new(File::open(&parquet_path).unwrap())
                .unwrap();
            assert_eq!(builder.metadata().num_row_groups(), 1, "{identity}: row groups");
            let parquet_reader = builder.with_batch_size(ROUNDTRIP_ROW_WINDOW).build().unwrap();
            validate_roundtrip(&batches, parquet_reader).unwrap();
            std::fs::remove_file(parquet_path).unwrap();
        }
    }

    #[test]
    fn archived_fixture_only_path_encodes_all_sizes_without_sql_or_parquet_inputs() {
        let fixtures: [(&str, &str, &str, &[u8], &[u8], u64); 3] = [
            (
                "Wipc-1000-m1769",
                "Wparquet-1000-m1769",
                "W1000",
                include_bytes!("../testdata/output-fixture/W1000.arrow"),
                include_bytes!("../testdata/output-fixture/W1000.json"),
                1000,
            ),
            (
                "Wipc-10000-m1769",
                "Wparquet-10000-m1769",
                "W10000",
                include_bytes!("../testdata/output-fixture/W10000.arrow"),
                include_bytes!("../testdata/output-fixture/W10000.json"),
                10000,
            ),
            (
                "Wipc-100000-m1769",
                "Wparquet-100000-m1769",
                "W100000",
                include_bytes!("../testdata/output-fixture/W100000.arrow"),
                include_bytes!("../testdata/output-fixture/W100000.json"),
                100000,
            ),
        ];
        for (ipc_cell, parquet_cell, identity, ipc, reference_bytes, rows_expected) in fixtures {
            let reference: Value = serde_json::from_slice(reference_bytes).unwrap();
            let logical_digest = reference["digest"].clone();
            let mut canonical = serde_json::to_vec(&logical_digest).unwrap();
            canonical.push(b'\n');
            let descriptor = json!({
                "fixture_id": identity,
                "bytes": ipc.len(),
                "sha256": sha256(ipc),
                "row_count": rows_expected,
                "manifest_sha256": "manifest-test-pin",
                "catalog_sha256": "catalog-test-pin",
                "version_id": "fixture-version-test",
                "storage_identity_mode": "VERSION_PINNED",
                "version_state": "VERSIONED",
                "etag": "\"fixture-etag-test\"",
                "schema": logical_digest["schema"],
                "logical_digest": logical_digest,
                "logical_digest_sha256": sha256(&canonical),
                "reference_sha256": sha256(reference_bytes),
                "archive_receipt_sha256": "receipt-test-pin",
                "sql_sha256": reference["sql_sha256"]
            });
            let root = std::env::temp_dir().join(format!(
                "output-fixture-only-{}-{}-{}",
                std::process::id(),
                identity,
                std::time::SystemTime::now()
                    .duration_since(std::time::UNIX_EPOCH)
                    .unwrap()
                    .as_nanos()
            ));
            std::fs::create_dir_all(&root).unwrap();
            let fixture_path = root.join("fixture.arrow");
            std::fs::write(&fixture_path, ipc).unwrap();

            for (suffix, cell_id) in [("ipc", ipc_cell), ("parquet", parquet_cell)] {
                let artifact_root = root.join(format!("artifact-{suffix}"));
                let result = futures::executor::block_on(run_archived_output_fixture_only(
                    cell_id,
                    &artifact_root,
                    Some(&logical_digest),
                    None,
                    &fixture_path,
                    &descriptor,
                ))
                .unwrap();
                assert_eq!(result["query_success"], true, "{identity}/{suffix}: {result}");
                assert_eq!(result["correctness_success"], true, "{identity}/{suffix}: {result}");
                assert_eq!(result["nodes"], json!([]), "{identity}/{suffix}: planned nodes");
                assert_eq!(result["feature_snapshots"]["postplan"]["sql_execution"], false);
                assert_eq!(
                    result["feature_snapshots"]["postplan"]["plan_status"],
                    "NOT_APPLICABLE_PREBUILT_OUTPUT_FIXTURE"
                );
                assert_eq!(
                    result["feature_snapshots"]["postplan"]["stage_availability"],
                    json!({
                        "fetch_ns": "NOT_APPLICABLE_SOURCE_PARQUET_NOT_FETCHED",
                        "input_verify_ns": "NOT_APPLICABLE_NO_SOURCE_PARQUET_INPUTS",
                        "registration_ns": "NOT_APPLICABLE_NO_TABLE_REGISTRATION",
                        "planning_ns": "NOT_APPLICABLE_NO_SQL_OR_PHYSICAL_PLAN"
                    })
                );
                assert_eq!(result["output_fixture_source"]["fixture_id"], identity);
                assert_eq!(result["fixture_digest"]["rows"], rows_expected);
                assert_eq!(result["artifact"]["format"], suffix);
                for stage in [
                    "pre_execution_persist_ns",
                    "output_fixture_load_ns",
                    "fixture_digest_ns",
                    "encode_in_memory_ns",
                    "local_create_write_ns",
                    "local_fsync_close_ns",
                    "output_hash_ns",
                    "roundtrip_decode_validate_ns",
                ] {
                    assert!(result["stages_ns"][stage].is_number(), "{identity}/{suffix}: {stage}");
                }
                for absent in [
                    "fixture_prepare_collect_ns",
                    "input_fetch_ns",
                    "input_verify_ns",
                    "query_plan_ns",
                ] {
                    assert!(result["stages_ns"][absent].is_null(), "{identity}/{suffix}: {absent}");
                }
                let expected_output = if suffix == "ipc" {
                    "fixture.arrow"
                } else {
                    "fixture.parquet"
                };
                assert!(artifact_root.join(expected_output).is_file());
            }
            std::fs::remove_dir_all(root).unwrap();
        }
    }

    #[test]
    fn archived_fixture_only_path_rejects_length_rows_schema_and_digest_corruption() {
        let ipc = include_bytes!("../testdata/output-fixture/W1000.arrow");
        let reference_bytes = include_bytes!("../testdata/output-fixture/W1000.json");
        let reference: Value = serde_json::from_slice(reference_bytes).unwrap();
        let logical_digest = reference["digest"].clone();
        let mut canonical = serde_json::to_vec(&logical_digest).unwrap();
        canonical.push(b'\n');
        let descriptor = json!({
            "fixture_id": "W1000",
            "bytes": ipc.len(),
            "sha256": sha256(ipc),
            "row_count": 1000,
            "manifest_sha256": "manifest-test-pin",
            "catalog_sha256": "catalog-test-pin",
            "version_id": "fixture-version-test",
            "storage_identity_mode": "VERSION_PINNED",
            "version_state": "VERSIONED",
            "etag": "\"fixture-etag-test\"",
            "schema": logical_digest["schema"],
            "logical_digest": logical_digest,
            "logical_digest_sha256": sha256(&canonical),
            "reference_sha256": sha256(reference_bytes),
            "archive_receipt_sha256": "receipt-test-pin",
            "sql_sha256": reference["sql_sha256"]
        });
        let root = std::env::temp_dir().join(format!(
            "output-fixture-negative-{}-{}",
            std::process::id(),
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        std::fs::create_dir_all(&root).unwrap();
        let cell_id = "Wipc-1000-m1769";

        let run = |name: &str, bytes: &[u8], changed: Value| {
            let path = root.join(format!("{name}.arrow"));
            let artifacts = root.join(format!("artifacts-{name}"));
            std::fs::write(&path, bytes).unwrap();
            futures::executor::block_on(run_archived_output_fixture_only(
                cell_id,
                &artifacts,
                Some(&logical_digest),
                None,
                &path,
                &changed,
            ))
        };

        let mut truncated = ipc.to_vec();
        truncated.pop();
        let length_failure = run("length", &truncated, descriptor.clone()).unwrap_err();
        assert!(length_failure
            .to_string()
            .contains("OUTPUT_FIXTURE_LOCAL_FILE_LENGTH_MISMATCH"));

        let mut wrong_rows = descriptor.clone();
        wrong_rows["row_count"] = json!(1001);
        let row_failure = run("rows", ipc, wrong_rows).unwrap();
        assert_eq!(row_failure["correctness_success"], false);
        assert!(row_failure["failure"]["message"].as_str().unwrap().contains("ROW_COUNT_MISMATCH"));

        let mut wrong_schema = descriptor.clone();
        wrong_schema["schema"][0]["name"] = json!("wrong_field");
        let schema_failure = run("schema", ipc, wrong_schema).unwrap();
        assert_eq!(schema_failure["correctness_success"], false);
        assert!(schema_failure["failure"]["message"].as_str().unwrap().contains("LOGICAL_DIGEST_MISMATCH"));

        let mut wrong_digest = descriptor;
        wrong_digest["logical_digest"]["sum_sha256_mod_2_256"] = json!("0".repeat(64));
        let digest_failure = run("digest", ipc, wrong_digest).unwrap();
        assert_eq!(digest_failure["correctness_success"], false);
        assert!(digest_failure["failure"]["message"].as_str().unwrap().contains("LOGICAL_DIGEST_MISMATCH"));

        std::fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn digest_window_boundaries_preserve_logical_hash_fields() {
        let values = (0..300).map(|value| value as i64).collect::<Vec<_>>();
        let root = std::env::temp_dir().join(format!(
            "digest-window-parity-{}-{}",
            std::process::id(),
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        std::fs::create_dir_all(&root).unwrap();
        let whole_batch = int_batch(values.clone());
        let mut one_batch = StreamingDigest::new(
            whole_batch.schema().as_ref(),
            root.join("one"),
        )
        .unwrap();
        one_batch.batch(&whole_batch).unwrap();
        let whole = one_batch.finish().unwrap();
        assert_eq!(whole["batch_array_bytes_sum"], whole_batch.get_array_memory_size());

        let schema_batch = int_batch(values.clone());
        let mut three_batches = StreamingDigest::new(
            schema_batch.schema().as_ref(),
            root.join("three"),
        )
        .unwrap();
        let mut split_array_bytes = 0usize;
        for chunk in values.chunks(100) {
            let batch = int_batch(chunk.to_vec());
            split_array_bytes += batch.get_array_memory_size();
            three_batches.batch(&batch).unwrap();
        }
        let split = three_batches.finish().unwrap();
        assert_eq!(split["batch_array_bytes_sum"], split_array_bytes);
        for field in [
            "algorithm",
            "rows",
            "schema",
            "exact_types_supported",
            "sum_sha256_mod_2_256",
            "second_sum_sha256_mod_2_256",
            "sorted_row_hashes_sha256",
            "ordered_sha256",
        ] {
            assert_eq!(whole[field], split[field], "digest field {field}");
        }
        assert_eq!(whole["batches"], 1);
        assert_eq!(split["batches"], 3);
        std::fs::remove_dir_all(root).unwrap();
    }
    #[test]
    fn digest_window_mixed_nullable_types_preserve_window_boundaries() {
        use datafusion::arrow::{
            array::{Date32Array, Decimal128Array, Float64Array, Int64Array, StringArray},
            datatypes::{Field, Schema},
        };
        let schema = Arc::new(Schema::new(vec![
            Field::new("i", DataType::Int64, true),
            Field::new("d", DataType::Decimal128(20, 2), true),
            Field::new("s", DataType::Utf8, true),
            Field::new("date", DataType::Date32, false),
            Field::new("f", DataType::Float64, false),
        ]));
        let ints = (0..300).map(|value| {
            if value % 17 == 0 { None } else { Some(value as i64 - 150) }
        }).collect::<Vec<_>>();
        let decimals = (0..300).map(|value| {
            if value % 11 == 0 { None } else { Some((value as i128 - 150) * -120) }
        }).collect::<Vec<_>>();
        let strings = (0..300).map(|value| match value % 9 {
            0 => None,
            1 => Some("café\nrow"),
            2 => Some("κείμενο"),
            _ => Some("plain"),
        }).collect::<Vec<_>>();
        let dates = (0..300).map(|value| value as i32 - 150).collect::<Vec<_>>();
        let floats = (0..300).map(|value| value as f64 + 0.25).collect::<Vec<_>>();
        let batch = RecordBatch::try_new(schema.clone(), vec![
            Arc::new(Int64Array::from(ints)),
            Arc::new(Decimal128Array::from(decimals).with_precision_and_scale(20, 2).unwrap()),
            Arc::new(StringArray::from(strings)),
            Arc::new(Date32Array::from(dates)),
            Arc::new(Float64Array::from(floats)),
        ]).unwrap();
        let root = std::env::temp_dir().join(format!(
            "digest-window-mixed-{}-{}",
            std::process::id(),
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        std::fs::create_dir_all(&root).unwrap();
        let mut whole_digest = StreamingDigest::new(schema.as_ref(), root.join("whole")).unwrap();
        whole_digest.batch(&batch).unwrap();
        let whole = whole_digest.finish().unwrap();
        let mut split_digest = StreamingDigest::new(schema.as_ref(), root.join("split")).unwrap();
        let mut offset = 0;
        for count in [127, 1, 128, 1, 43] {
            split_digest.batch(&batch.slice(offset, count)).unwrap();
            offset += count;
        }
        assert_eq!(offset, 300);
        let split = split_digest.finish().unwrap();
        for field in [
            "algorithm",
            "rows",
            "schema",
            "exact_types_supported",
            "sum_sha256_mod_2_256",
            "second_sum_sha256_mod_2_256",
            "sorted_row_hashes_sha256",
            "ordered_sha256",
        ] {
            assert_eq!(whole[field], split[field], "digest field {field}");
        }
        assert_eq!(whole["rows"], 300);
        assert_eq!(whole["exact_types_supported"], false);
        assert_eq!(whole["batches"], 1);
        assert_eq!(split["batches"], 5);
        std::fs::remove_dir_all(root).unwrap();
    }

}
