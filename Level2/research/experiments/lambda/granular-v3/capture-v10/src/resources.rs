//! Process samples use their own clock domain; they are not query-isolated CPU or memory.
use crate::elapsed;
use granular_trace::{PoolClass, PoolLease, TelemetryMemoryPool};
use serde_json::{json, Value};
use std::{
    io::{BufWriter, Read, Write},
    path::{Path, PathBuf},
    sync::{Arc, Condvar, Mutex},
    thread,
    time::{Duration, Instant},
};
const PROC_TEXT_CAP: usize = 16 * 1024;
const WORKSPACE_ENTRY_CAP: usize = 4096;
const WORKSPACE_DIRECTORY_CAP: usize = 256;

fn read_text_capped(path: &Path, cap: usize) -> std::io::Result<Option<String>> {
    let file = match std::fs::File::open(path) {
        Ok(file) => file,
        Err(error) if error.kind() == std::io::ErrorKind::NotFound => return Ok(None),
        Err(error) => return Err(error),
    };
    let mut bytes = Vec::new();
    bytes
        .try_reserve_exact(cap.saturating_add(1))
        .map_err(std::io::Error::other)?;
    file.take(cap.saturating_add(1) as u64)
        .read_to_end(&mut bytes)?;
    let truncated = bytes.len() > cap;
    bytes.truncate(cap);
    let mut text = String::from_utf8_lossy(&bytes).into_owned();
    if truncated {
        text.push_str("\n[TRUNCATED_AT_TELEMETRY_CAP]");
    }
    Ok(Some(text))
}

