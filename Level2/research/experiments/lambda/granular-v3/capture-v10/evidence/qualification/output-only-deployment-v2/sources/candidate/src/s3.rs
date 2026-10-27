use crate::{elapsed, InputFile};
use anyhow::{Context, Result};
use aws_sdk_s3::{
    config::{
        interceptors::{
            BeforeDeserializationInterceptorContextRef, BeforeTransmitInterceptorContextRef,
            FinalizerInterceptorContextRef,
        },
        ConfigBag, Intercept, RuntimeComponents,
    },
    Client,
};
use base64::Engine as _;
use granular_trace::{Ids, Outcome, TraceContext};
use serde::Serialize;
use serde_json::{json, Value};
use std::{
    path::Path,
    sync::{
        atomic::{AtomicUsize, Ordering},
        Arc, Mutex,
    },
    time::Instant,
};
use telemetry_fixed_heap::AllocationScope;
use tokio::io::{AsyncReadExt, AsyncWriteExt};
type BoxError = Box<dyn std::error::Error + Send + Sync>;

/// Charge synchronous telemetry construction to the recorder heap without
/// carrying a non-Send allocation scope across an async suspension point.
#[inline]
fn telemetry_scope<T>(f: impl FnOnce() -> T) -> T {
    let _scope = AllocationScope::enter();
    f()
}
/// Allowlisted request identity only. Query strings, credentials, signatures,
/// tokens and the original Authorization header are never copied into output.
/// This function is also used by the nonrecursive collector request observer.
pub fn safe_request_metadata(uri: &str, authorization: Option<&str>) -> Value {
    serde_json::to_value(safe_request_metadata_view(uri, authorization))
        .expect("safe request metadata serializes")
}

#[derive(Serialize)]
struct EndpointMetadata<'a> {
    status: &'static str,
    #[serde(skip_serializing_if = "Option::is_none")]
    scheme: Option<&'a str>,
    #[serde(skip_serializing_if = "Option::is_none")]
    authority: Option<&'a str>,
    #[serde(skip_serializing_if = "Option::is_none")]
    path: Option<&'a str>,
}
#[derive(Serialize)]
struct SigningMetadata<'a> {
    status: &'static str,
    #[serde(skip_serializing_if = "Option::is_none")]
    algorithm: Option<&'static str>,
    #[serde(skip_serializing_if = "Option::is_none")]
    date: Option<&'a str>,
    #[serde(skip_serializing_if = "Option::is_none")]
    region: Option<&'a str>,
    #[serde(skip_serializing_if = "Option::is_none")]
    service: Option<&'a str>,
    #[serde(skip_serializing_if = "Option::is_none")]
    scope: Option<Scope<'a>>,
}
struct Scope<'a>(&'a str, &'a str, &'a str);
impl Serialize for Scope<'_> {
    fn serialize<S: serde::Serializer>(&self, serializer: S) -> Result<S::Ok, S::Error> {
        let mut bytes = [0u8; 150];
        let mut len = 0;
        for part in [self.0, self.1, self.2, "aws4_request"] {
            if len != 0 {
                bytes[len] = b'/';
                len += 1;
            }
            bytes[len..len + part.len()].copy_from_slice(part.as_bytes());
            len += part.len();
        }
        serializer.serialize_str(std::str::from_utf8(&bytes[..len]).expect("ASCII scope"))
    }
}
#[derive(Serialize)]
struct SafeRequestMetadata<'a> {
    schema_version: u8,
    endpoint: EndpointMetadata<'a>,
    signing: SigningMetadata<'a>,
    omitted: &'static str,
}
fn safe_request_metadata_view<'a>(
    uri: &'a str,
    authorization: Option<&'a str>,
) -> SafeRequestMetadata<'a> {
    let endpoint = if uri.len() > 8192 || uri.chars().any(char::is_control) {
        EndpointMetadata {
            status: "INVALID_OR_OVERSIZED_URI",
            scheme: None,
            authority: None,
            path: None,
        }
    } else {
        let without_query = uri.split(['?', '#']).next().unwrap_or("");
        match without_query.split_once("://") {
            Some((scheme, rest)) if matches!(scheme, "http" | "https") => {
                let (authority, path) = rest
                    .find('/')
                    .map_or((rest, "/"), |slash| (&rest[..slash], &rest[slash..]));
                let safe_authority = !authority.is_empty()
                    && authority.len() <= 512
                    && authority
                        .bytes()
                        .all(|c| c.is_ascii_alphanumeric() || b"-.:[]".contains(&c));
                if safe_authority {
                    EndpointMetadata {
                        status: "AVAILABLE",
                        scheme: Some(scheme),
                        authority: Some(authority),
                        path: Some(path),
                    }
                } else {
                    EndpointMetadata {
                        status: "INVALID_OR_USERINFO_AUTHORITY",
                        scheme: None,
                        authority: None,
                        path: None,
                    }
                }
            }
            _ => EndpointMetadata {
                status: "UNAVAILABLE_ABSOLUTE_HTTP_URI",
                scheme: None,
                authority: None,
                path: None,
            },
        }
    };
    let signing = signing_metadata(authorization);
    SafeRequestMetadata {
        schema_version: 1,
        endpoint,
        signing,
        omitted: "query,fragment,userinfo,AccessKeyId,signature,security_token,raw_authorization",
    }
}
fn signing_metadata(header: Option<&str>) -> SigningMetadata<'_> {
    let invalid = |status| SigningMetadata {
        status,
        algorithm: None,
        date: None,
        region: None,
        service: None,
        scope: None,
    };
    let Some(header) = header else {
        return invalid("NOT_AVAILABLE_AT_HOOK");
    };
    if header.len() > 4096 || header.chars().any(char::is_control) {
        return invalid("INVALID_OR_OVERSIZED_AUTHORIZATION");
    }
    let Some(fields) = header.strip_prefix("AWS4-HMAC-SHA256 ") else {
        return invalid("UNSUPPORTED_SIGNING_ALGORITHM");
    };
    let mut credential = None;
    for part in fields.split(',') {
        if let Some(value) = part.trim().strip_prefix("Credential=") {
            if credential.replace(value).is_some() {
                return invalid("INVALID_CREDENTIAL_SCOPE");
            }
        }
    }
    let Some(credential) = credential else {
        return invalid("INVALID_CREDENTIAL_SCOPE");
    };
    let mut parts = credential.split('/');
    let (Some(access_key), Some(date), Some(region), Some(service), Some(terminator)) = (
        parts.next(),
        parts.next(),
        parts.next(),
        parts.next(),
        parts.next(),
    ) else {
        return invalid("INVALID_CREDENTIAL_SCOPE");
    };
    let valid_component = |text: &str| {
        !text.is_empty()
            && text.len() <= 63
            && text
                .bytes()
                .all(|c| c.is_ascii_lowercase() || c.is_ascii_digit() || c == b'-')
    };
    if parts.next().is_some()
        || access_key.is_empty()
        || date.len() != 8
        || !date.bytes().all(|c| c.is_ascii_digit())
        || !valid_component(region)
        || !valid_component(service)
        || terminator != "aws4_request"
    {
        return invalid("INVALID_CREDENTIAL_SCOPE");
    }
    SigningMetadata {
        status: "AVAILABLE",
        algorithm: Some("AWS4-HMAC-SHA256"),
        date: Some(date),
        region: Some(region),
        service: Some(service),
        scope: Some(Scope(date, region, service)),
    }
}

