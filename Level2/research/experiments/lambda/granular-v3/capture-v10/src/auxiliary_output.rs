//! Publication preserves the completed query observation on every ordinary failure.
//! SQL/fixture correctness and remote-output success are independent observations.
use crate::{
    elapsed, sha256,
    telemetry_allocations::{with_scope, AllocationScope},
};
use anyhow::{ensure, Context, Result};
use serde_json::{json, Value};
use std::{
    future::Future,
    path::{Path, PathBuf},
    time::Instant,
};

pub const CONTRACT: &str = "aux-output-publication-v1";
const TIMERS: [&str; 5] = [
    "output_path_validate_ns",
    "output_local_read_ns",
    "output_source_verify_ns",
    "output_upload_ns",
    "output_receipt_validate_ns",
];
const MAX_BYTES: u64 = 64 * 1024 * 1024;

pub fn request_contract(
    is_output: bool,
    declared: Option<&str>,
    frozen: Option<&str>,
) -> Result<()> {
    ensure!(
        frozen == Some(CONTRACT),
        "output publication contract absent from frozen configuration"
    );
    ensure!(
        if is_output {
            declared == Some(CONTRACT)
        } else {
            declared.is_none()
        },
        "request output publication contract mismatch"
    );
    Ok(())
}

fn timing(result: &mut Value, name: &str, start: Instant) {
    let _scope = AllocationScope::enter();
    result["stages_ns"][name] = json!(elapsed(start));
    result["output_publication"]["stage_availability"][name] = json!("MEASURED");
}
fn failure(mut result: Value, category: &str, stage: &str, error: impl std::fmt::Display) -> Value {
    let _scope = AllocationScope::enter();
    result["output_success"] = json!(false);
    result["output_publication"]["status"] = json!("FAILED");
    let detail = json!({"category":category,"stage":stage,"message":error.to_string()});
    result["output_publication"]["failure"] = detail.clone();
    // Never overwrite a prior execution/validation failure.
    if result.get("failure").is_none_or(Value::is_null) {
        result["failure"] = detail;
    }
    result
}

async fn checked_path(result: &Value, root: &Path) -> Result<PathBuf> {
    // Local metadata validation is synchronous so its allocations stay scoped.
    let _scope = AllocationScope::enter();
    let name = match result["cell"]["format"].as_str() {
        Some("ipc") => "fixture.arrow",
        Some("parquet") => "fixture.parquet",
        _ => anyhow::bail!("output format absent or unsupported"),
    };
    let expected = root.join(name);
    let path = PathBuf::from(
        result["artifact"]["path"]
            .as_str()
            .context("output path absent")?,
    );
    // Exact generated filename disallows parent traversal and nested paths.
    ensure!(
        path.is_absolute() && path == expected,
        "output path differs from declared workspace artifact"
    );
    let metadata = std::fs::symlink_metadata(&path).context("output path metadata")?;
    ensure!(
        metadata.is_file() && !metadata.file_type().is_symlink(),
        "output path is not a regular non-symlink file"
    );
    let canonical_root = std::fs::canonicalize(root)?;
    let canonical = std::fs::canonicalize(&path)?;
    ensure!(
        canonical.parent() == Some(canonical_root.as_path()),
        "output path escaped canonical workspace"
    );
    ensure!(
        metadata.len() <= MAX_BYTES,
        "output file exceeds declared64MiB bound"
    );
    Ok(path)
}

fn check_source(result: &Value, bytes: &[u8]) -> Result<()> {
    let _scope = AllocationScope::enter();
    let expected = result["artifact"]["sha256"]
        .as_str()
        .context("validated artifact SHA absent")?;
    ensure!(
        expected.len() == 64
            && expected
                .bytes()
                .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b)),
        "invalid validated artifact SHA"
    );
    ensure!(
        result["artifact"]["bytes"].as_u64() == Some(bytes.len() as u64)
            && bytes.len() as u64 <= MAX_BYTES
            && sha256(bytes) == expected,
        "local output bytes differ from the validated encoded artifact"
    );
    Ok(())
}
fn check_receipt(result: &Value, receipt: &Value, bucket: &str, key: &str) -> Result<()> {
    let _scope = AllocationScope::enter();
    ensure!(
        receipt["outcome"] == "VERIFIED" && receipt["verification"] == "FULL_DOWNLOAD_SHA256_MATCH",
        "output receipt lacks complete remote verification"
    );
    ensure!(
        receipt["bucket"].as_str() == Some(bucket) && receipt["key"].as_str() == Some(key),
        "output receipt destination mismatch"
    );
    ensure!(
        receipt["sha256"] == result["artifact"]["sha256"]
            && receipt["bytes"] == result["artifact"]["bytes"]
            && receipt["verification_sha256"] == result["artifact"]["sha256"]
            && receipt["verification_bytes"] == result["artifact"]["bytes"],
        "output receipt source/verified identity mismatch"
    );
    Ok(())
}