pub fn snapshot() -> Value {
    let mut usage = std::mem::MaybeUninit::<libc::rusage>::uninit();
    let cpu = if unsafe { libc::getrusage(libc::RUSAGE_SELF, usage.as_mut_ptr()) } == 0 {
        let u = unsafe { usage.assume_init() };
        json!({"user_cpu_ns":u.ru_utime.tv_sec as i128*1_000_000_000+u.ru_utime.tv_usec as i128*1000,"system_cpu_ns":u.ru_stime.tv_sec as i128*1_000_000_000+u.ru_stime.tv_usec as i128*1000,"max_rss_native":u.ru_maxrss,"max_rss_unit":if cfg!(target_os="macos"){"bytes"}else{"KiB"},"minor_faults":u.ru_minflt,"major_faults":u.ru_majflt,"voluntary_context_switches":u.ru_nvcsw,"involuntary_context_switches":u.ru_nivcsw})
    } else {
        Value::Null
    };
    let mut cgroup = serde_json::Map::new();
    for name in ["cpu.stat", "memory.current", "memory.peak", "memory.events"] {
        cgroup.insert(
            name.into(),
            read_text_capped(
                Path::new("/sys/fs/cgroup").join(name).as_path(),
                PROC_TEXT_CAP,
            )
            .map(|value| value.map(Value::String).unwrap_or(Value::Null))
            .unwrap_or(Value::Null),
        );
    }
    json!({"scope":"process_including_collector","rusage":cpu,"proc_status":read_text_capped(Path::new("/proc/self/status"),PROC_TEXT_CAP).ok().flatten(),"proc_io":read_text_capped(Path::new("/proc/self/io"),PROC_TEXT_CAP).ok().flatten(),"proc_text_cap_bytes":PROC_TEXT_CAP,"open_fds":std::fs::read_dir("/proc/self/fd").ok().map(|r|r.count()),"cgroup":{"scope":"reported_cgroup_not_assumed_query_isolated","values":cgroup},"tmp_free_bytes":free_bytes(Path::new("/tmp")).ok()})
}
pub fn boundary(name: &str) {
    if let Some(context) = granular_trace::current() {
        context.metadata(format!("resource-boundary-{name}"), snapshot());
    }
}
fn workspace_usage(root: &Path) -> Value {
    let mut totals = std::collections::BTreeMap::<String, u64>::new();
    let mut pending = vec![root.to_path_buf()];
    let mut examined = 0;
    let mut directories = 0;
    let mut errors = 0;
    while let Some(dir) = pending.pop() {
        if examined >= WORKSPACE_ENTRY_CAP || directories >= WORKSPACE_DIRECTORY_CAP {
            break;
        }
        directories += 1;
        match std::fs::read_dir(dir) {
            Ok(entries) => {
                for entry in entries {
                    if examined >= WORKSPACE_ENTRY_CAP {
                        break;
                    }
                    examined += 1;
                    match entry {
                        Ok(entry) => match entry.file_type() {
                            Ok(kind) if kind.is_dir() => {
                                if pending.len() + directories < WORKSPACE_DIRECTORY_CAP {
                                    pending.push(entry.path())
                                }
                            }
                            Ok(kind) if kind.is_file() => {
                                let path = entry.path();
                                let relative = path.strip_prefix(root).unwrap_or(&path);
                                let category = match relative
                                    .components()
                                    .next()
                                    .and_then(|c| c.as_os_str().to_str())
                                {
                                    Some("trace") => "trace_spool",
                                    Some("spill") => "spill",
                                    Some("auxiliary") => "result_or_sink_workspace",
                                    _ if path.extension().is_some_and(|e| e == "parquet") => {
                                        "input"
                                    }
                                    _ => "evidence_workspace",
                                };
                                if let Ok(m) = entry.metadata() {
                                    *totals.entry(category.into()).or_default() += m.len()
                                } else {
                                    errors += 1
                                }
                            }
                            _ => errors += 1,
                        },
                        Err(_) => errors += 1,
                    }
                }
            }
            Err(_) => errors += 1,
        }
    }
    json!({"scope":"attempt_directory","bytes_by_role":totals,"examined_entries":examined,"entry_cap":WORKSPACE_ENTRY_CAP,"examined_directories":directories,"directory_cap":WORKSPACE_DIRECTORY_CAP,"errors":errors,"availability":if pending.is_empty()&&examined<WORKSPACE_ENTRY_CAP&&errors==0{"MEASURED"}else{"PARTIAL"}})
}
pub fn free_bytes(path: &Path) -> std::io::Result<u64> {
    use std::os::unix::ffi::OsStrExt;
    let p = std::ffi::CString::new(path.as_os_str().as_bytes())?;
    let mut v = std::mem::MaybeUninit::<libc::statvfs>::uninit();
    if unsafe { libc::statvfs(p.as_ptr(), v.as_mut_ptr()) } != 0 {
        return Err(std::io::Error::last_os_error());
    };
    let v = unsafe { v.assume_init() };
    Ok(v.f_bavail as u64 * v.f_frsize as u64)
}
pub struct Sampler {
    stop: Arc<(Mutex<bool>, Condvar)>,
    thread: Option<thread::JoinHandle<std::io::Result<Value>>>,
}
impl Sampler {
    pub fn start(path: PathBuf) -> std::io::Result<Self> {
        Self::start_inner(path, None)
    }
    pub fn start_with_pool(path: PathBuf, pool: Arc<TelemetryMemoryPool>) -> std::io::Result<Self> {
        let lease = pool.reserve(PoolClass::Sampler, 2 * 1024 * 1024)?;
        Self::start_inner(path, Some(lease))
    }
    fn start_inner(path: PathBuf, lease: Option<PoolLease>) -> std::io::Result<Self> {
        let workspace = path.parent().unwrap_or(Path::new("/tmp")).to_path_buf();
        let file = std::fs::File::create(path)?;
        let stop = Arc::new((Mutex::new(false), Condvar::new()));
        let s = stop.clone();
        let thread = thread::spawn(move || {
            // The lease accounts for the sampler's bounded project-owned workspace
            // for the full sampling interval. OS/procfs and serde internals are not
            // an allocator-level RSS guarantee.
            let _pool_lease = lease;
            let origin = Instant::now();
            let utc_anchor_ns = std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap_or_default()
                .as_nanos()
                .to_string();
            let clock_domain = format!("sampler-{}", uuid::Uuid::new_v4());
            let mut file = BufWriter::with_capacity(64 * 1024, file);
            let mut count = 0;
            let mut missed = 0;
            let mut overhead = 0u64;
            let mut next = origin;
            loop {
                let t = Instant::now();
                let record = json!({"schema_version":3,"clock_domain":clock_domain,"utc_anchor_ns":utc_anchor_ns,"offset_ns":elapsed(origin),"sample":snapshot(),"workspace":workspace_usage(&workspace)});
                serde_json::to_writer(&mut file, &record)?;
                file.write_all(b"\n")?;
                count += 1;
                overhead += elapsed(t);
                next += Duration::from_millis(100);
                while next < Instant::now() {
                    missed += 1;
                    next += Duration::from_millis(100)
                }
                let (lock, cv) = &*s;
                let guard = lock.lock().unwrap();
                if *guard {
                    break;
                }
                let (guard, _) = cv
                    .wait_timeout(guard, next.saturating_duration_since(Instant::now()))
                    .unwrap();
                if *guard {
                    break;
                }
            }
            file.flush()?;
            file.get_ref().sync_all()?;
            Ok(
                json!({"clock_domain":clock_domain,"utc_anchor_ns":utc_anchor_ns,"samples":count,"missed_ticks":missed,"overhead_ns":overhead,"buffer_bytes":65536,"target_interval_ns":100_000_000,"complete":true}),
            )
        });
        Ok(Self {
            stop,
            thread: Some(thread),
        })
    }
    pub fn finish(mut self) -> std::io::Result<Value> {
        self.stop_now();
        self.thread
            .take()
            .unwrap()
            .join()
            .map_err(|_| std::io::Error::other("sampler panicked"))?
    }
    fn stop_now(&self) {
        let (l, c) = &*self.stop;
        *l.lock().unwrap() = true;
        c.notify_all();
    }
}
impl Drop for Sampler {
    fn drop(&mut self) {
        self.stop_now();
        if let Some(t) = self.thread.take() {
            let _ = t.join();
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn capped_proc_reader_limits_source_and_marks_truncation() {
        let path = std::env::temp_dir().join(format!("granular-proc-{}.txt", uuid::Uuid::new_v4()));
        std::fs::write(&path, b"0123456789abcdef").unwrap();
        let value = read_text_capped(&path, 8).unwrap().unwrap();
        assert!(value.starts_with("01234567"));
        assert!(value.ends_with("[TRUNCATED_AT_TELEMETRY_CAP]"));
        std::fs::remove_file(path).unwrap();
    }

    #[test]
    fn capped_proc_reader_preserves_complete_short_input() {
        let path = std::env::temp_dir().join(format!("granular-proc-{}.txt", uuid::Uuid::new_v4()));
        std::fs::write(&path, b"short").unwrap();
        assert_eq!(
            read_text_capped(&path, 8).unwrap().as_deref(),
            Some("short")
        );
        std::fs::remove_file(path).unwrap();
    }
}