struct AttemptTrace {
    ctx: TraceContext,
    state: Arc<Mutex<(u64, Option<Instant>)>>,
}
#[derive(Serialize)]
struct SigningAttemptMetadata<'a> {
    hook: &'static str,
    attempt: u64,
    method: &'a str,
    request: SafeRequestMetadata<'a>,
    timing_semantics: &'static str,
}
#[derive(Serialize)]
struct AttemptResponseMetadata<'a> {
    http_status: u16,
    request_id: Option<&'a str>,
    extended_request_id: Option<&'a str>,
}
#[derive(Serialize)]
struct OutputObjectMetadata<'a> {
    bucket: &'a str,
    key: &'a str,
    role: &'static str,
    bytes: usize,
    sha256: &'a str,
}
impl std::fmt::Debug for AttemptTrace {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.write_str("GranularS3AttemptTrace")
    }
}
impl Intercept for AttemptTrace {
    fn name(&self) -> &'static str {
        "GranularS3AttemptTrace"
    }
    fn read_before_attempt(
        &self,
        _: &BeforeTransmitInterceptorContextRef<'_>,
        _: &RuntimeComponents,
        _: &mut ConfigBag,
    ) -> Result<(), BoxError> {
        let mut s = self.state.lock().unwrap();
        s.0 += 1;
        s.1 = Some(Instant::now());
        self.ctx
            .event("s3.sdk.attempt.start", Outcome::Returned, s.0, 0);
        Ok(())
    }
    fn read_before_signing(
        &self,
        _: &BeforeTransmitInterceptorContextRef<'_>,
        _: &RuntimeComponents,
        _: &mut ConfigBag,
    ) -> Result<(), BoxError> {
        let attempt = self.state.lock().unwrap().0;
        self.ctx
            .event("s3.sdk.before_signing", Outcome::Returned, attempt, 0);
        Ok(())
    }
    fn read_after_signing(
        &self,
        c: &BeforeTransmitInterceptorContextRef<'_>,
        _: &RuntimeComponents,
        _: &mut ConfigBag,
    ) -> Result<(), BoxError> {
        let attempt = self.state.lock().unwrap().0;
        self.ctx
            .event("s3.sdk.after_signing", Outcome::Returned, attempt, 0);
        self.ctx.metadata_ref(
            format_args!("sdk-request-{attempt}-file-{:?}-task-{:?}", self.ctx.ids().file, self.ctx.ids().task),
            &SigningAttemptMetadata {
                hook: "after_signing",
                attempt,
                method: c.request().method(),
                request: safe_request_metadata_view(
                    c.request().uri(),
                    c.request().headers().get("authorization"),
                ),
                timing_semantics: "Hook timestamps bracket SDK signing phase; not isolated cryptographic CPU time.",
            },
        );
        Ok(())
    }
    fn read_before_transmit(
        &self,
        _: &BeforeTransmitInterceptorContextRef<'_>,
        _: &RuntimeComponents,
        _: &mut ConfigBag,
    ) -> Result<(), BoxError> {
        self.ctx.event("s3.sdk.transmit", Outcome::Returned, 0, 0);
        Ok(())
    }
    fn read_before_deserialization(
        &self,
        c: &BeforeDeserializationInterceptorContextRef<'_>,
        _: &RuntimeComponents,
        _: &mut ConfigBag,
    ) -> Result<(), BoxError> {
        self.ctx.event(
            "s3.sdk.headers",
            Outcome::Returned,
            c.response().status().as_u16() as u64,
            0,
        );
        Ok(())
    }
    fn read_after_attempt(
        &self,
        c: &FinalizerInterceptorContextRef<'_>,
        _: &RuntimeComponents,
        _: &mut ConfigBag,
    ) -> Result<(), BoxError> {
        let s = self.state.lock().unwrap();
        self.ctx.event(
            "s3.sdk.attempt.end",
            if c.output_or_error().is_some_and(|r| r.is_ok()) {
                Outcome::Ok
            } else {
                Outcome::Error
            },
            s.0,
            s.1.map(elapsed).unwrap_or(0),
        );
        if let Some(r) = c.response() {
            self.ctx.metadata_ref(
                format_args!(
                    "sdk-attempt-{}-file-{:?}-task-{:?}",
                    s.0,
                    self.ctx.ids().file,
                    self.ctx.ids().task
                ),
                &AttemptResponseMetadata {
                    http_status: r.status().as_u16(),
                    request_id: r.headers().get("x-amz-request-id"),
                    extended_request_id: r.headers().get("x-amz-id-2"),
                },
            );
        }
        Ok(())
    }
}

/// Preserve every returned checksum variant from the pinned aws-sdk-s3 1.146.1.
fn input_response_metadata(o: &aws_sdk_s3::operation::get_object::GetObjectOutput) -> Value {
    telemetry_scope(|| {
        json!({"etag":o.e_tag(),"version_id":o.version_id(),"content_length":o.content_length(),
        "checksum_crc32":o.checksum_crc32(),"checksum_crc32_c":o.checksum_crc32_c(),
        "checksum_crc64_nvme":o.checksum_crc64_nvme(),"checksum_sha1":o.checksum_sha1(),
        "checksum_sha256":o.checksum_sha256(),"checksum_sha512":o.checksum_sha512(),
        "checksum_md5":o.checksum_md5(),"checksum_xxhash64":o.checksum_xxhash64(),
        "checksum_xxhash3":o.checksum_xxhash3(),"checksum_xxhash128":o.checksum_xxhash128(),
        "checksum_type":o.checksum_type().map(|v|v.as_str()),
        "checksum_semantics":"Exact returned SDK metadata; null means not returned. Independent whole-file SHA256 remains a separate verification."})
    })
}
fn input_io_failure(
    record: &mut Value,
    phase: &str,
    kind: &str,
    os: Option<i32>,
    message: String,
    duration: u64,
    attempted: Option<u64>,
) {
    telemetry_scope(|| {
        record["failure"] = json!({"phase":phase,"kind":kind,"raw_os_error":os,"message":message,
        "duration_ns":duration,"attempted_bytes":attempted,"failed_call_partial_bytes":null,
        "partial_byte_semantics":"The read/write_all error API does not expose bytes transferred within the failed call. Successful prefix counts remain exact."})
    });
}
async fn copy_input_body<R, W>(
    reader: &mut R,
    file: &mut W,
    ctx: &TraceContext,
    record: &mut Value,
    read_timeout: std::time::Duration,
) -> Result<()>
where
    R: tokio::io::AsyncRead + Unpin,
    W: tokio::io::AsyncWrite + Unpin,
{
    let mut buffer = vec![0u8; 64 * 1024];
    let (mut read_bytes, mut written, mut chunks, mut read_ns, mut write_ns, mut reads, mut writes) =
        (0u64, 0u64, 0u64, 0u64, 0u64, 0u64, 0u64);
    telemetry_scope(|| {
        record["body_read_ns"] = Value::Null;
        record["local_write_ns"] = Value::Null;
    });
    loop {
        let start = Instant::now();
        let result = tokio::time::timeout(read_timeout, reader.read(&mut buffer)).await;
        let duration = elapsed(start);
        reads += 1;
        read_ns += duration;
        telemetry_scope(|| {
            record["body_read_calls"] = json!(reads);
            record["body_read_ns"] = json!(read_ns);
        });
        let n = match result {
            Ok(Ok(n)) => {
                ctx.event("s3.body.read", Outcome::Returned, n as u64, duration);
                n
            }
            Ok(Err(error)) => {
                ctx.event("s3.body.read", Outcome::Error, 0, duration);
                input_io_failure(
                    record,
                    "body_read",
                    &telemetry_scope(|| format!("{:?}", error.kind())),
                    error.raw_os_error(),
                    telemetry_scope(|| error.to_string()),
                    duration,
                    None,
                );
                return Err(error).context("S3 body read");
            }
            Err(error) => {
                ctx.event("s3.body.read", Outcome::Error, 0, duration);
                input_io_failure(
                    record,
                    "body_read",
                    "TIMEOUT",
                    None,
                    telemetry_scope(|| error.to_string()),
                    duration,
                    None,
                );
                return Err(error).context("S3 body-read timeout");
            }
        };
        if n == 0 {
            break;
        }
        read_bytes += n as u64;
        telemetry_scope(|| record["bytes"] = json!(read_bytes));
        let start = Instant::now();
        let result = file.write_all(&buffer[..n]).await;
        let duration = elapsed(start);
        writes += 1;
        write_ns += duration;
        telemetry_scope(|| {
            record["local_write_calls"] = json!(writes);
            record["local_write_ns"] = json!(write_ns);
        });
        match result {
            Ok(()) => {
                written += n as u64;
                chunks += 1;
                telemetry_scope(|| {
                    record["written_bytes"] = json!(written);
                    record["chunks"] = json!(chunks);
                });
                ctx.event("s3.local.write", Outcome::Ok, n as u64, duration)
            }
            Err(error) => {
                ctx.event("s3.local.write", Outcome::Error, n as u64, duration);
                input_io_failure(
                    record,
                    "local_write",
                    &telemetry_scope(|| format!("{:?}", error.kind())),
                    error.raw_os_error(),
                    telemetry_scope(|| error.to_string()),
                    duration,
                    Some(n as u64),
                );
                return Err(error).context("local destination write");
            }
        }
    }
    let start = Instant::now();
    let result = crate::traced("s3.local.flush", file.flush()).await;
    let duration = elapsed(start);
    telemetry_scope(|| record["local_flush_ns"] = json!(duration));
    ctx.event(
        "s3.local.flush.result",
        if result.is_ok() {
            Outcome::Ok
        } else {
            Outcome::Error
        },
        written,
        duration,
    );
    if let Err(error) = result {
        input_io_failure(
            record,
            "local_flush",
            &telemetry_scope(|| format!("{:?}", error.kind())),
            error.raw_os_error(),
            telemetry_scope(|| error.to_string()),
            duration,
            None,
        );
        return Err(error).context("local destination flush");
    }
    Ok(())
}