pub async fn publish<F, Fut>(
    result: Value,
    root: &Path,
    bucket: &str,
    prefix: &str,
    upload: F,
) -> Value
where
    F: FnOnce(String, Vec<u8>) -> Fut,
    Fut: Future<Output = Result<Value>>,
{
    publish_with_reader(
        result,
        root,
        bucket,
        prefix,
        |path| tokio::fs::read(path),
        upload,
    )
    .await
}

async fn publish_with_reader<R, RF, F, Fut>(
    mut result: Value,
    root: &Path,
    bucket: &str,
    prefix: &str,
    read: R,
    upload: F,
) -> Value
where
    R: FnOnce(PathBuf) -> RF,
    RF: Future<Output = std::io::Result<Vec<u8>>>,
    F: FnOnce(String, Vec<u8>) -> Fut,
    Fut: Future<Output = Result<Value>>,
{
    with_scope(|| {
        result["output_capture_contract"] = json!(CONTRACT);
        result["output_success"] = json!(false);
        result["output_publication"] = json!({"status":"NOT_STARTED","failure":null,
        "stage_availability":TIMERS.iter().map(|n|(n.to_string(),json!("NOT_STARTED"))).collect::<serde_json::Map<_,_>>(),
        "stage_boundaries":{
            "output_path_validate_ns":"Validate exact frozen filename, regular non-symlink file, canonical containment and metadata size bound.",
            "output_local_read_ns":"Read validated local output file bytes; failed reads retain actual elapsed time.",
            "output_source_verify_ns":"Compare disk bytes and length against the original validated encoded artifact SHA-256 and size.",
            "output_upload_ns":"Existing S3 helper: source hash, immutable PUT/reconciliation and full remote GET SHA-256 verification, including failed attempts.",
            "output_receipt_validate_ns":"Check returned destination, original source identity and completed full-download verification receipt."},
        "semantics":"Disjoint attempted wall intervals in integer monotonic nanoseconds. output_upload_ns includes S3 upload and remote verification. Query and correctness flags are preserved independently."});
    });
    if !result.get("artifact").is_some_and(Value::is_object)
        && (result["query_success"] != true
            || result["correctness_success"] != true
            || !result["failure"].is_null())
    {
        with_scope(|| {
            result["output_publication"]["status"] = json!("NOT_STARTED_UPSTREAM_FAILURE")
        });
        return result;
    }
    let started = Instant::now();
    let path = checked_path(&result, root).await;
    timing(&mut result, TIMERS[0], started);
    let path = match path {
        Ok(v) => v,
        Err(e) => return failure(result, "OUTPUT_PATH_INVALID", "path_validate", e),
    };
    let key = with_scope(|| {
        format!(
            "{}/output/{}",
            prefix,
            path.file_name().unwrap().to_string_lossy()
        )
    });
    with_scope(|| result["output_publication"]["destination"] = json!({"bucket":bucket,"key":key}));
    let started = Instant::now();
    let bytes = read(path).await;
    timing(&mut result, TIMERS[1], started);
    let bytes = match bytes {
        Ok(v) => v,
        Err(e) => return failure(result, "OUTPUT_LOCAL_READ_FAILURE", "local_read", e),
    };
    let started = Instant::now();
    let identity = check_source(&result, &bytes);
    timing(&mut result, TIMERS[2], started);
    if let Err(e) = identity {
        return failure(
            result,
            "OUTPUT_SOURCE_IDENTITY_MISMATCH",
            "source_verify",
            e,
        );
    }
    let started = Instant::now();
    let receipt = upload(with_scope(|| key.clone()), bytes).await;
    timing(&mut result, TIMERS[3], started);
    let receipt = match receipt {
        Ok(v) => v,
        Err(e) => {
            return failure(
                result,
                "OUTPUT_UPLOAD_OR_VERIFICATION_FAILURE",
                "upload_verify",
                e,
            )
        }
    };
    let _final_scope = AllocationScope::enter();
    // Retain even a malformed receipt for diagnosis, but do not publish it as an
    // accepted artifact for the controller to mirror.
    result["output_publication"]["returned_receipt"] = receipt.clone();
    let started = Instant::now();
    let checked = check_receipt(&result, &receipt, bucket, &key);
    timing(&mut result, TIMERS[4], started);
    if let Err(e) = checked {
        return failure(result, "OUTPUT_RECEIPT_INVALID", "receipt_validate", e);
    }
    result["output_artifact"] = receipt;
    result["output_success"] = json!(true);
    result["output_publication"]["status"] = json!("VERIFIED");
    result
}

