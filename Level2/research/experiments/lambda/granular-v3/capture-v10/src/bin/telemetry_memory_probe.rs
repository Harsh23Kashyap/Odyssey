//! Local-only probe for SDK/runtime memory envelopes. It never uses the AWS
//! default credential chain and accepts only literal loopback HTTP(S) endpoints.

#[path = "telemetry_extension_allocator.rs"]
mod telemetry_extension_allocator;

use anyhow::{bail, Context, Result};
use aws_sdk_s3::{
    config::{Credentials, Region},
    Client, Config,
};
use std::{
    env, fs,
    net::IpAddr,
    path::{Path, PathBuf},
};

#[global_allocator]
static ALLOCATOR: telemetry_extension_allocator::CappedSystemAllocator =
    telemetry_extension_allocator::CappedSystemAllocator::new(
        telemetry_extension_allocator::DEFAULT_CAP_BYTES,
    );

#[derive(Debug)]
struct Options {
    endpoint: String,
    bucket: Option<String>,
    key: Option<String>,
    payload_bytes: usize,
    rlimit_as_mib: Option<u64>,
}

fn options() -> Result<Options> {
    let mut endpoint = env::var("TELEMETRY_PROBE_ENDPOINT").ok();
    let mut bucket = env::var("TELEMETRY_PROBE_BUCKET").ok();
    let mut key = env::var("TELEMETRY_PROBE_KEY").ok();
    let mut payload_bytes = env::var("TELEMETRY_PROBE_PAYLOAD_BYTES")
        .unwrap_or_else(|_| "1024".into())
        .parse()?;
    let mut rlimit_as_mib = env::var("TELEMETRY_PROBE_RLIMIT_AS_MIB")
        .ok()
        .map(|v| v.parse())
        .transpose()?;
    let mut args = env::args().skip(1);
    while let Some(arg) = args.next() {
        let value = args
            .next()
            .with_context(|| format!("missing value for {arg}"))?;
        match arg.as_str() {
            "--endpoint" => endpoint = Some(value),
            "--bucket" => bucket = Some(value),
            "--key" => key = Some(value),
            "--payload-bytes" => payload_bytes = value.parse()?,
            "--rlimit-as-mib" => rlimit_as_mib = Some(value.parse()?),
            _ => bail!("unknown option {arg}"),
        }
    }
    if bucket.is_some() != key.is_some() {
        bail!("S3 fixture mode requires bucket and key together");
    }
    let endpoint = endpoint.context("provide --endpoint or TELEMETRY_PROBE_ENDPOINT")?;
    validate_loopback_endpoint(&endpoint)?;
    if payload_bytes > 8 * 1024 * 1024 {
        bail!("payload size must not exceed 8 MiB");
    }
    Ok(Options {
        endpoint,
        bucket,
        key,
        payload_bytes,
        rlimit_as_mib,
    })
}

fn validate_loopback_endpoint(endpoint: &str) -> Result<()> {
    let authority = endpoint
        .strip_prefix("http://")
        .or_else(|| endpoint.strip_prefix("https://"))
        .context("endpoint must use http:// or https://")?;
    if authority.contains('/') || authority.contains('@') || authority.is_empty() {
        bail!("endpoint must be a loopback origin without path or userinfo");
    }
    let (host, port) = if let Some(rest) = authority.strip_prefix('[') {
        let (host, suffix) = rest.split_once(']').context("invalid IPv6 endpoint")?;
        (
            host,
            suffix
                .strip_prefix(':')
                .context("endpoint must include port")?,
        )
    } else {
        let (host, port) = authority
            .rsplit_once(':')
            .context("endpoint must include port")?;
        (host, port)
    };
    let port: u16 = port.parse().context("endpoint port must be 1..=65535")?;
    if port == 0 {
        bail!("endpoint port must be 1..=65535");
    }
    let loopback = host
        .parse::<IpAddr>()
        .map(|ip| ip.is_loopback())
        .unwrap_or(false);
    if !loopback {
        bail!("endpoint host must be a literal loopback IP address");
    }
    Ok(())
}