pub async fn download(
    client: &Client,
    bucket: &str,
    files: &[InputFile],
    root: &Path,
    trace: &TraceContext,
) -> Result<Value> {
    let total = Instant::now();
    let active = telemetry_scope(|| Arc::new(AtomicUsize::new(0)));
    let peak = telemetry_scope(|| Arc::new(AtomicUsize::new(0)));
    let sem = telemetry_scope(|| Arc::new(tokio::sync::Semaphore::new(2)));
    let mut tasks = tokio::task::JoinSet::new();
    for (id, input) in files.iter().enumerate() {
        let input = telemetry_scope(|| input.clone());
        let (client, bucket, root, sem, active, peak) = telemetry_scope(|| {
            (
                client.clone(),
                bucket.to_string(),
                root.to_path_buf(),
                sem.clone(),
                active.clone(),
                peak.clone(),
            )
        });
        let ctx = telemetry_scope(|| {
            trace.with_ids(Ids {
                file: Some(id as u64),
                ..Default::default()
            })
        });
        let taskctx = telemetry_scope(|| ctx.clone());
        // Charge task storage and instrumentation at construction. The future's
        // later I/O polls run without an allocation guard.
        telemetry_scope(|| {
            tasks.spawn(ctx.instrument("s3.object",async move{
            let ctx=taskctx;let start=Instant::now();let wait=Instant::now();let _permit=sem.acquire_owned().await?;let queue_ns=elapsed(wait);
            let n=active.fetch_add(1,Ordering::SeqCst)+1;peak.fetch_max(n,Ordering::SeqCst);ctx.event("s3.semaphore.acquired",Outcome::Ok,queue_ns,0);
            let mut record=telemetry_scope(|| json!({"object_id":id,"bucket":bucket,"key":input.key,"expected_version_id":input.version_id,"expected_size_bytes":input.size_bytes,"expected_sha256":input.sha256,"queue_wait_ns":queue_ns,"role":"input","bytes":0,"written_bytes":0,"chunks":0,"body_read_ns":null,"local_create_ns":null,"local_write_ns":null,"local_flush_ns":null,"failure":null}));
            let outcome:Result<()>=async{
                let t=Instant::now();let state=telemetry_scope(|| Arc::new(Mutex::new((0,None))));let request=client.get_object().bucket(&bucket).key(&input.key).set_version_id(input.version_id.clone());let request=telemetry_scope(|| request.customize().interceptor(AttemptTrace{ctx:ctx.clone(),state}));let output=request.send().await;let duration=elapsed(t);telemetry_scope(|| record["headers_ns"]=json!(duration));
                let output=match output{Ok(v)=>v,Err(error)=>{telemetry_scope(|| record["failure"]=json!({"phase":"get_object_headers","kind":"SDK_ERROR","duration_ns":duration,"message":error.to_string(),"failed_call_partial_bytes":null}));return Err(error.into())}};
                let metadata=input_response_metadata(&output);
                telemetry_scope(|| for(key,value)in metadata.as_object().expect("metadata object"){record[key]=value.clone()});
                let path=root.join(format!("{}.parquet",input.table));let t=Instant::now();let opened=crate::traced("s3.local.create",tokio::fs::File::create(&path)).await;let duration=elapsed(t);telemetry_scope(|| record["local_create_ns"]=json!(duration));
                ctx.event("s3.local.create.result",if opened.is_ok(){Outcome::Ok}else{Outcome::Error},0,duration);
                let mut file=match opened{Ok(v)=>v,Err(error)=>{input_io_failure(&mut record,"local_create",&telemetry_scope(|| format!("{:?}",error.kind())),error.raw_os_error(),telemetry_scope(|| error.to_string()),duration,None);return Err(error).context("local destination create")}};
                let mut reader=output.body.into_async_read();copy_input_body(&mut reader,&mut file,&ctx,&mut record,std::time::Duration::from_secs(30)).await?;
                drop(file);ctx.event("s3.local.close",Outcome::Ok,record["written_bytes"].as_u64().unwrap_or(0),record["chunks"].as_u64().unwrap_or(0));Ok(())
            }.await;
            active.fetch_sub(1,Ordering::SeqCst);telemetry_scope(|| {record["duration_ns"]=json!(elapsed(start));record["success"]=json!(outcome.is_ok());});
            if let Err(error)=outcome{telemetry_scope(|| record["error"]=json!(format!("{error:#}")));if let Some(failure)=record.get("failure"){ctx.metadata_ref(format_args!("s3-input-failure-{id}"),failure);}}
            Ok::<Value,anyhow::Error>(record)
        }))
        });
    }
    let mut records = telemetry_scope(Vec::new);
    while let Some(result) = tasks.join_next().await {
        let record = telemetry_scope(|| match result {
            Ok(Ok(v)) => v,
            Ok(Err(e)) => json!({"success":false,"error":e.to_string()}),
            Err(e) => json!({"success":false,"error":e.to_string(),"task_failed":true}),
        });
        telemetry_scope(|| records.push(record))
    }
    Ok(telemetry_scope(
        || json!({"objects":records,"success":records.iter().all(|r|r["success"]==true),"makespan_ns":elapsed(total),"configured_concurrency":2,"maximum_observed_concurrency":peak.load(Ordering::SeqCst),"total_transferred_bytes":records.iter().filter_map(|r|r["bytes"].as_u64()).sum::<u64>()}),
    ))
}

/// Stream one explicitly versioned or content-addressed Arrow fixture to an
/// exclusive local file. Both modes require If-Match ETag plus full length/SHA checks.
pub async fn download_output_fixture(
    client: &Client,
    bucket: &str,
    key: &str,
    version_id: Option<&str>,
    version_state: &str,
    storage_identity_mode: &str,
    etag: &str,
    path: &Path,
    expected_bytes: u64,
    expected_sha256: &str,
    trace: &TraceContext,
) -> Result<Value> {
    anyhow::ensure!(expected_bytes > 0 && expected_bytes <= 64 * 1024 * 1024,
        "OUTPUT_FIXTURE_SIZE_OUTSIDE_CAP");
    let valid_version = match (storage_identity_mode, version_state, version_id) {
        ("VERSION_PINNED", "VERSIONED", Some(value)) => !value.is_empty() && value != "null" && value.len() <= 1024,
        ("UNVERSIONED_CONTENT_ADDRESSED", "UNVERSIONED", None) => true,
        ("UNVERSIONED_CONTENT_ADDRESSED", "NULL_VERSION", Some("null")) => true,
        _ => false,
    };
    anyhow::ensure!(valid_version && !etag.is_empty() && etag.len() <= 1024,
        "OUTPUT_FIXTURE_STORAGE_IDENTITY_INVALID");
    anyhow::ensure!(expected_sha256.len() == 64
        && expected_sha256.bytes().all(|b| b.is_ascii_hexdigit() && !b.is_ascii_uppercase()),
        "OUTPUT_FIXTURE_SHA256_INVALID");
    let started = Instant::now();
    let state = telemetry_scope(|| Arc::new(Mutex::new((0, None))));
    use sha2::Digest;
    let request = client.get_object().bucket(bucket).key(key)
        .set_version_id(version_id.map(str::to_owned)).if_match(etag);
    let request = telemetry_scope(|| request.customize().interceptor(AttemptTrace {
        ctx: trace.clone(), state,
    }));
    let response = request.send().await?;
    let response_version = response.version_id();
    anyhow::ensure!(response_version == version_id, "OUTPUT_FIXTURE_VERSION_RESPONSE_MISMATCH");
    anyhow::ensure!(response.e_tag() == Some(etag), "OUTPUT_FIXTURE_ETAG_RESPONSE_MISMATCH");
    anyhow::ensure!(response.content_range().is_none(), "OUTPUT_FIXTURE_NOT_COMPLETE_OBJECT_GET");
    anyhow::ensure!(response.content_length() == Some(expected_bytes as i64),
        "OUTPUT_FIXTURE_CONTENT_LENGTH_MISMATCH");
    let mut file = tokio::fs::OpenOptions::new().write(true).create_new(true).open(path).await?;
    let mut reader = response.body.into_async_read();
    let mut buffer = [0u8; 64 * 1024];
    let mut hasher = sha2::Sha256::new();
    let mut bytes = 0u64;
    let mut read_ns = 0u64;
    let mut write_ns = 0u64;
    loop {
        let t = Instant::now();
        let n = tokio::time::timeout(std::time::Duration::from_secs(30), reader.read(&mut buffer)).await??;
        let elapsed_read = elapsed(t);
        read_ns = read_ns.saturating_add(elapsed_read);
        trace.event("s3.output_fixture.read", Outcome::Returned, n as u64, elapsed_read);
        if n == 0 { break; }
        bytes = bytes.checked_add(n as u64).context("fixture byte count overflow")?;
        anyhow::ensure!(bytes <= expected_bytes, "OUTPUT_FIXTURE_BODY_EXCEEDS_DECLARED_LENGTH");
        hasher.update(&buffer[..n]);
        let t = Instant::now();
        file.write_all(&buffer[..n]).await?;
        let elapsed_write = elapsed(t);
        write_ns = write_ns.saturating_add(elapsed_write);
        trace.event("s3.output_fixture.write", Outcome::Ok, n as u64, elapsed_write);
    }
    anyhow::ensure!(bytes == expected_bytes, "OUTPUT_FIXTURE_BODY_LENGTH_MISMATCH");
    let actual_sha = format!("{:x}", hasher.finalize());
    anyhow::ensure!(actual_sha == expected_sha256, "OUTPUT_FIXTURE_BODY_SHA256_MISMATCH");
    file.flush().await?;
    file.sync_all().await?;
    drop(file);
    Ok(telemetry_scope(|| json!({
        "status":"FULL_OBJECT_GET_SHA256_MATCH", "bucket":bucket, "key":key,
        "version_id":version_id, "version_state":version_state,
        "storage_identity_mode":storage_identity_mode, "etag":etag,
        "complete_get":true, "range_requested":false, "bytes":bytes, "sha256":actual_sha,
        "fetch_ns":elapsed(started), "body_read_ns":read_ns, "local_write_ns":write_ns,
        "durability":"LOCAL_FILE_FLUSHED_AND_SYNCED",
    })))
}
/// Collector traffic is intentionally outside workload hooks, avoiding recursive trace export.
/// Hash one response body with fixed scratch space. A stale or dishonest length
/// header cannot turn reconciliation into an unbounded retained body buffer.
pub async fn verify_sha256_body(
    body: aws_sdk_s3::primitives::ByteStream,
    expected_sha256: &str,
    expected_len: u64,
) -> Result<()> {
    use sha2::{Digest, Sha256};
    let mut reader = body.into_async_read();
    let mut scratch = [0u8; 16 * 1024];
    let mut hasher = Sha256::new();
    let mut bytes = 0u64;
    loop {
        // One byte beyond the promised length is enough to reject the body.
        let limit = expected_len
            .saturating_sub(bytes)
            .saturating_add(1)
            .min(scratch.len() as u64) as usize;
        let read = reader.read(&mut scratch[..limit]).await?;
        if read == 0 {
            break;
        }
        bytes = bytes
            .checked_add(read as u64)
            .context("remote body length overflow")?;
        anyhow::ensure!(bytes <= expected_len, "remote body exceeds expected length");
        hasher.update(&scratch[..read]);
    }
    anyhow::ensure!(
        bytes == expected_len,
        "remote body shorter than expected length"
    );
    anyhow::ensure!(
        format!("{:x}", hasher.finalize()) == expected_sha256,
        "remote body SHA-256 mismatch"
    );
    Ok(())
}