#[cfg(test)]
mod tests {
    use super::*;
    struct Fixture {
        root: PathBuf,
        result: Value,
    }
    impl Fixture {
        fn new() -> Self {
            let root =
                std::env::temp_dir().join(format!("output-publication-{}", uuid::Uuid::new_v4()));
            std::fs::create_dir(&root).unwrap();
            let bytes = b"validated output";
            let path = root.join("fixture.arrow");
            std::fs::write(&path, bytes).unwrap();
            Self {
                root,
                result: json!({"cell":{"kind":"output","format":"ipc"},"query_success":true,
                "correctness_success":true,"correctness":{"fixture":"passed"},"fixture_digest":{"digest":"retained"},
                "nodes":[{"node_id":0,"metrics":[{"native_name":"elapsed_compute","value":"123"}]}],
                "feature_snapshots":{"postplan":{"plan":"original"}},"pre_collection_artifact":{"key":"pre-collection"},
                "stages_ns":{"fixture_prepare_collect_ns":7,"encode_in_memory_ns":9},
                "artifact":{"path":path,"sha256":sha256(bytes),"bytes":bytes.len(),"format":"ipc"},"failure":null}),
            }
        }
    }
    impl Drop for Fixture {
        fn drop(&mut self) {
            let _ = std::fs::remove_dir_all(&self.root);
        }
    }
    fn preserved(before: &Value, after: &Value) {
        for key in [
            "query_success",
            "correctness_success",
            "correctness",
            "fixture_digest",
            "nodes",
            "feature_snapshots",
            "pre_collection_artifact",
            "artifact",
        ] {
            assert_eq!(before[key], after[key], "{key}");
        }
        for (key, value) in before["stages_ns"].as_object().unwrap() {
            assert_eq!(*value, after["stages_ns"][key]);
        }
        assert_eq!(after["output_capture_contract"], CONTRACT);
        for name in TIMERS {
            match after["output_publication"]["stage_availability"][name].as_str() {
                Some("MEASURED") => assert!(after["stages_ns"][name].as_u64().is_some()),
                Some("NOT_STARTED") => assert!(after["stages_ns"].get(name).is_none()),
                _ => panic!("missing availability"),
            }
        }
    }
    fn verified(key: String, bytes: Vec<u8>) -> Value {
        json!({"bucket":"bucket","key":key,"sha256":sha256(&bytes),"bytes":bytes.len(),"verification_sha256":sha256(&bytes),"verification_bytes":bytes.len(),"outcome":"VERIFIED","verification":"FULL_DOWNLOAD_SHA256_MATCH"})
    }
    async fn no_upload(_: String, _: Vec<u8>) -> Result<Value> {
        panic!("upload must not start")
    }
    #[tokio::test]
    async fn publication_success_preserves_completed_result_and_independent_correctness() {
        let f = Fixture::new();
        let result = publish(
            f.result.clone(),
            &f.root,
            "bucket",
            "prefix",
            |key, bytes| async { Ok(verified(key, bytes)) },
        )
        .await;
        preserved(&f.result, &result);
        assert_eq!(result["output_success"], true);
        assert_eq!(result["output_publication"]["status"], "VERIFIED");
        assert!(TIMERS.iter().all(|n| result["stages_ns"][*n].is_u64()));
        let mut wrong = f.result.clone();
        wrong["correctness_success"] = json!(false);
        let result = publish(
            wrong.clone(),
            &f.root,
            "bucket",
            "prefix",
            |key, bytes| async { Ok(verified(key, bytes)) },
        )
        .await;
        preserved(&wrong, &result);
        assert_eq!(result["output_success"], true);
        assert_eq!(result["correctness_success"], false);
    }
    #[tokio::test]
    async fn publication_missing_and_escaping_paths_preserve_result() {
        let f = Fixture::new();
        for path in [
            Value::Null,
            json!(f.root.join("../fixture.arrow")),
            json!(f.root.join("missing.arrow")),
        ] {
            let mut before = f.result.clone();
            before["artifact"]["path"] = path;
            let result = publish(before.clone(), &f.root, "bucket", "prefix", no_upload).await;
            preserved(&before, &result);
            assert_eq!(
                result["output_publication"]["failure"]["category"],
                "OUTPUT_PATH_INVALID"
            );
            assert!(result["stages_ns"].get("output_local_read_ns").is_none());
        }
        std::fs::remove_file(f.root.join("fixture.arrow")).unwrap();
        let result = publish(f.result.clone(), &f.root, "bucket", "prefix", no_upload).await;
        preserved(&f.result, &result);
        assert_eq!(result["output_success"], false);
    }
    #[cfg(unix)]
    #[tokio::test]
    async fn publication_symlink_rejected() {
        let f = Fixture::new();
        let path = f.root.join("fixture.arrow");
        std::fs::rename(&path, f.root.join("other")).unwrap();
        std::os::unix::fs::symlink(f.root.join("other"), &path).unwrap();
        let result = publish(f.result.clone(), &f.root, "bucket", "prefix", no_upload).await;
        preserved(&f.result, &result);
        assert_eq!(
            result["output_publication"]["failure"]["category"],
            "OUTPUT_PATH_INVALID"
        );
    }
    #[tokio::test]
    async fn publication_read_error_preserves_result_and_failed_timer() {
        let f = Fixture::new();
        let result = publish_with_reader(
            f.result.clone(),
            &f.root,
            "bucket",
            "prefix",
            |_| async { Err(std::io::Error::other("injected read failure")) },
            no_upload,
        )
        .await;
        preserved(&f.result, &result);
        assert_eq!(
            result["output_publication"]["failure"]["category"],
            "OUTPUT_LOCAL_READ_FAILURE"
        );
        assert!(result["stages_ns"]["output_local_read_ns"].is_u64());
        assert!(result["stages_ns"].get("output_source_verify_ns").is_none());
    }
    #[tokio::test]
    async fn publication_source_identity_mismatch_never_uploads() {
        let f = Fixture::new();
        std::fs::write(f.root.join("fixture.arrow"), b"corrupted").unwrap();
        let result = publish(f.result.clone(), &f.root, "bucket", "prefix", no_upload).await;
        preserved(&f.result, &result);
        assert_eq!(
            result["output_publication"]["failure"]["category"],
            "OUTPUT_SOURCE_IDENTITY_MISMATCH"
        );
        assert!(result["stages_ns"].get("output_upload_ns").is_none());
    }
    #[tokio::test]
    async fn publication_upload_and_verification_errors_preserve_native_and_digest() {
        let f = Fixture::new();
        for error in [
            "injected PUT failure",
            "injected full GET verification failure",
        ] {
            let result = publish(
                f.result.clone(),
                &f.root,
                "bucket",
                "prefix",
                move |_, _| async move { Err(anyhow::anyhow!(error)) },
            )
            .await;
            preserved(&f.result, &result);
            assert_eq!(result["output_success"], false);
            assert_eq!(
                result["output_publication"]["failure"]["category"],
                "OUTPUT_UPLOAD_OR_VERIFICATION_FAILURE"
            );
            assert!(result["stages_ns"]["output_upload_ns"].is_u64());
            assert!(result["stages_ns"]
                .get("output_receipt_validate_ns")
                .is_none());
            assert!(result.get("output_artifact").is_none());
        }
    }
    #[tokio::test]
    async fn publication_invalid_receipts_remain_diagnostic_only() {
        let f = Fixture::new();
        for field in [
            "bucket",
            "key",
            "sha256",
            "bytes",
            "verification_sha256",
            "verification_bytes",
            "outcome",
            "verification",
        ] {
            let result = publish(
                f.result.clone(),
                &f.root,
                "bucket",
                "prefix",
                move |key, bytes| async move {
                    let mut value = verified(key, bytes);
                    value[field] = Value::Null;
                    Ok(value)
                },
            )
            .await;
            preserved(&f.result, &result);
            assert_eq!(
                result["output_publication"]["failure"]["category"],
                "OUTPUT_RECEIPT_INVALID"
            );
            assert!(result["output_publication"]["returned_receipt"].is_object());
            assert!(result.get("output_artifact").is_none());
        }
    }
    #[tokio::test]
    async fn publication_upstream_failure_has_no_fabricated_zero_timers() {
        let f = Fixture::new();
        let mut before = f.result.clone();
        before.as_object_mut().unwrap().remove("artifact");
        before["query_success"] = json!(false);
        before["correctness_success"] = json!(false);
        before["failure"] = json!({"category":"ENGINE_MEMORY_EXHAUSTED"});
        let result = publish(before.clone(), &f.root, "bucket", "prefix", no_upload).await;
        preserved(&before, &result);
        assert_eq!(result["failure"], before["failure"]);
        assert_eq!(
            result["output_publication"]["status"],
            "NOT_STARTED_UPSTREAM_FAILURE"
        );
        assert!(TIMERS.iter().all(|n| result["stages_ns"].get(*n).is_none()));
    }
    #[test]
    fn publication_request_contract_is_explicit() {
        assert!(request_contract(true, Some(CONTRACT), Some(CONTRACT)).is_ok());
        assert!(request_contract(false, None, Some(CONTRACT)).is_ok());
        for missing in [None, Some(""), Some("legacy")] {
            assert!(request_contract(true, missing, Some(CONTRACT)).is_err());
            assert!(request_contract(true, Some(CONTRACT), missing).is_err());
        }
        assert!(request_contract(false, Some(CONTRACT), Some(CONTRACT)).is_err());
    }
}