#[cfg(target_os = "linux")]
fn set_address_space_limit(mib: u64) -> Result<()> {
    use std::mem::MaybeUninit;
    let bytes = mib.checked_mul(1024 * 1024).context("RLIMIT_AS overflow")?;
    let mut old = MaybeUninit::<libc::rlimit>::uninit();
    if unsafe { libc::getrlimit(libc::RLIMIT_AS, old.as_mut_ptr()) } != 0 {
        return Err(std::io::Error::last_os_error()).context("getrlimit RLIMIT_AS");
    }
    let old = unsafe { old.assume_init() };
    let requested = bytes as libc::rlim_t;
    if requested < current_vmsize_bytes()? as libc::rlim_t {
        bail!("RLIMIT_AS {bytes} is below current VmSize; setting it would not evict mappings");
    }
    let limit = libc::rlimit {
        rlim_cur: requested,
        rlim_max: old.rlim_max.min(requested),
    };
    if unsafe { libc::setrlimit(libc::RLIMIT_AS, &limit) } != 0 {
        return Err(std::io::Error::last_os_error()).context("setrlimit RLIMIT_AS");
    }
    let mut actual = MaybeUninit::<libc::rlimit>::uninit();
    if unsafe { libc::getrlimit(libc::RLIMIT_AS, actual.as_mut_ptr()) } != 0 {
        return Err(std::io::Error::last_os_error()).context("read back RLIMIT_AS");
    }
    let actual = unsafe { actual.assume_init() };
    if actual.rlim_cur != requested {
        bail!("RLIMIT_AS readback differs from requested value");
    }
    eprintln!(
        "TELEMETRY_PROBE_RLIMIT_AS requested_bytes={bytes} readback_bytes={}",
        actual.rlim_cur
    );
    Ok(())
}

#[cfg(not(target_os = "linux"))]
fn set_address_space_limit(_: u64) -> Result<()> {
    bail!("RLIMIT_AS probe is supported only on Linux")
}

struct StatusBuffer {
    bytes: [u8; 4096],
    len: usize,
}

fn current_vmsize_bytes() -> Result<u64> {
    let status = read_proc_status()?;
    parse_status_kib(status.as_str()?, "VmSize")?
        .checked_mul(1024)
        .context("VmSize overflow")
}

fn read_proc_status() -> Result<StatusBuffer> {
    use std::io::Read;
    let mut bytes = [0u8; 4096];
    let mut file = fs::File::open("/proc/self/status").context("open /proc/self/status")?;
    let count = file.read(&mut bytes)?;
    Ok(StatusBuffer { bytes, len: count })
}

impl StatusBuffer {
    fn as_str(&self) -> Result<&str> {
        std::str::from_utf8(&self.bytes[..self.len]).context("/proc/self/status is not UTF-8")
    }
}

fn parse_status_kib(status: &str, field: &str) -> Result<u64> {
    let line = status
        .lines()
        .find(|line| {
            line.strip_prefix(field)
                .is_some_and(|tail| tail.starts_with(':'))
        })
        .with_context(|| format!("missing {field} in /proc/self/status"))?;
    line.split_whitespace()
        .nth(1)
        .context("missing status value")?
        .parse()
        .context("invalid status value")
}

fn snapshot(boundary: &str) {
    #[cfg(unix)]
    {
        let mut usage = std::mem::MaybeUninit::<libc::rusage>::uninit();
        if unsafe { libc::getrusage(libc::RUSAGE_SELF, usage.as_mut_ptr()) } == 0 {
            let usage = unsafe { usage.assume_init() };
            // Darwin reports bytes; Linux reports KiB. This includes process
            // mappings and native memory and is observational, not a heap cap.
            let multiplier = if cfg!(target_os = "macos") {
                1u64
            } else {
                1024
            };
            eprintln!(
                "TELEMETRY_PROBE_OS boundary={boundary} max_rss_bytes={}",
                (usage.ru_maxrss as u64).saturating_mul(multiplier)
            );
        }
    }
    if Path::new("/proc/self/status").exists() {
        if let Ok(status) = read_proc_status() {
            let value = |field| {
                status
                    .as_str()
                    .and_then(|text| parse_status_kib(text, field))
                    .ok()
            };
            eprintln!("TELEMETRY_PROBE_PROCESS boundary={boundary} vm_size_kib={:?} vm_rss_kib={:?} vm_hwm_kib={:?}", value("VmSize"), value("VmRSS"), value("VmHWM"));
        }
    }
    ALLOCATOR.write_report(boundary);
}