async fn verify_remote_sha256(
    client: &Client,
    bucket: &str,
    key: &str,
    version: Option<&str>,
    etag: Option<&str>,
    hash: &str,
    length: u64,
) -> Result<()> {
    let response = client
        .get_object()
        .bucket(bucket)
        .key(key)
        .set_version_id(version.map(str::to_owned))
        .set_if_match(etag.map(str::to_owned))
        .send()
        .await?;
    anyhow::ensure!(
        response.content_length() == Some(length as i64),
        "remote object changed during reconciliation"
    );
    verify_sha256_body(response.body, hash, length).await
}

pub async fn put_immutable(
    client: &Client,
    bucket: &str,
    key: &str,
    bytes: Vec<u8>,
) -> Result<Value> {
    let hash = crate::sha256(&bytes);
    let len = bytes.len();
    let t = Instant::now();
    let result = client
        .put_object()
        .bucket(bucket)
        .key(key)
        .if_none_match("*")
        .metadata("sha256", &hash)
        .body(bytes.into())
        .send()
        .await;
    match result {
        Ok(result) => Ok(
            json!({"bucket":bucket,"key":key,"sha256":hash,"bytes":len,"etag":result.e_tag(),"version_id":result.version_id(),"upload_ns":elapsed(t),"outcome":"ACKNOWLEDGED"}),
        ),
        Err(error) => {
            let existing = client.head_object().bucket(bucket).key(key).send().await?;
            if existing.content_length() != Some(len as i64)
                || existing.metadata().and_then(|m| m.get("sha256")) != Some(&hash)
            {
                return Err(error.into());
            }
            verify_remote_sha256(
                client,
                bucket,
                key,
                existing.version_id(),
                existing.e_tag(),
                &hash,
                len as u64,
            )
            .await?;
            Ok(
                json!({"bucket":bucket,"key":key,"sha256":hash,"bytes":len,"etag":existing.e_tag(),"version_id":existing.version_id(),"upload_ns":elapsed(t),"outcome":"RECONCILED_EXISTING_CONTENT_IDENTITY","original_error":error.to_string(),"full_download_sha256_verification":"VERIFIED_BEFORE_ACK"}),
            )
        }
    }
}

/// Publish an already serialized, size-bounded file without loading a second
/// full copy into memory. The caller hashes while writing and supplies that
/// identity; remote ambiguity requires a version/ETag-bound streamed body hash.
pub async fn put_immutable_file(
    client: &Client,
    bucket: &str,
    key: &str,
    path: &Path,
    sha256: &str,
    expected_len: u64,
) -> Result<Value> {
    let checksum_sha256 = sha256_checksum_header(sha256)?;
    let metadata = tokio::fs::metadata(path).await?;
    if metadata.len() != expected_len {
        anyhow::bail!("bounded artifact length changed before upload")
    }
    let t = Instant::now();
    let body = aws_sdk_s3::primitives::ByteStream::from_path(path).await?;
    let result = client
        .put_object()
        .bucket(bucket)
        .key(key)
        .if_none_match("*")
        .metadata("sha256", sha256)
        .checksum_sha256(checksum_sha256)
        .body(body)
        .send()
        .await;
    match result {
        Ok(result) => Ok(
            json!({"bucket":bucket,"key":key,"sha256":sha256,"bytes":expected_len,
            "etag":result.e_tag(),"version_id":result.version_id(),"upload_ns":elapsed(t),"outcome":"ACKNOWLEDGED"}),
        ),
        Err(error) => {
            let existing = client.head_object().bucket(bucket).key(key).send().await?;
            if existing.content_length() != Some(expected_len as i64)
                || existing
                    .metadata()
                    .and_then(|metadata| metadata.get("sha256"))
                    .map(String::as_str)
                    != Some(sha256)
            {
                return Err(error.into());
            }
            verify_remote_sha256(
                client,
                bucket,
                key,
                existing.version_id(),
                existing.e_tag(),
                sha256,
                expected_len,
            )
            .await?;
            Ok(
                json!({"bucket":bucket,"key":key,"sha256":sha256,"bytes":expected_len,
                "etag":existing.e_tag(),"version_id":existing.version_id(),"upload_ns":elapsed(t),
                "outcome":"RECONCILED_EXISTING_CONTENT_IDENTITY","original_error":error.to_string(),
                "full_download_sha256_verification":"VERIFIED_BEFORE_ACK"}),
            )
        }
    }
}

/// Convert the recorder's hexadecimal SHA-256 identity to the
/// Base64 value required by S3's explicit `x-amz-checksum-sha256` header.
/// Supplying this header for streamed uploads disables SDK aws-chunked body
/// framing while retaining server-side checksum verification.
pub fn sha256_checksum_header(sha256_hex: &str) -> std::io::Result<String> {
    fn nibble(value: u8) -> Option<u8> {
        match value {
            b'0'..=b'9' => Some(value - b'0'),
            b'a'..=b'f' => Some(value - b'a' + 10),
            b'A'..=b'F' => Some(value - b'A' + 10),
            _ => None,
        }
    }
    let input = sha256_hex.as_bytes();
    if input.len() != 64 {
        return Err(std::io::Error::new(
            std::io::ErrorKind::InvalidInput,
            "SHA-256 identity must contain exactly 64 hexadecimal characters",
        ));
    }
    let mut digest = [0u8; 32];
    for (index, pair) in input.chunks_exact(2).enumerate() {
        let high = nibble(pair[0]);
        let low = nibble(pair[1]);
        let (Some(high), Some(low)) = (high, low) else {
            return Err(std::io::Error::new(
                std::io::ErrorKind::InvalidInput,
                "SHA-256 identity contains a non-hexadecimal character",
            ));
        };
        digest[index] = high << 4 | low;
    }
    Ok(base64::engine::general_purpose::STANDARD.encode(digest))
}

/// Hash and upload a local artifact with one fixed-size project-owned buffer.
/// This avoids staging an entire trace/ledger file in a telemetry Vec.
pub async fn put_immutable_path(
    client: &Client,
    bucket: &str,
    key: &str,
    path: &Path,
) -> Result<Value> {
    let (digest, length) = sha256_path(path).await?;
    put_immutable_file(client, bucket, key, path, &digest, length).await
}

async fn sha256_path(path: &Path) -> Result<(String, u64)> {
    use sha2::{Digest, Sha256};
    const HASH_BUFFER_BYTES: usize = 64 * 1024;
    let mut buffer = Vec::new();
    buffer.try_reserve_exact(HASH_BUFFER_BYTES)?;
    buffer.resize(HASH_BUFFER_BYTES, 0);
    let mut file = tokio::fs::File::open(path).await?;
    let mut hasher = Sha256::new();
    let mut length = 0u64;
    loop {
        let read = file.read(&mut buffer).await?;
        if read == 0 {
            break;
        }
        hasher.update(&buffer[..read]);
        length = length
            .checked_add(read as u64)
            .context("artifact length overflow")?;
    }
    drop(file);
    let digest = format!("{:x}", hasher.finalize());
    Ok((digest, length))
}

