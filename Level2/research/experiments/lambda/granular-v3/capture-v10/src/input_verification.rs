//! Per-file verification evidence survives ordinary metadata/open/read/hash failures.
use crate::{elapsed, InputFile};
use anyhow::{bail, Context, Result};
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::{
    fs::File,
    io::{self, Read},
    path::Path,
    pin::Pin,
    task::{Context as TaskContext, Poll},
    time::Instant,
};
use tokio::io::{AsyncRead, AsyncReadExt, ReadBuf};

/// Adapts a regular file without a Tokio read buffer or blocking-pool task.
/// Each poll reads into the caller's buffer, retrying interrupted calls;
/// verification therefore occupies the worker while reading, before query work.
struct DirectFileReader(File);

impl AsyncRead for DirectFileReader {
    fn poll_read(
        mut self: Pin<&mut Self>,
        _cx: &mut TaskContext<'_>,
        buffer: &mut ReadBuf<'_>,
    ) -> Poll<io::Result<()>> {
        loop {
            match self.0.read(buffer.initialize_unfilled()) {
                Ok(read) => {
                    buffer.advance(read);
                    return Poll::Ready(Ok(()));
                }
                Err(error) if error.kind() == io::ErrorKind::Interrupted => continue,
                Err(error) => return Poll::Ready(Err(error)),
            }
        }
    }
}
#[derive(Debug)]
pub struct InputVerificationError {
    pub records: Value,
    cause: anyhow::Error,
}
impl std::fmt::Display for InputVerificationError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(f, "{}", self.cause)
    }
}
impl std::error::Error for InputVerificationError {
    fn source(&self) -> Option<&(dyn std::error::Error + 'static)> {
        Some(self.cause.as_ref())
    }
}
fn failure(
    record: &mut Value,
    phase: &str,
    kind: &str,
    os: Option<i32>,
    duration: u64,
    message: String,
) {
    granular_trace::telemetry_allocations(|| {
        record["failure"] = json!({"phase":phase,"kind":kind,"raw_os_error":os,"duration_ns":duration,"message":message,"failed_call_partial_bytes":null});
    });
}
fn retain_open<T>(opened: std::io::Result<T>, record: &mut Value, duration: u64) -> Result<T> {
    match opened {
        Ok(file) => Ok(file),
        Err(error) => {
            failure(
                record,
                "open",
                &granular_trace::telemetry_allocations(|| format!("{:?}", error.kind())),
                error.raw_os_error(),
                duration,
                granular_trace::telemetry_allocations(|| error.to_string()),
            );
            Err(granular_trace::telemetry_allocations(|| {
                anyhow::Error::from(error).context("input verification open")
            }))
        }
    }
}
async fn hash_reader<R: tokio::io::AsyncRead + Unpin>(
    reader: &mut R,
    record: &mut Value,
) -> Result<String> {
    // The buffer crosses read awaits, so allocate it in the worker telemetry
    // heap and retain that allocation until this verification future returns.
    let mut buffer = granular_trace::telemetry_allocations(|| vec![0u8; 1024 * 1024]);
    let mut hasher = Sha256::new();
    let (mut bytes, mut read_ns, mut hash_ns, mut calls) = (0u64, 0u64, 0u64, 0u64);
    loop {
        let start = Instant::now();
        let result = reader.read(&mut buffer).await;
        let duration = elapsed(start);
        calls += 1;
        read_ns += duration;
        granular_trace::telemetry_allocations(|| {
            record["read_ns"] = json!(read_ns);
            record["read_calls"] = json!(calls);
        });
        let n = match result {
            Ok(n) => {
                if let Some(ctx) = granular_trace::current() {
                    ctx.event(
                        "input.verify.read",
                        granular_trace::Outcome::Returned,
                        n as u64,
                        duration,
                    )
                }
                n
            }
            Err(error) => {
                if let Some(ctx) = granular_trace::current() {
                    ctx.event(
                        "input.verify.read",
                        granular_trace::Outcome::Error,
                        0,
                        duration,
                    )
                }
                failure(
                    record,
                    "read",
                    &granular_trace::telemetry_allocations(|| format!("{:?}", error.kind())),
                    error.raw_os_error(),
                    duration,
                    granular_trace::telemetry_allocations(|| error.to_string()),
                );
                return Err(granular_trace::telemetry_allocations(|| {
                    anyhow::Error::from(error).context("input verification read")
                }));
            }
        };
        if n == 0 {
            break;
        }
        bytes += n as u64;
        granular_trace::telemetry_allocations(|| {
            record["bytes"] = json!(bytes);
            record["bytes_read"] = json!(bytes);
        });
        let start = Instant::now();
        {
            let _span = granular_trace::span("input.verify.hash");
            hasher.update(&buffer[..n]);
        }
        hash_ns += elapsed(start);
        granular_trace::telemetry_allocations(|| record["hash_ns"] = json!(hash_ns));
    }
    let start = Instant::now();
    let actual = granular_trace::telemetry_allocations(|| format!("{:x}", hasher.finalize()));
    granular_trace::telemetry_allocations(|| {
        record["hash_finalize_ns"] = json!(elapsed(start));
        record["checksum_complete"] = json!(true);
    });
    Ok(actual)
}
pub async fn verify_declared_inputs(
    root: &Path,
    inputs: &[InputFile],
    expected: &[String],
) -> Result<Value> {
    let (required, mut seen, mut records) = granular_trace::telemetry_allocations(|| {
        (
            expected.iter().map(String::as_str).collect::<Vec<_>>(),
            std::collections::BTreeSet::new(),
            Vec::with_capacity(inputs.len()),
        )
    });
    if inputs.len() != required.len() {
        return Err(granular_trace::telemetry_allocations(|| {
            anyhow::anyhow!("required input count mismatch")
        }));
    }
    for (object_id, f) in inputs.iter().enumerate() {
        if !required.contains(&f.table.as_str())
            || !granular_trace::telemetry_allocations(|| seen.insert(&f.table))
        {
            return Err(granular_trace::telemetry_allocations(|| {
                anyhow::anyhow!("unexpected or duplicate input table")
            }));
        }
        let start = Instant::now();
        let path = granular_trace::telemetry_allocations(|| {
            root.join(format!("{}.parquet", f.table))
        });
        let mut record = granular_trace::telemetry_allocations(
            || json!({"object_id":object_id,"table":f.table,"expected_size_bytes":f.size_bytes,"observed_size_bytes":null,"bytes":0,"bytes_read":0,"expected_sha256":f.sha256,"actual_sha256":null,"checksum_complete":false,"success":false,"metadata_ns":null,"size_check_ns":null,"checksum_compare_ns":null,"open_ns":null,"read_ns":null,"hash_ns":null,"hash_finalize_ns":null,"failure":null}),
        );
        let file_context = granular_trace::current().map(|ctx| {
            ctx.with_ids(granular_trace::Ids {
                file: Some(object_id as u64),
                ..Default::default()
            })
        });
        let future = async {
            let t = Instant::now();
            let metadata = std::fs::metadata(&path);
            let duration = elapsed(t);
            granular_trace::telemetry_allocations(|| record["metadata_ns"] = json!(duration));
            let metadata = match metadata {
                Ok(v) => v,
                Err(error) => {
                    failure(
                        &mut record,
                        "metadata",
                        &granular_trace::telemetry_allocations(|| format!("{:?}", error.kind())),
                        error.raw_os_error(),
                        duration,
                        granular_trace::telemetry_allocations(|| error.to_string()),
                    );
                    return Err(granular_trace::telemetry_allocations(|| {
                        anyhow::Error::from(error).context("input verification metadata")
                    }));
                }
            };
            granular_trace::telemetry_allocations(|| {
                record["observed_size_bytes"] = json!(metadata.len())
            });
            let compare_start = Instant::now();
            let size_matches = metadata.len() == f.size_bytes;
            let compare_ns = elapsed(compare_start);
            granular_trace::telemetry_allocations(|| record["size_check_ns"] = json!(compare_ns));
            if !size_matches {
                failure(
                    &mut record,
                    "size_check",
                    "SIZE_MISMATCH",
                    None,
                    compare_ns,
                    granular_trace::telemetry_allocations(|| format!("size mismatch: {}", f.table)),
                );
                return Err(granular_trace::telemetry_allocations(|| {
                    anyhow::anyhow!("size mismatch: {}", f.table)
                }));
            }
            let t = Instant::now();
            let file = File::open(&path);
            let duration = elapsed(t);
            granular_trace::telemetry_allocations(|| record["open_ns"] = json!(duration));
            let mut file = DirectFileReader(retain_open(file, &mut record, duration)?);
            let actual = hash_reader(&mut file, &mut record).await?;
            granular_trace::telemetry_allocations(|| record["actual_sha256"] = json!(actual));
            let compare_start = Instant::now();
            let checksum_matches = actual == f.sha256;
            let compare_ns = elapsed(compare_start);
            granular_trace::telemetry_allocations(|| {
                record["checksum_compare_ns"] = json!(compare_ns)
            });
            if !checksum_matches {
                failure(
                    &mut record,
                    "checksum_compare",
                    "CHECKSUM_MISMATCH",
                    None,
                    compare_ns,
                    granular_trace::telemetry_allocations(|| {
                        format!("checksum mismatch: {}", f.table)
                    }),
                );
                return Err(granular_trace::telemetry_allocations(|| {
                    anyhow::anyhow!("checksum mismatch: {}", f.table)
                }));
            }
            granular_trace::telemetry_allocations(|| record["success"] = json!(true));
            Ok(())
        };
        let outcome: Result<()> = match &file_context {
            Some(ctx) => ctx.instrument("input.verify.file", future).await,
            None => future.await,
        };
        granular_trace::telemetry_allocations(|| {
            record["duration_ns"] = json!(elapsed(start));
            record["availability"] = json!({"duration_ns":"MEASURED","actual_sha256":if record["checksum_complete"]==true{"MEASURED"}else{"INCOMPLETE"},"not_reached_stage_timers":"null","read_ns":"Sum of synchronous regular-file read-call elapsed values performed directly in the AsyncRead poll, including failed call if any; not pure storage latency","hash_ns":"Sum of synchronous hash updates; finalize retained separately"});
        });
        if let Some(ctx) = file_context {
            granular_trace::telemetry_allocations(|| {
                ctx.metadata_ref(format_args!("input-verification-{}", f.table), &record)
            })
        }
        granular_trace::telemetry_allocations(|| records.push(record));
        if let Err(cause) = outcome {
            return Err(granular_trace::telemetry_allocations(|| -> anyhow::Error {
                InputVerificationError {
                    records: json!(records),
                    cause,
                }
                .into()
            }));
        }
    }
    Ok(granular_trace::telemetry_allocations(|| json!(records)))
}
#[cfg(test)]
mod tests {
    use super::*;
    use std::{
        pin::Pin,
        task::{Context as Cx, Poll},
    };
    fn input(bytes: &[u8]) -> InputFile {
        serde_json::from_value(json!({"table":"fixture","key":"fixture","size_bytes":bytes.len(),"sha256":crate::sha256(bytes),"rows":1,"columns":1,"version_id":null})).unwrap()
    }
    fn dir() -> std::path::PathBuf {
        let p = std::env::temp_dir().join(format!("verify-input-{}", uuid::Uuid::new_v4()));
        std::fs::create_dir(&p).unwrap();
        p
    }
    fn retained(e: anyhow::Error) -> Value {
        e.downcast_ref::<InputVerificationError>()
            .unwrap()
            .records
            .clone()
    }
    #[test]
    fn injected_open_failure_keeps_native_type_and_unreached_fields() {
        let mut record = json!({"read_ns":null,"actual_sha256":null,"bytes_read":0});
        let clock = Instant::now();
        let duration = elapsed(clock);
        let error = retain_open::<File>(
            Err(std::io::Error::from_raw_os_error(13)),
            &mut record,
            duration,
        )
        .unwrap_err();
        assert!(error.downcast_ref::<std::io::Error>().is_some());
        assert_eq!(record["failure"]["phase"], "open");
        assert_eq!(record["failure"]["raw_os_error"], 13);
        assert_eq!(record["failure"]["duration_ns"], duration);
        assert!(record["read_ns"].is_null());
        assert!(record["actual_sha256"].is_null());
    }
    #[tokio::test]
    async fn success_missing_size_and_checksum_keep_evidence() {
        let p = dir();
        let f = input(b"abc");
        let tables = vec!["fixture".into()];
        let missing = retained(
            verify_declared_inputs(&p, &[f.clone()], &tables)
                .await
                .unwrap_err(),
        );
        assert_eq!(missing[0]["failure"]["phase"], "metadata");
        assert!(missing[0]["open_ns"].is_null());
        assert!(missing[0]["read_ns"].is_null());
        assert!(missing[0]["actual_sha256"].is_null());
        std::fs::write(p.join("fixture.parquet"), b"ab").unwrap();
        let size = retained(
            verify_declared_inputs(&p, &[f.clone()], &tables)
                .await
                .unwrap_err(),
        );
        assert_eq!(size[0]["failure"]["kind"], "SIZE_MISMATCH");
        assert_eq!(size[0]["observed_size_bytes"], 2);
        assert!(size[0]["open_ns"].is_null());
        std::fs::write(p.join("fixture.parquet"), b"abd").unwrap();
        let wrong = retained(
            verify_declared_inputs(&p, &[f.clone()], &tables)
                .await
                .unwrap_err(),
        );
        assert_eq!(wrong[0]["failure"]["kind"], "CHECKSUM_MISMATCH");
        assert_eq!(wrong[0]["checksum_complete"], true);
        assert_eq!(wrong[0]["actual_sha256"], crate::sha256(b"abd"));
        std::fs::write(p.join("fixture.parquet"), b"abc").unwrap();
        let ok = verify_declared_inputs(&p, &[f], &tables).await.unwrap();
        assert_eq!(ok[0]["success"], true);
        assert_eq!(ok[0]["bytes_read"], 3);
        assert!(ok[0]["failure"].is_null());
        std::fs::remove_dir_all(p).unwrap();
    }
    struct BrokenReader {
        sent: bool,
    }
    impl tokio::io::AsyncRead for BrokenReader {
        fn poll_read(
            mut self: Pin<&mut Self>,
            _: &mut Cx<'_>,
            b: &mut tokio::io::ReadBuf<'_>,
        ) -> Poll<std::io::Result<()>> {
            if self.sent {
                Poll::Ready(Err(std::io::Error::new(
                    std::io::ErrorKind::UnexpectedEof,
                    "fault",
                )))
            } else {
                self.sent = true;
                b.put_slice(b"abc");
                Poll::Ready(Ok(()))
            }
        }
    }
    #[tokio::test]
    async fn failed_read_retains_prefix_without_fake_checksum() {
        let mut r = BrokenReader { sent: false };
        let mut v = json!({"actual_sha256":null,"checksum_complete":false,"hash_finalize_ns":null});
        assert!(hash_reader(&mut r, &mut v).await.is_err());
        assert_eq!(v["bytes_read"], 3);
        assert_eq!(v["read_calls"], 2);
        assert_eq!(v["failure"]["kind"], "UnexpectedEof");
        assert!(v["failure"]["duration_ns"].is_u64());
        assert!(v["actual_sha256"].is_null());
        assert_eq!(v["checksum_complete"], false);
        assert!(v["hash_finalize_ns"].is_null());
    }

    #[tokio::test]
    async fn direct_file_reader_reads_partial_buffers_through_eof() {
        let p = dir().join("input.parquet");
        std::fs::write(&p, b"abcdefg").unwrap();
        let metadata = std::fs::metadata(&p).unwrap();
        assert!(metadata.is_file());

        let file = File::open(&p).unwrap();
        let mut reader = DirectFileReader(file);
        let mut output = [0u8; 3];
        let mut contents = Vec::new();
        let mut calls = 0;
        loop {
            let read = reader.read(&mut output).await.unwrap();
            calls += 1;
            if read == 0 {
                break;
            }
            contents.extend_from_slice(&output[..read]);
        }

        assert_eq!(contents, b"abcdefg");
        assert_eq!(calls, 4); // three partial reads and one EOF read
        std::fs::remove_file(&p).unwrap();
        std::fs::remove_dir_all(p.parent().unwrap()).unwrap();
    }
}