fn main() -> Result<()> {
    let opts = options()?;
    if let Some(mib) = opts.rlimit_as_mib {
        set_address_space_limit(mib)?;
    }
    snapshot("startup");
    let runtime = match tokio::runtime::Builder::new_current_thread()
        .enable_all()
        .max_blocking_threads(2)
        .thread_stack_size(1024 * 1024)
        .build()
    {
        Ok(runtime) => runtime,
        Err(error) => {
            snapshot("runtime_build_error");
            return Err(error.into());
        }
    };
    let result = runtime.block_on(run(opts));
    if result.is_err() {
        snapshot("error_before_runtime_drop");
    }
    drop(runtime);
    snapshot("after_runtime_drop");
    result
}

async fn run(opts: Options) -> Result<()> {
    let config = Config::builder()
        .behavior_version_latest()
        .region(Region::new("us-east-1"))
        .credentials_provider(Credentials::new(
            "probe-access-key",
            "probe-secret-key",
            None,
            None,
            "telemetry-memory-probe",
        ))
        .endpoint_url(&opts.endpoint)
        .force_path_style(true)
        .build();
    let client = Client::from_conf(config);
    snapshot("client_ready");

    if let (Some(bucket), Some(key)) = (opts.bucket, opts.key) {
        let (path, digest) = ProbePayload::create(opts.payload_bytes)?;
        let first = edinburgh_granular_v3::s3::put_immutable_file(
            &client,
            &bucket,
            &key,
            &path.0,
            &digest,
            opts.payload_bytes as u64,
        )
        .await
        .context("fixture first immutable PUT")?;
        if first["outcome"] != "ACKNOWLEDGED" {
            bail!("first immutable PUT did not report ACKNOWLEDGED");
        }
        let reconciled = edinburgh_granular_v3::s3::put_immutable_file(
            &client,
            &bucket,
            &key,
            &path.0,
            &digest,
            opts.payload_bytes as u64,
        )
        .await
        .context("fixture repeated immutable PUT and HEAD/GET reconciliation")?;
        if reconciled["outcome"] != "RECONCILED_EXISTING_CONTENT_IDENTITY" {
            bail!("repeated immutable PUT did not exercise content reconciliation");
        }
        snapshot("fixture_put_reconcile_get_complete");
    }
    snapshot("end");
    Ok(())
}

struct ProbePayload(PathBuf);

impl ProbePayload {
    fn create(length: usize) -> Result<(Self, String)> {
        use sha2::{Digest, Sha256};
        use std::io::Write;
        let path = env::temp_dir().join(format!(
            "telemetry-memory-probe-{}.bin",
            uuid::Uuid::new_v4()
        ));
        let mut file = fs::OpenOptions::new()
            .write(true)
            .create_new(true)
            .open(&path)?;
        let mut hash = Sha256::new();
        let block = [b'x'; 16 * 1024];
        let mut remaining = length;
        while remaining > 0 {
            let count = remaining.min(block.len());
            file.write_all(&block[..count])?;
            hash.update(&block[..count]);
            remaining -= count;
        }
        file.sync_all()?;
        Ok((Self(path), format!("{:x}", hash.finalize())))
    }
}

impl Drop for ProbePayload {
    fn drop(&mut self) {
        let _ = fs::remove_file(&self.0);
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn endpoint_requires_loopback_http_origin() {
        for valid in [
            "http://127.0.0.1:9000",
            "https://127.0.0.1:9000",
            "http://[::1]:9000",
        ] {
            assert!(validate_loopback_endpoint(valid).is_ok(), "{valid}");
        }
        for invalid in [
            "http://example.com:9000",
            "http://localhost:9000",
            "http://127.0.0.1:9000/path",
            "http://user@localhost:9000",
        ] {
            assert!(validate_loopback_endpoint(invalid).is_err(), "{invalid}");
        }
    }
    #[test]
    fn parses_proc_status_memory_values() {
        let sample = "Name:\tprobe\nVmSize:\t1234 kB\nVmRSS:\t432 kB\nVmHWM:\t456 kB\n";
        assert_eq!(parse_status_kib(sample, "VmSize").unwrap(), 1234);
        assert_eq!(parse_status_kib(sample, "VmHWM").unwrap(), 456);
    }
}