/// Benchmark output traffic has workload hooks. Trace/export uploads must keep using
/// `put_immutable` to avoid recursively recording the recorder's own network traffic.
pub async fn put_workload_output(
    client: &Client,
    bucket: &str,
    key: &str,
    bytes: Vec<u8>,
    trace: &TraceContext,
) -> Result<Value> {
    use sha2::{Digest, Sha256};
    let file_id = trace.allocate_identity() | (1u64 << 63);
    let ctx = trace.with_exact_ids(Ids {
        file: Some(file_id),
        ..Default::default()
    });
    let total = Instant::now();
    let hash_start = Instant::now();
    let hash = telemetry_scope(|| crate::sha256(&bytes));
    let len = bytes.len();
    ctx.event(
        "s3.output.source.sha256",
        Outcome::Ok,
        len as u64,
        elapsed(hash_start),
    );
    ctx.metadata_ref(
        format_args!("s3-output-object-{file_id}"),
        &OutputObjectMetadata {
            bucket,
            key,
            role: "workload_output",
            bytes: len,
            sha256: &hash,
        },
    );
    let put_ctx = ctx.child_task();
    let put_state = telemetry_scope(|| Arc::new(Mutex::new((0, None))));
    let put_start = Instant::now();
    let put_request = client
        .put_object()
        .bucket(bucket)
        .key(key)
        .if_none_match("*")
        .metadata("sha256", &hash)
        .body(bytes.into());
    let put_request = telemetry_scope(|| {
        put_request.customize().interceptor(AttemptTrace {
            ctx: put_ctx.clone(),
            state: put_state.clone(),
        })
    });
    let put_future = put_request.send();
    let put_future = telemetry_scope(|| put_ctx.instrument("s3.output.put", put_future));
    let put = put_future.await;
    let put_ns = elapsed(put_start);
    let mut record = telemetry_scope(
        || json!({"object_id":file_id,"bucket":bucket,"key":key,"role":"workload_output","sha256":hash,"bytes":len,"put_ns":put_ns,"put_attempts":put_state.lock().unwrap().0,"retry_semantics":"SDK attempt spans are individual requests. Logical request wall time includes SDK retry scheduling; differences are not labeled pure backoff.","verification":"NOT_COMPLETED"}),
    );
    let outcome: Result<()> = async {
        let (version, etag) = match put {
            Ok(v) => {
                telemetry_scope(|| record["put_outcome"] = json!("ACKNOWLEDGED"));
                telemetry_scope(|| {
                    (
                        v.version_id().map(str::to_owned),
                        v.e_tag().map(str::to_owned),
                    )
                })
            }
            Err(e) => {
                telemetry_scope(|| {
                    record["put_outcome"] = json!("ERROR_RECONCILING");
                    record["put_error"] = json!(e.to_string());
                });
                let hctx = ctx.child_task();
                let state = telemetry_scope(|| Arc::new(Mutex::new((0, None))));
                let start = Instant::now();
                let head_request = client.head_object().bucket(bucket).key(key);
                let head_request = telemetry_scope(|| {
                    head_request.customize().interceptor(AttemptTrace {
                        ctx: hctx.clone(),
                        state: state.clone(),
                    })
                });
                let head_future = head_request.send();
                let head_future =
                    telemetry_scope(|| hctx.instrument("s3.output.reconcile.head", head_future));
                let existing = head_future.await;
                telemetry_scope(|| {
                    record["head_ns"] = json!(elapsed(start));
                    record["head_attempts"] = json!(state.lock().unwrap().0);
                });
                let existing =
                    existing.context("output PUT failed and reconciliation HEAD failed")?;
                anyhow::ensure!(
                    existing.content_length() == Some(len as i64)
                        && existing.metadata().and_then(|m| m.get("sha256")) == Some(&hash),
                    "output PUT failed and existing object identity differs"
                );
                telemetry_scope(|| {
                    record["put_outcome"] = json!("RECONCILED_EXISTING_CONTENT_IDENTITY")
                });
                telemetry_scope(|| {
                    (
                        existing.version_id().map(str::to_owned),
                        existing.e_tag().map(str::to_owned),
                    )
                })
            }
        };
        telemetry_scope(|| {
            record["version_id"] = json!(version);
            record["etag"] = json!(etag);
        });
        let vctx = ctx.child_task();
        let state = telemetry_scope(|| Arc::new(Mutex::new((0, None))));
        let start = Instant::now();
        let verify_request = client
            .get_object()
            .bucket(bucket)
            .key(key)
            .set_version_id(version);
        let verify_request = telemetry_scope(|| {
            verify_request.customize().interceptor(AttemptTrace {
                ctx: vctx.clone(),
                state: state.clone(),
            })
        });
        let verify_future = verify_request.send();
        let verify_future =
            telemetry_scope(|| vctx.instrument("s3.output.verify.get", verify_future));
        let response = verify_future.await;
        telemetry_scope(|| {
            record["verification_headers_ns"] = json!(elapsed(start));
            record["verification_get_attempts"] = json!(state.lock().unwrap().0);
        });
        let response = response.context("output verification GET")?;
        telemetry_scope(|| {
            record["verification_response_version_id"] = json!(response.version_id())
        });
        let mut reader = response.body.into_async_read();
        let mut buffer = vec![0u8; 64 * 1024];
        let mut hasher = Sha256::new();
        let mut count = 0u64;
        loop {
            let read_start = Instant::now();
            let result =
                tokio::time::timeout(std::time::Duration::from_secs(30), reader.read(&mut buffer))
                    .await;
            let n = match result {
                Ok(Ok(n)) => n,
                Ok(Err(e)) => {
                    vctx.event(
                        "s3.output.verify.body.read",
                        Outcome::Error,
                        0,
                        elapsed(read_start),
                    );
                    return Err(e.into());
                }
                Err(e) => {
                    vctx.event(
                        "s3.output.verify.body.read",
                        Outcome::Error,
                        0,
                        elapsed(read_start),
                    );
                    return Err(e.into());
                }
            };
            vctx.event(
                "s3.output.verify.body.read",
                Outcome::Returned,
                n as u64,
                elapsed(read_start),
            );
            if n == 0 {
                break;
            };
            count += n as u64;
            telemetry_scope(|| record["verification_bytes"] = json!(count));
            anyhow::ensure!(
                count <= len as u64,
                "output verification object exceeds expected size"
            );
            let hash_start = Instant::now();
            hasher.update(&buffer[..n]);
            vctx.event(
                "s3.output.verify.sha256.update",
                Outcome::Ok,
                n as u64,
                elapsed(hash_start),
            );
        }
        let actual = telemetry_scope(|| format!("{:x}", hasher.finalize()));
        telemetry_scope(|| {
            record["verification_sha256"] = json!(actual);
            record["verification_ns"] = json!(elapsed(start));
        });
        anyhow::ensure!(
            count == len as u64 && actual == hash,
            "output full-download size/SHA-256 mismatch"
        );
        telemetry_scope(|| {
            record["verification"] = json!("FULL_DOWNLOAD_SHA256_MATCH");
            record["outcome"] = json!("VERIFIED");
        });
        Ok(())
    }
    .await;
    telemetry_scope(|| record["upload_and_verification_ns"] = json!(elapsed(total)));
    if let Err(e) = &outcome {
        telemetry_scope(|| {
            record["outcome"] = json!("FAILED");
            record["error"] = json!(format!("{e:#}"));
        });
    }
    ctx.event(
        "s3.output.complete",
        if outcome.is_ok() {
            Outcome::Ok
        } else {
            Outcome::Error
        },
        len as u64,
        elapsed(total),
    );
    ctx.metadata_ref(format_args!("s3-output-result-{file_id}"), &record);
    outcome?;
    Ok(record)
}

#[cfg(test)]
mod output_upload_tests {
    use super::*;
    use granular_trace::{Recorder, TraceConfig};

    #[test]
    fn checksum_header_encodes_sha256_and_rejects_malformed_hex() {
        assert_eq!(
            sha256_checksum_header(&crate::sha256(b"abc")).unwrap(),
            "ungWv48Bz+pBQUDeXa4iI7ADYaOWF3qctBD/YfIAFa0="
        );
        assert_eq!(
            sha256_checksum_header(&crate::sha256(b"abc").to_uppercase()).unwrap(),
            "ungWv48Bz+pBQUDeXa4iI7ADYaOWF3qctBD/YfIAFa0="
        );
        assert_eq!(
            sha256_checksum_header("not-a-digest").unwrap_err().kind(),
            std::io::ErrorKind::InvalidInput
        );
        assert_eq!(
            sha256_checksum_header(&"g".repeat(64)).unwrap_err().kind(),
            std::io::ErrorKind::InvalidInput
        );
    }

    #[tokio::test]
    async fn reconciliation_body_checks_hash_and_both_length_directions() {
        use aws_sdk_s3::primitives::ByteStream;
        let correct = b"verified-body";
        let digest = crate::sha256(correct);
        verify_sha256_body(
            ByteStream::from_static(correct),
            &digest,
            correct.len() as u64,
        )
        .await
        .unwrap();
        let wrong_hash = verify_sha256_body(
            ByteStream::from_static(b"corrupt--body"),
            &digest,
            correct.len() as u64,
        )
        .await
        .unwrap_err();
        assert!(wrong_hash.to_string().contains("SHA-256 mismatch"));
        let short = verify_sha256_body(
            ByteStream::from_static(b"short"),
            &digest,
            correct.len() as u64,
        )
        .await
        .unwrap_err();
        assert!(short.to_string().contains("shorter than expected"));
        let long = verify_sha256_body(
            ByteStream::from_static(b"verified-body-extra"),
            &digest,
            correct.len() as u64,
        )
        .await
        .unwrap_err();
        assert!(long.to_string().contains("exceeds expected"));
        verify_sha256_body(ByteStream::from_static(b""), &crate::sha256(b""), 0)
            .await
            .unwrap();
    }

    #[tokio::test]
    async fn immutable_reconciliation_rejects_forged_metadata_and_accepts_verified_body() {
        use aws_sdk_s3::config::{retry::RetryConfig, BehaviorVersion, Credentials, Region};
        for file_upload in [false, true] {
            for corrupt in [false, true] {
                let listener = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
                let address = listener.local_addr().unwrap();
                let hash = crate::sha256(b"data");
                let server_hash = hash.clone();
                let server_checksum = sha256_checksum_header(&hash).unwrap();
                let server = tokio::spawn(async move {
                    for step in 0..3 {
                        let (mut stream, _) = listener.accept().await.unwrap();
                        let mut request = Vec::new();
                        let mut scratch = [0; 1024];
                        let end = loop {
                            let n = stream.read(&mut scratch).await.unwrap();
                            assert!(n > 0);
                            request.extend_from_slice(&scratch[..n]);
                            if let Some(offset) = request.windows(4).position(|v| v == b"\r\n\r\n")
                            {
                                break offset + 4;
                            }
                            assert!(request.len() < 65536);
                        };
                        let headers_raw = String::from_utf8_lossy(&request[..end]).into_owned();
                        let headers = headers_raw.to_ascii_lowercase();
                        assert!(headers.starts_with(["put ", "head ", "get "][step]));
                        if step == 2 {
                            assert!(headers
                                .lines()
                                .next()
                                .unwrap()
                                .contains("versionid=immutable-v1"));
                            assert!(headers.contains("if-match: \"immutable-etag\""));
                        }
                        let len = headers
                            .lines()
                            .find_map(|line| {
                                line.strip_prefix("content-length:")
                                    .map(|n| n.trim().parse::<usize>().unwrap())
                            })
                            .unwrap_or(0);
                        while request.len() < end + len {
                            let n = stream.read(&mut scratch).await.unwrap();
                            assert!(n > 0);
                            request.extend_from_slice(&scratch[..n]);
                        }
                        if file_upload && step == 0 {
                            let observed_checksum = headers_raw.lines().find_map(|line| {
                                let (name, value) = line.split_once(':')?;
                                name.eq_ignore_ascii_case("x-amz-checksum-sha256")
                                    .then(|| value.trim())
                            });
                            assert_eq!(observed_checksum, Some(server_checksum.as_str()));
                            assert!(!headers.contains("content-encoding: aws-chunked"));
                            assert!(!headers.contains("x-amz-trailer:"));
                            assert_eq!(&request[end..end + len], b"data");
                        }
                        let (status, body) = match step {
                            0 => (
                                "412 Precondition Failed",
                                "<Error><Code>PreconditionFailed</Code></Error>",
                            ),
                            1 => ("200 OK", ""),
                            _ => ("200 OK", if corrupt { "evil" } else { "data" }),
                        };
                        let length = if step == 1 { 4 } else { body.len() };
                        let response = format!(
                            "HTTP/1.1 {status}\r\nContent-Length: {length}\r\nx-amz-meta-sha256: {server_hash}\r\nx-amz-version-id: immutable-v1\r\nETag: \"immutable-etag\"\r\nConnection: close\r\n\r\n{body}"
                        );
                        stream.write_all(response.as_bytes()).await.unwrap();
                        stream.shutdown().await.unwrap();
                    }
                });
                let client = Client::from_conf(
                    aws_sdk_s3::Config::builder()
                        .behavior_version(BehaviorVersion::latest())
                        .region(Region::new("fixture-region"))
                        .credentials_provider(Credentials::new(
                            "fixture", "fixture", None, None, "fixture",
                        ))
                        .endpoint_url(format!("http://{address}"))
                        .force_path_style(true)
                        .retry_config(RetryConfig::standard().with_max_attempts(1))
                        .build(),
                );
                let path = std::env::temp_dir()
                    .join(format!("immutable-fixture-{}", uuid::Uuid::new_v4()));
                std::fs::write(&path, b"data").unwrap();
                let result = tokio::time::timeout(std::time::Duration::from_secs(10), async {
                    if file_upload {
                        put_immutable_file(&client, "fixture", "object", &path, &hash, 4).await
                    } else {
                        put_immutable(&client, "fixture", "object", b"data".to_vec()).await
                    }
                })
                .await
                .unwrap();
                server.await.unwrap();
                std::fs::remove_file(path).unwrap();
                if corrupt {
                    assert!(result.unwrap_err().to_string().contains("SHA-256 mismatch"));
                } else {
                    let receipt = result.unwrap();
                    assert_eq!(
                        receipt["full_download_sha256_verification"],
                        "VERIFIED_BEFORE_ACK"
                    );
                    assert_eq!(receipt["version_id"], "immutable-v1");
                }
            }
        }
    }

    #[tokio::test]
    async fn malformed_streamed_checksum_is_rejected_before_any_request() {
        use aws_sdk_s3::config::{BehaviorVersion, Credentials, Region};
        let listener = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
        let address = listener.local_addr().unwrap();
        let server = tokio::spawn(async move {
            tokio::time::timeout(std::time::Duration::from_millis(250), listener.accept())
                .await
                .is_err()
        });
        let client = Client::from_conf(
            aws_sdk_s3::Config::builder()
                .behavior_version(BehaviorVersion::latest())
                .region(Region::new("fixture-region"))
                .credentials_provider(Credentials::new(
                    "fixture", "fixture", None, None, "fixture",
                ))
                .endpoint_url(format!("http://{address}"))
                .force_path_style(true)
                .build(),
        );
        let path = std::env::temp_dir().join(format!("malformed-sha-{}.bin", uuid::Uuid::new_v4()));
        tokio::fs::write(&path, b"data").await.unwrap();
        let error = put_immutable_file(
            &client,
            "fixture",
            "object",
            &path,
            "z".repeat(64).as_str(),
            4,
        )
        .await
        .unwrap_err();
        assert_eq!(
            error.downcast_ref::<std::io::Error>().unwrap().kind(),
            std::io::ErrorKind::InvalidInput
        );
        assert!(
            server.await.unwrap(),
            "invalid digest must not open an S3 request"
        );
        tokio::fs::remove_file(path).await.unwrap();
    }

    #[tokio::test]
    async fn streamed_file_server_rejects_a_mismatched_sha256_header() {
        use aws_sdk_s3::config::{retry::RetryConfig, BehaviorVersion, Credentials, Region};
        use tokio::io::{AsyncReadExt, AsyncWriteExt};
        let listener = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
        let address = listener.local_addr().unwrap();
        let body = b"actual streamed body".to_vec();
        let wrong_hash = crate::sha256(b"different body");
        let expected_header = sha256_checksum_header(&wrong_hash).unwrap();
        let server_body = body.clone();
        let server = tokio::spawn(async move {
            for step in 0..2 {
                let (mut stream, _) = listener.accept().await.unwrap();
                let mut request = Vec::new();
                let mut scratch = [0u8; 1024];
                let end = loop {
                    let n = stream.read(&mut scratch).await.unwrap();
                    assert!(n > 0);
                    request.extend_from_slice(&scratch[..n]);
                    if let Some(i) = request.windows(4).position(|w| w == b"\r\n\r\n") {
                        break i + 4;
                    }
                };
                let headers_raw = String::from_utf8_lossy(&request[..end]).into_owned();
                let headers = headers_raw.to_ascii_lowercase();
                if step == 0 {
                    assert!(headers.starts_with("put "));
                    let length = headers
                        .lines()
                        .find_map(|line| {
                            line.strip_prefix("content-length:")
                                .map(|n| n.trim().parse::<usize>().unwrap())
                        })
                        .expect("stream has content length");
                    while request.len() < end + length {
                        let n = stream.read(&mut scratch).await.unwrap();
                        assert!(n > 0);
                        request.extend_from_slice(&scratch[..n]);
                    }
                    assert_eq!(length, server_body.len());
                    assert_eq!(&request[end..end + length], server_body);
                    let observed_checksum = headers_raw.lines().find_map(|line| {
                        let (name, value) = line.split_once(':')?;
                        name.eq_ignore_ascii_case("x-amz-checksum-sha256")
                            .then(|| value.trim())
                    });
                    assert_eq!(observed_checksum, Some(expected_header.as_str()));
                    assert!(!headers.contains("content-encoding: aws-chunked"));
                    assert!(!headers.contains("x-amz-trailer:"));
                    assert_ne!(
                        sha256_checksum_header(&crate::sha256(&request[end..end + length]))
                            .unwrap(),
                        expected_header
                    );
                    let bad_digest = b"<Error><Code>BadDigest</Code></Error>";
                    let response = format!("HTTP/1.1 400 Bad Request\r\nContent-Length: {}\r\nContent-Type: application/xml\r\nConnection: close\r\n\r\n", bad_digest.len());
                    stream.write_all(response.as_bytes()).await.unwrap();
                    stream.write_all(bad_digest).await.unwrap();
                } else {
                    assert!(headers.starts_with("head "));
                    stream.write_all(b"HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\nx-amz-error-code: NoSuchKey\r\nConnection: close\r\n\r\n").await.unwrap();
                }
                stream.shutdown().await.unwrap();
            }
        });
        let client = Client::from_conf(
            aws_sdk_s3::Config::builder()
                .behavior_version(BehaviorVersion::latest())
                .region(Region::new("fixture-region"))
                .credentials_provider(Credentials::new(
                    "fixture", "fixture", None, None, "fixture",
                ))
                .endpoint_url(format!("http://{address}"))
                .force_path_style(true)
                .retry_config(RetryConfig::standard().with_max_attempts(1))
                .build(),
        );
        let path = std::env::temp_dir().join(format!("bad-checksum-{}.bin", uuid::Uuid::new_v4()));
        tokio::fs::write(&path, &body).await.unwrap();
        let _error = put_immutable_file(
            &client,
            "fixture",
            "object",
            &path,
            &wrong_hash,
            body.len() as u64,
        )
        .await
        .unwrap_err();
        server.await.unwrap();
        // The mock returned BadDigest for the mismatched header, then 404 to
        // the client's non-mutating HEAD reconciliation attempt. The streamed
        // operation must surface an error instead of acknowledging the object.
        tokio::fs::remove_file(path).await.unwrap();
    }

    #[tokio::test]
    async fn bounded_file_hash_uses_streamed_bytes_and_exact_length() {
        let path = std::env::temp_dir().join(format!("granular-hash-{}.bin", uuid::Uuid::new_v4()));
        let bytes = vec![b'x'; 200_000];
        tokio::fs::write(&path, &bytes).await.unwrap();
        let (hash, length) = sha256_path(&path).await.unwrap();
        assert_eq!(length, bytes.len() as u64);
        assert_eq!(hash, crate::sha256(&bytes));
        tokio::fs::remove_file(path).await.unwrap();
    }

    async fn fixture(corrupt: bool) {
        use aws_sdk_s3::config::{retry::RetryConfig, BehaviorVersion, Credentials, Region};
        let listener = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
        let address = listener.local_addr().unwrap();
        let expected = b"saved-output-fixture".to_vec();
        let remote = expected.clone();
        let server = tokio::spawn(async move {
            for index in 0..3 {
                let (mut stream, _) = listener.accept().await.unwrap();
                let mut request = vec![];
                let mut buffer = [0; 1024];
                let end = loop {
                    let n = stream.read(&mut buffer).await.unwrap();
                    assert!(n > 0);
                    request.extend_from_slice(&buffer[..n]);
                    if let Some(i) = request.windows(4).position(|x| x == b"\r\n\r\n") {
                        break i + 4;
                    };
                    assert!(request.len() < 65536)
                };
                let headers = String::from_utf8_lossy(&request[..end]).to_lowercase();
                let length = headers
                    .lines()
                    .find_map(|x| {
                        x.strip_prefix("content-length:")
                            .map(|x| x.trim().parse::<usize>().unwrap())
                    })
                    .unwrap_or(0);
                while request.len() < end + length {
                    let n = stream.read(&mut buffer).await.unwrap();
                    assert!(n > 0);
                    request.extend_from_slice(&buffer[..n]);
                }
                let request_line = headers.lines().next().unwrap();
                let parts = request_line.split_whitespace().collect::<Vec<_>>();
                assert_eq!(parts.len(), 3, "{request_line}");
                assert_eq!(
                    parts[1].split('?').next().unwrap(),
                    "/fixture/output",
                    "{request_line}"
                );
                assert_eq!(
                    parts[0],
                    if index < 2 { "put" } else { "get" },
                    "{request_line}"
                );
                if index < 2 {
                    assert_eq!(&request[end..end + length], remote.as_slice())
                }
                let (status, body) = if index == 0 {
                    (
                        "503 Slow Down",
                        b"<Error><Code>SlowDown</Code><Message>fixture retry</Message></Error>"
                            .to_vec(),
                    )
                } else if index == 1 {
                    ("200 OK", vec![])
                } else {
                    (
                        "200 OK",
                        if corrupt {
                            b"wrong-output-fixture".to_vec()
                        } else {
                            remote.clone()
                        },
                    )
                };
                let response = format!(
                    "HTTP/1.1 {status}\r\nContent-Length: {}\r\nContent-Type: application/xml\r\nx-amz-request-id: fixture-{index}\r\nConnection: close\r\n\r\n",
                    body.len()
                );
                stream.write_all(response.as_bytes()).await.unwrap();
                stream.write_all(&body).await.unwrap();
                stream.shutdown().await.unwrap();
            }
        });
        let config = aws_sdk_s3::Config::builder()
            .behavior_version(BehaviorVersion::latest())
            .region(Region::new("us-west-1"))
            .credentials_provider(Credentials::new(
                "fixture",
                "fixture",
                None,
                None,
                "local-fixture",
            ))
            .endpoint_url(format!("http://{address}"))
            .force_path_style(true)
            .retry_config(RetryConfig::standard().with_max_attempts(2))
            .build();
        let directory =
            std::env::temp_dir().join(format!("granular-output-upload-{}", uuid::Uuid::new_v4()));
        let recorder = Recorder::start(
            TraceConfig {
                invocation_id: "output-fixture".into(),
                ..Default::default()
            },
            &directory,
        )
        .unwrap();
        let result = tokio::time::timeout(
            std::time::Duration::from_secs(15),
            put_workload_output(
                &Client::from_conf(config),
                "fixture",
                "output",
                expected,
                &recorder.context(),
            ),
        )
        .await
        .unwrap();
        server.await.unwrap();
        if corrupt {
            assert!(result.is_err())
        } else {
            let result = result.unwrap();
            assert_eq!(result["put_attempts"], 2);
            assert_eq!(result["verification_get_attempts"], 1);
            assert_eq!(result["verification"], "FULL_DOWNLOAD_SHA256_MATCH");
            assert_eq!(result["verification_bytes"], 20);
        }
        let summary = recorder.finish().unwrap();
        assert!(summary.complete, "{summary:?}");
        assert!(summary.boundaries.values().any(|x| x == "s3.output.put"));
        assert!(summary
            .boundaries
            .values()
            .any(|x| x == "s3.output.verify.body.read"));
        std::fs::remove_dir_all(directory).unwrap();
    }
    #[tokio::test]
    async fn workload_upload_records_retry_and_verifies_download() {
        fixture(false).await
    }
    #[tokio::test]
    async fn workload_upload_rejects_mismatched_download() {
        fixture(true).await
    }
}

#[cfg(test)]
mod safe_request_metadata_tests {
    use super::{safe_request_metadata, safe_request_metadata_view};

    #[test]
    fn borrowed_view_matches_wrapper_and_preserves_optional_field_shape() {
        let cases = [
            (
                "https://bucket.example/path?secret=QUERY_SECRET#FRAGMENT_SECRET",
                Some(
                    "AWS4-HMAC-SHA256 Credential=ACCESS_SECRET/20261019/us-west-1/s3/aws4_request, Signature=SIGNATURE_SECRET",
                ),
            ),
            ("https://bucket.example", None),
            (
                "https://user:password@bucket.example/path",
                Some("Bearer AUTH_SECRET"),
            ),
            ("file:///tmp/hidden?secret=QUERY_SECRET", None),
        ];
        for (uri, authorization) in cases {
            let borrowed =
                serde_json::to_value(safe_request_metadata_view(uri, authorization)).unwrap();
            let wrapper = safe_request_metadata(uri, authorization);
            assert_eq!(borrowed, wrapper);
            let text = borrowed.to_string();
            for secret in [
                "ACCESS_SECRET",
                "SIGNATURE_SECRET",
                "QUERY_SECRET",
                "FRAGMENT_SECRET",
                "AUTH_SECRET",
                "password",
            ] {
                assert!(!text.contains(secret));
            }
        }
        let unavailable = safe_request_metadata("https://bucket.example", None);
        assert_eq!(unavailable["endpoint"]["path"], "/");
        assert_eq!(unavailable["signing"]["status"], "NOT_AVAILABLE_AT_HOOK");
        assert!(unavailable["signing"].get("scope").is_none());
        assert!(unavailable["signing"].get("algorithm").is_none());
        let invalid_uri = safe_request_metadata("file:///tmp/x", None);
        assert_eq!(
            invalid_uri["endpoint"]["status"],
            "UNAVAILABLE_ABSOLUTE_HTTP_URI"
        );
        assert!(invalid_uri["endpoint"].get("path").is_none());
    }

    #[test]
    fn borrowed_scope_accepts_maximum_valid_components_and_rejects_64_bytes() {
        let region = "r".repeat(63);
        let service = "s".repeat(63);
        let valid = format!(
            "AWS4-HMAC-SHA256 Credential=ACCESS_KEY/20261019/{region}/{service}/aws4_request, Signature=HIDDEN"
        );
        let metadata =
            serde_json::to_value(safe_request_metadata_view("https://host", Some(&valid))).unwrap();
        let scope = metadata["signing"]["scope"].as_str().unwrap();
        assert_eq!(scope.len(), 149);
        assert_eq!(scope, format!("20261019/{region}/{service}/aws4_request"));
        assert!(!metadata.to_string().contains("ACCESS_KEY"));
        assert!(!metadata.to_string().contains("HIDDEN"));

        let too_long = "r".repeat(64);
        let invalid = format!(
            "AWS4-HMAC-SHA256 Credential=ACCESS_KEY/20261019/{too_long}/s/aws4_request, Signature=HIDDEN"
        );
        let metadata =
            serde_json::to_value(safe_request_metadata_view("https://host", Some(&invalid)))
                .unwrap();
        assert_eq!(metadata["signing"]["status"], "INVALID_CREDENTIAL_SCOPE");
        assert!(metadata["signing"].get("scope").is_none());
    }

    #[test]
    fn retains_endpoint_and_scope_without_secrets() {
        let authorization = "AWS4-HMAC-SHA256 Credential=ACCESSKEY_SENTINEL/20261019/us-west-1/s3/aws4_request, SignedHeaders=host;x-amz-security-token, Signature=SIGNATURE_SENTINEL";
        let metadata = safe_request_metadata(
            "https://bucket.s3.us-west-1.amazonaws.com/campaign/data.parquet?X-Amz-Security-Token=TOKEN_SENTINEL&X-Amz-Credential=QUERYKEY_SENTINEL#FRAGMENT_SENTINEL",
            Some(authorization),
        );
        assert_eq!(
            metadata["endpoint"]["authority"],
            "bucket.s3.us-west-1.amazonaws.com"
        );
        assert_eq!(metadata["endpoint"]["path"], "/campaign/data.parquet");
        assert_eq!(
            metadata["signing"]["scope"],
            "20261019/us-west-1/s3/aws4_request"
        );
        assert_eq!(metadata["signing"]["region"], "us-west-1");
        let serialized = metadata.to_string();
        for secret in [
            "ACCESSKEY_SENTINEL",
            "SIGNATURE_SENTINEL",
            "TOKEN_SENTINEL",
            "QUERYKEY_SENTINEL",
            "FRAGMENT_SENTINEL",
        ] {
            assert!(!serialized.contains(secret));
        }
        assert!(!serialized.contains(authorization));
    }

    #[test]
    fn malformed_and_userinfo_requests_are_explicit_without_echo() {
        let invalid = safe_request_metadata(
            "https://USER_SECRET:PASS_SECRET@host/path?TOKEN_SECRET",
            Some("Bearer AUTH_SECRET"),
        );
        assert_eq!(
            invalid["endpoint"]["status"],
            "INVALID_OR_USERINFO_AUTHORITY"
        );
        assert_eq!(
            invalid["signing"]["status"],
            "UNSUPPORTED_SIGNING_ALGORITHM"
        );
        for secret in ["USER_SECRET", "PASS_SECRET", "TOKEN_SECRET", "AUTH_SECRET"] {
            assert!(!invalid.to_string().contains(secret));
        }
        let malformed = safe_request_metadata(
            "http://[::1]:1234/key?token=SECRET",
            Some(
                "AWS4-HMAC-SHA256 Credential=KEY/20261019/REGION_SECRET/s3/aws4_request, Signature=SECRET",
            ),
        );
        assert_eq!(malformed["endpoint"]["authority"], "[::1]:1234");
        assert_eq!(malformed["signing"]["status"], "INVALID_CREDENTIAL_SCOPE");
        assert!(!malformed.to_string().contains("REGION_SECRET"));
        assert!(!malformed.to_string().contains("SECRET"));
        assert_eq!(
            safe_request_metadata("https://host", None)["endpoint"]["path"],
            "/"
        );
        assert_eq!(
            safe_request_metadata("https://host", None)["signing"]["status"],
            "NOT_AVAILABLE_AT_HOOK"
        );
    }
}

#[cfg(test)]
mod input_failure_timing_tests {
    use super::*;
    use std::{
        pin::Pin,
        task::{Context as TaskContext, Poll},
    };
    struct ReadFailure {
        prefix: Option<Vec<u8>>,
        pending: bool,
        calls: usize,
    }
    impl tokio::io::AsyncRead for ReadFailure {
        fn poll_read(
            mut self: Pin<&mut Self>,
            _: &mut TaskContext<'_>,
            buf: &mut tokio::io::ReadBuf<'_>,
        ) -> Poll<std::io::Result<()>> {
            self.calls += 1;
            if self.pending {
                return Poll::Pending;
            }
            if let Some(v) = self.prefix.take() {
                buf.put_slice(&v);
                Poll::Ready(Ok(()))
            } else {
                Poll::Ready(Err(std::io::Error::new(
                    std::io::ErrorKind::ConnectionReset,
                    "fixture read failure",
                )))
            }
        }
    }
    struct WriteFailure {
        calls: usize,
        bytes: Vec<u8>,
    }
    impl tokio::io::AsyncWrite for WriteFailure {
        fn poll_write(
            mut self: Pin<&mut Self>,
            _: &mut TaskContext<'_>,
            buf: &[u8],
        ) -> Poll<std::io::Result<usize>> {
            self.calls += 1;
            if self.calls == 1 {
                self.bytes.push(buf[0]);
                Poll::Ready(Ok(1))
            } else {
                Poll::Ready(Err(std::io::Error::from_raw_os_error(28)))
            }
        }
        fn poll_flush(self: Pin<&mut Self>, _: &mut TaskContext<'_>) -> Poll<std::io::Result<()>> {
            Poll::Ready(Ok(()))
        }
        fn poll_shutdown(
            self: Pin<&mut Self>,
            _: &mut TaskContext<'_>,
        ) -> Poll<std::io::Result<()>> {
            Poll::Ready(Ok(()))
        }
    }
    fn recorder() -> (granular_trace::Recorder, std::path::PathBuf) {
        let p = std::env::temp_dir().join(format!("input-timing-{}", uuid::Uuid::new_v4()));
        let r = granular_trace::Recorder::start(
            granular_trace::TraceConfig {
                invocation_id: uuid::Uuid::new_v4().to_string(),
                ..Default::default()
            },
            &p,
        )
        .unwrap();
        (r, p)
    }
    #[tokio::test]
    async fn input_read_error_and_timeout_are_directly_recorded() {
        let (rec, path) = recorder();
        let ctx = rec.context();
        let mut out = Vec::new();
        let mut record = json!({"bytes":0,"written_bytes":0});
        let mut reader = ReadFailure {
            prefix: Some(b"abc".to_vec()),
            pending: false,
            calls: 0,
        };
        assert!(copy_input_body(
            &mut reader,
            &mut out,
            &ctx,
            &mut record,
            std::time::Duration::from_secs(1)
        )
        .await
        .is_err());
        assert_eq!(reader.calls, 2);
        assert_eq!(out, b"abc");
        assert_eq!(record["bytes"], 3);
        assert_eq!(record["written_bytes"], 3);
        assert_eq!(record["failure"]["phase"], "body_read");
        assert_eq!(record["failure"]["kind"], "ConnectionReset");
        assert!(record["failure"]["duration_ns"].is_u64());
        assert!(record["failure"]["failed_call_partial_bytes"].is_null());
        let mut stalled = ReadFailure {
            prefix: None,
            pending: true,
            calls: 0,
        };
        let mut timed = json!({"bytes":0,"written_bytes":0});
        assert!(copy_input_body(
            &mut stalled,
            &mut out,
            &ctx,
            &mut timed,
            std::time::Duration::from_millis(1)
        )
        .await
        .is_err());
        assert_eq!(timed["failure"]["kind"], "TIMEOUT");
        assert!(timed["failure"]["duration_ns"].as_u64().unwrap() > 0);
        assert!(timed["local_write_ns"].is_null());
        assert!(rec.finish().unwrap().complete);
        std::fs::remove_dir_all(path).unwrap();
    }
    #[tokio::test]
    async fn input_partial_write_failure_does_not_invent_count() {
        let (rec, path) = recorder();
        let mut reader = &b"abc"[..];
        let mut file = WriteFailure {
            calls: 0,
            bytes: vec![],
        };
        let mut record = json!({"bytes":0,"written_bytes":0});
        assert!(copy_input_body(
            &mut reader,
            &mut file,
            &rec.context(),
            &mut record,
            std::time::Duration::from_secs(1)
        )
        .await
        .is_err());
        assert_eq!(file.calls, 2);
        assert_eq!(file.bytes, b"a");
        assert_eq!(record["bytes"], 3);
        assert_eq!(record["written_bytes"], 0);
        assert_eq!(record["failure"]["attempted_bytes"], 3);
        assert!(record["failure"]["failed_call_partial_bytes"].is_null());
        assert_eq!(record["failure"]["raw_os_error"], 28);
        assert!(record["failure"]["duration_ns"].is_u64());
        assert!(rec.finish().unwrap().complete);
        std::fs::remove_dir_all(path).unwrap();
    }
    #[tokio::test]
    async fn input_success_preserves_eof_bytes_and_same_calls() {
        let (rec, path) = recorder();
        let mut reader = &b"abc"[..];
        let mut file = vec![];
        let mut record = json!({"bytes":0,"written_bytes":0});
        copy_input_body(
            &mut reader,
            &mut file,
            &rec.context(),
            &mut record,
            std::time::Duration::from_secs(1),
        )
        .await
        .unwrap();
        assert_eq!(file, b"abc");
        assert_eq!(record["body_read_calls"], 2);
        assert_eq!(record["local_write_calls"], 1);
        assert_eq!(record["bytes"], 3);
        assert_eq!(record["written_bytes"], 3);
        assert!(record.get("failure").is_none());
        assert!(rec.finish().unwrap().complete);
        std::fs::remove_dir_all(path).unwrap();
    }
    #[test]
    fn all_pinned_returned_checksum_algorithms_preserved() {
        let output = aws_sdk_s3::operation::get_object::GetObjectOutput::builder()
            .checksum_crc32("1")
            .checksum_crc32_c("2")
            .checksum_crc64_nvme("3")
            .checksum_sha1("4")
            .checksum_sha256("5")
            .checksum_sha512("6")
            .checksum_md5("7")
            .checksum_xxhash64("8")
            .checksum_xxhash3("9")
            .checksum_xxhash128("10")
            .checksum_type(aws_sdk_s3::types::ChecksumType::Composite)
            .build();
        let metadata = input_response_metadata(&output);
        for (i, key) in [
            "checksum_crc32",
            "checksum_crc32_c",
            "checksum_crc64_nvme",
            "checksum_sha1",
            "checksum_sha256",
            "checksum_sha512",
            "checksum_md5",
            "checksum_xxhash64",
            "checksum_xxhash3",
            "checksum_xxhash128",
        ]
        .iter()
        .enumerate()
        {
            assert_eq!(metadata[key], (i + 1).to_string())
        }
        assert_eq!(metadata["checksum_type"], "COMPOSITE");
        let empty = input_response_metadata(
            &aws_sdk_s3::operation::get_object::GetObjectOutput::builder().build(),
        );
        assert!(empty["checksum_sha512"].is_null());
    }
}
