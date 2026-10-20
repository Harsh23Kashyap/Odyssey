//! Process samples use their own clock domain; they are not query-isolated CPU or memory.
use crate::elapsed;
use granular_trace::{PoolClass, PoolLease, TelemetryMemoryPool};
use serde::{ser::SerializeMap, Serialize, Serializer};
use serde_json::{json, Value};
#[cfg(unix)]
use std::os::{
    fd::{AsRawFd, FromRawFd},
    unix::ffi::OsStrExt,
};
use std::{
    io::{BufWriter, Read, Write},
    path::{Path, PathBuf},
    sync::{Arc, Condvar, Mutex},
    thread,
    time::{Duration, Instant},
};
const PROC_TEXT_CAP: usize = 16 * 1024;
#[path = "resources/target_process.rs"]
mod target_process;
pub use target_process::{discover_target_identity, write_target_process_snapshot, TargetIdentity};
const WORKSPACE_ENTRY_CAP: usize = 4096;
const WORKSPACE_DIRECTORY_CAP: usize = 256;

// Procfs text remains inline until serialization; no intermediate byte Vec or
// owned String is created. Invalid UTF-8 uses a fixed replacement workspace.
struct ProcText {
    bytes: [u8; PROC_TEXT_CAP + 1],
    len: usize,
    truncated: bool,
}
impl Serialize for ProcText {
    fn serialize<S: Serializer>(&self, serializer: S) -> Result<S::Ok, S::Error> {
        const MARKER: &[u8] = b"\n[TRUNCATED_AT_TELEMETRY_CAP]";
        let input = &self.bytes[..self.len];
        if !self.truncated {
            if let Ok(text) = std::str::from_utf8(input) {
                return serializer.serialize_str(text);
            }
        }
        let mut repaired = [0u8; PROC_TEXT_CAP * 3 + 32];
        let mut used = 0;
        let mut remaining = input;
        while !remaining.is_empty() {
            match std::str::from_utf8(remaining) {
                Ok(_) => {
                    repaired[used..used + remaining.len()].copy_from_slice(remaining);
                    used += remaining.len();
                    break;
                }
                Err(error) => {
                    let valid = error.valid_up_to();
                    repaired[used..used + valid].copy_from_slice(&remaining[..valid]);
                    used += valid;
                    repaired[used..used + 3].copy_from_slice("�".as_bytes());
                    used += 3;
                    remaining =
                        &remaining[valid + error.error_len().unwrap_or(remaining.len() - valid)..];
                }
            }
        }
        if self.truncated {
            repaired[used..used + MARKER.len()].copy_from_slice(MARKER);
            used += MARKER.len();
        }
        serializer.serialize_str(
            std::str::from_utf8(&repaired[..used]).map_err(serde::ser::Error::custom)?,
        )
    }
}
fn read_text_capped(path: &Path, cap: usize) -> std::io::Result<Option<ProcText>> {
    if cap > PROC_TEXT_CAP {
        return Err(std::io::Error::new(
            std::io::ErrorKind::InvalidInput,
            "proc text cap exceeds fixed workspace",
        ));
    }
    let mut file = match std::fs::File::open(path) {
        Ok(file) => file,
        Err(error) if error.kind() == std::io::ErrorKind::NotFound => return Ok(None),
        Err(error) => return Err(error),
    };
    let mut text = ProcText {
        bytes: [0; PROC_TEXT_CAP + 1],
        len: 0,
        truncated: false,
    };
    while text.len <= cap {
        match file.read(&mut text.bytes[text.len..cap + 1]) {
            Ok(0) => break,
            Ok(count) => text.len += count,
            Err(error) if error.kind() == std::io::ErrorKind::Interrupted => continue,
            Err(error) => return Err(error),
        }
    }
    text.truncated = text.len > cap;
    text.len = text.len.min(cap);
    Ok(Some(text))
}
#[derive(Serialize)]
struct Usage {
    user_cpu_ns: i128,
    system_cpu_ns: i128,
    max_rss_native: libc::c_long,
    max_rss_unit: &'static str,
    minor_faults: libc::c_long,
    major_faults: libc::c_long,
    voluntary_context_switches: libc::c_long,
    involuntary_context_switches: libc::c_long,
}
#[derive(Serialize)]
struct CgroupValues {
    #[serde(rename = "cpu.stat")]
    cpu_stat: Option<ProcText>,
    #[serde(rename = "memory.current")]
    memory_current: Option<ProcText>,
    #[serde(rename = "memory.peak")]
    memory_peak: Option<ProcText>,
    #[serde(rename = "memory.events")]
    memory_events: Option<ProcText>,
}
#[derive(Serialize)]
struct Cgroup {
    scope: &'static str,
    values: CgroupValues,
}
#[derive(Serialize)]
struct ProcessSnapshot {
    scope: &'static str,
    rusage: Option<Usage>,
    proc_status: Option<ProcText>,
    proc_io: Option<ProcText>,
    proc_text_cap_bytes: usize,
    open_fds: Option<usize>,
    cgroup: Cgroup,
    tmp_free_bytes: Option<u64>,
}
fn process_snapshot() -> ProcessSnapshot {
    let mut usage = std::mem::MaybeUninit::<libc::rusage>::uninit();
    let rusage = if unsafe { libc::getrusage(libc::RUSAGE_SELF, usage.as_mut_ptr()) } == 0 {
        let u = unsafe { usage.assume_init() };
        Some(Usage {
            user_cpu_ns: u.ru_utime.tv_sec as i128 * 1_000_000_000
                + u.ru_utime.tv_usec as i128 * 1000,
            system_cpu_ns: u.ru_stime.tv_sec as i128 * 1_000_000_000
                + u.ru_stime.tv_usec as i128 * 1000,
            max_rss_native: u.ru_maxrss,
            max_rss_unit: if cfg!(target_os = "macos") {
                "bytes"
            } else {
                "KiB"
            },
            minor_faults: u.ru_minflt,
            major_faults: u.ru_majflt,
            voluntary_context_switches: u.ru_nvcsw,
            involuntary_context_switches: u.ru_nivcsw,
        })
    } else {
        None
    };
    let read = |path: &str| {
        read_text_capped(Path::new(path), PROC_TEXT_CAP)
            .ok()
            .flatten()
    };
    ProcessSnapshot {
        scope: "process_including_collector",
        rusage,
        proc_status: read("/proc/self/status"),
        proc_io: read("/proc/self/io"),
        proc_text_cap_bytes: PROC_TEXT_CAP,
        open_fds: std::fs::read_dir("/proc/self/fd").ok().map(|r| r.count()),
        cgroup: Cgroup {
            scope: "reported_cgroup_not_assumed_query_isolated",
            values: CgroupValues {
                cpu_stat: read("/sys/fs/cgroup/cpu.stat"),
                memory_current: read("/sys/fs/cgroup/memory.current"),
                memory_peak: read("/sys/fs/cgroup/memory.peak"),
                memory_events: read("/sys/fs/cgroup/memory.events"),
            },
        },
        tmp_free_bytes: free_bytes(Path::new("/tmp")).ok(),
    }
}
pub fn snapshot() -> Value {
    // Compatibility callers still request a Value. The periodic sampler and
    // boundary metadata serialize the typed snapshot directly.
    serde_json::to_value(process_snapshot()).expect("resource snapshot serialization")
}
pub fn boundary(name: &str) {
    if let Some(context) = granular_trace::current() {
        granular_trace::telemetry_allocations(|| {
            context.metadata_ref(
                format_args!("resource-boundary-{name}"),
                &process_snapshot(),
            );
        });
    }
}
const ROLE_NAMES: [&str; 5] = [
    "trace_spool",
    "spill",
    "result_or_sink_workspace",
    "input",
    "evidence_workspace",
];
#[derive(Default)]
struct RoleBytes([Option<u64>; 5]);
impl Serialize for RoleBytes {
    fn serialize<S: Serializer>(&self, serializer: S) -> Result<S::Ok, S::Error> {
        let mut map = serializer.serialize_map(Some(self.0.iter().flatten().count()))?;
        for (name, value) in ROLE_NAMES.iter().zip(self.0) {
            if let Some(bytes) = value {
                map.serialize_entry(name, &bytes)?;
            }
        }
        map.end()
    }
}
#[derive(Serialize)]
struct WorkspaceUsage {
    scope: &'static str,
    bytes_by_role: RoleBytes,
    examined_entries: usize,
    entry_cap: usize,
    examined_directories: usize,
    directory_cap: usize,
    errors: usize,
    availability: &'static str,
}
/// Stream the same workspace record used by the sampler for offline qualification.
pub fn write_workspace_snapshot(root: &Path, output: impl Write) -> serde_json::Result<()> {
    serde_json::to_writer(output, &workspace_usage(root))
}
fn workspace_usage(root: &Path) -> WorkspaceUsage {
    let mut totals = RoleBytes::default();
    // Keep only bounded directory handles. openat/fstatat operate relative to
    // each handle, so traversal never constructs a Vec<PathBuf> or per-entry
    // joined PathBuf. The stack capacity equals the directory admission cap.
    let mut pending: [Option<PendingDirectory>; WORKSPACE_DIRECTORY_CAP] =
        std::array::from_fn(|_| None);
    let mut pending_len = 0;
    #[cfg(unix)]
    let root_fd = {
        let bytes = root.as_os_str().as_bytes();
        let mut path = [0u8; 4097];
        if bytes.len() > 4096 || bytes.contains(&0) {
            -1
        } else {
            path[..bytes.len()].copy_from_slice(bytes);
            // The fixed buffer already supplies the terminating NUL.
            unsafe {
                libc::open(
                    path.as_ptr().cast(),
                    libc::O_RDONLY | libc::O_DIRECTORY | libc::O_CLOEXEC,
                )
            }
        }
    };
    #[cfg(unix)]
    if root_fd >= 0 {
        // SAFETY: open returned a new descriptor which is transferred into File.
        pending[0] = Some(PendingDirectory {
            file: unsafe { std::fs::File::from_raw_fd(root_fd) },
            root_role: None,
            root_component_seen: false,
        });
        pending_len = 1;
    }
    let mut examined = 0;
    let mut directories = 0;
    let mut errors = 0;
    let mut traversal_truncated = false;
    #[cfg(unix)]
    if pending_len == 0 {
        errors += 1;
    }
    while pending_len > 0 {
        if examined >= WORKSPACE_ENTRY_CAP || directories >= WORKSPACE_DIRECTORY_CAP {
            break;
        }
        pending_len -= 1;
        let directory = pending[pending_len]
            .take()
            .expect("occupied directory stack slot");
        directories += 1;
        #[cfg(unix)]
        {
            let mut entries = match DirectoryEntries::new(directory.file) {
                Ok(entries) => entries,
                Err(_) => {
                    errors += 1;
                    continue;
                }
            };
            let fd = entries.fd();
            loop {
                let name = match entries.next_name() {
                    Ok(Some(name)) => name,
                    Ok(None) => break,
                    Err(_) => {
                        errors += 1;
                        break;
                    }
                };
                let bytes = name.to_bytes();
                if bytes == b"." || bytes == b".." {
                    continue;
                }
                if examined >= WORKSPACE_ENTRY_CAP {
                    break;
                }
                examined += 1;
                let mut stat = std::mem::MaybeUninit::<libc::stat>::uninit();
                // SAFETY: name and stat pointers are valid; no symlink following matches file_type().
                if unsafe {
                    libc::fstatat(
                        fd,
                        name.as_ptr(),
                        stat.as_mut_ptr(),
                        libc::AT_SYMLINK_NOFOLLOW,
                    )
                } != 0
                {
                    errors += 1;
                    continue;
                }
                let stat = unsafe { stat.assume_init() };
                let kind = stat.st_mode & libc::S_IFMT;
                if kind == libc::S_IFDIR {
                    if pending_len + directories < WORKSPACE_DIRECTORY_CAP {
                        // SAFETY: openat returns a fresh descriptor on success.
                        let child_fd = unsafe {
                            libc::openat(
                                fd,
                                name.as_ptr(),
                                libc::O_RDONLY
                                    | libc::O_DIRECTORY
                                    | libc::O_CLOEXEC
                                    | libc::O_NOFOLLOW,
                            )
                        };
                        if child_fd < 0 {
                            errors += 1;
                        } else {
                            // SAFETY: child_fd ownership moves into File.
                            pending[pending_len] = Some(PendingDirectory {
                                file: unsafe { std::fs::File::from_raw_fd(child_fd) },
                                root_role: if directory.root_component_seen {
                                    directory.root_role
                                } else {
                                    role_for_name(bytes)
                                },
                                root_component_seen: true,
                            });
                            pending_len += 1;
                        }
                    } else {
                        traversal_truncated = true;
                    }
                } else if kind == libc::S_IFREG {
                    let category = directory.root_role.unwrap_or_else(|| {
                        if !directory.root_component_seen {
                            if let Some(role) = role_for_name(bytes) {
                                return role;
                            }
                        }
                        let path = Path::new(std::ffi::OsStr::from_bytes(bytes));
                        if path
                            .extension()
                            .is_some_and(|extension| extension == "parquet")
                        {
                            3
                        } else {
                            4
                        }
                    });
                    let total = totals.0[category].get_or_insert(0);
                    if let Some(next) = total.checked_add(stat.st_size.max(0) as u64) {
                        *total = next;
                    } else {
                        errors += 1;
                    }
                } else {
                    errors += 1;
                }
            }
        }
    }
    WorkspaceUsage {
        scope: "attempt_directory",
        bytes_by_role: totals,
        examined_entries: examined,
        entry_cap: WORKSPACE_ENTRY_CAP,
        examined_directories: directories,
        directory_cap: WORKSPACE_DIRECTORY_CAP,
        errors,
        availability: if pending_len == 0
            && !traversal_truncated
            && examined < WORKSPACE_ENTRY_CAP
            && errors == 0
        {
            "MEASURED"
        } else {
            "PARTIAL"
        },
    }
}

#[cfg(unix)]
struct PendingDirectory {
    file: std::fs::File,
    root_role: Option<usize>,
    root_component_seen: bool,
}
// Linux uses getdents64 into fixed storage rather than libc DIR's native heap buffer.
#[cfg(target_os = "linux")]
struct DirectoryEntries {
    file: std::fs::File,
    bytes: [u8; 8192],
    length: usize,
    position: usize,
}
#[cfg(target_os = "linux")]
impl DirectoryEntries {
    fn new(file: std::fs::File) -> std::io::Result<Self> {
        Ok(Self {
            file,
            bytes: [0; 8192],
            length: 0,
            position: 0,
        })
    }
    fn fd(&self) -> libc::c_int {
        self.file.as_raw_fd()
    }
    fn next_name(&mut self) -> std::io::Result<Option<&std::ffi::CStr>> {
        loop {
            if self.position == self.length {
                let count = unsafe {
                    libc::syscall(
                        libc::SYS_getdents64,
                        self.fd(),
                        self.bytes.as_mut_ptr(),
                        self.bytes.len(),
                    )
                };
                if count < 0 {
                    let error = std::io::Error::last_os_error();
                    if error.kind() == std::io::ErrorKind::Interrupted {
                        continue;
                    }
                    return Err(error);
                }
                if count == 0 {
                    return Ok(None);
                }
                if count as usize > self.bytes.len() {
                    return Err(std::io::ErrorKind::InvalidData.into());
                }
                self.length = count as usize;
                self.position = 0;
            }
            let start = self.position;
            let length = linux_directory_record(&self.bytes[start..self.length])?.0;
            self.position += length;
            // readdir omits deleted directory slots; retain that behavior.
            if self.bytes[start..start + 8] == [0; 8] {
                continue;
            }
            // Borrow the validated name only after all loop-continuation paths.
            return Ok(Some(
                linux_directory_record(&self.bytes[start..start + length])?.1,
            ));
        }
    }
}
// linux_dirent64 has fixed inode/off/reclen/type fields before its NUL-terminated name.
#[cfg(any(target_os = "linux", test))]
fn linux_directory_record(bytes: &[u8]) -> std::io::Result<(usize, &std::ffi::CStr)> {
    if bytes.len() < 20 {
        return Err(std::io::ErrorKind::InvalidData.into());
    }
    let length = u16::from_ne_bytes([bytes[16], bytes[17]]) as usize;
    if length < 20 || length > bytes.len() {
        return Err(std::io::ErrorKind::InvalidData.into());
    }
    let name = std::ffi::CStr::from_bytes_until_nul(&bytes[19..length])
        .map_err(|_| std::io::Error::from(std::io::ErrorKind::InvalidData))?;
    Ok((length, name))
}
#[cfg(target_os = "macos")]
struct DirectoryEntries(*mut libc::DIR);
#[cfg(target_os = "macos")]
impl DirectoryEntries {
    fn new(file: std::fs::File) -> std::io::Result<Self> {
        use std::os::fd::IntoRawFd;
        let fd = file.into_raw_fd();
        let stream = unsafe { libc::fdopendir(fd) };
        if stream.is_null() {
            let error = std::io::Error::last_os_error();
            unsafe {
                libc::close(fd);
            }
            Err(error)
        } else {
            Ok(Self(stream))
        }
    }
    fn fd(&self) -> libc::c_int {
        unsafe { libc::dirfd(self.0) }
    }
    fn next_name(&mut self) -> std::io::Result<Option<&std::ffi::CStr>> {
        set_errno(0);
        let entry = unsafe { libc::readdir(self.0) };
        if entry.is_null() {
            if get_errno() != 0 {
                Err(std::io::Error::last_os_error())
            } else {
                Ok(None)
            }
        } else {
            Ok(Some(unsafe {
                std::ffi::CStr::from_ptr((*entry).d_name.as_ptr())
            }))
        }
    }
}
#[cfg(target_os = "macos")]
impl Drop for DirectoryEntries {
    fn drop(&mut self) {
        unsafe {
            libc::closedir(self.0);
        }
    }
}
#[cfg(unix)]
fn role_for_name(name: &[u8]) -> Option<usize> {
    match name {
        b"trace" => Some(0),
        b"spill" => Some(1),
        b"auxiliary" => Some(2),
        _ => None,
    }
}
#[cfg(target_os = "macos")]
fn set_errno(value: i32) {
    unsafe {
        *libc::__error() = value;
    }
}
#[cfg(target_os = "macos")]
fn get_errno() -> i32 {
    unsafe { *libc::__error() }
}
#[derive(Serialize)]
struct SampleRecord<'a> {
    schema_version: u32,
    clock_domain: &'a str,
    utc_anchor_ns: &'a str,
    offset_ns: u64,
    sample: ProcessSnapshot,
    workspace: WorkspaceUsage,
}

#[derive(Serialize)]
struct TargetSampleRecord<'a> {
    schema_version: u32,
    sampler_pid: u32,
    clock_domain: &'a str,
    utc_anchor_ns: &'a str,
    offset_ns: u64,
    target: target_process::TargetProcessRecord,
    /// This is the sampler/helper process, never target worker telemetry.
    sampler_process: ProcessSnapshot,
    workspace: WorkspaceUsage,
}

/// Periodic sampler for a previously discovered PID/start-tick identity.
/// Schema-3 `Sampler` remains the existing self-sampler API.
pub struct TargetSampler {
    stop: Arc<(Mutex<bool>, Condvar)>,
    thread: Option<thread::JoinHandle<std::io::Result<Value>>>,
}

impl TargetSampler {
    pub fn start_for_target(path: PathBuf, identity: TargetIdentity) -> std::io::Result<Self> {
        let workspace = path.parent().unwrap_or(Path::new("/tmp")).to_path_buf();
        let file = std::fs::OpenOptions::new()
            .write(true)
            .create_new(true)
            .open(path)?;
        let stop = Arc::new((Mutex::new(false), Condvar::new()));
        let signal = stop.clone();
        let thread = thread::Builder::new()
            .name("target-process-sampler".to_string())
            .stack_size(2 * 1024 * 1024)
            .spawn(move || {
                let sampler_pid = std::process::id();
                let origin = Instant::now();
                let utc_anchor_ns = std::time::SystemTime::now()
                    .duration_since(std::time::UNIX_EPOCH)
                    .unwrap_or_default()
                    .as_nanos()
                    .to_string();
                let clock_domain = format!("target-sampler-{}", uuid::Uuid::new_v4());
                let mut file = BufWriter::with_capacity(64 * 1024, file);
                let mut count = 0usize;
                let mut missed = 0usize;
                let mut overhead = 0u64;
                let mut next = origin;
                let mut termination_reason = "STOP_REQUESTED";
                let mut write_error = None;
                loop {
                    let sample_started = Instant::now();
                    let offset_ns = elapsed(origin);
                    let target = target_process::snapshot_for_target(identity);
                    let target_unavailable = target.terminal_unavailable();
                    let record = TargetSampleRecord {
                        schema_version: 4,
                        sampler_pid,
                        clock_domain: &clock_domain,
                        utc_anchor_ns: &utc_anchor_ns,
                        offset_ns,
                        target,
                        sampler_process: process_snapshot(),
                        workspace: workspace_usage(&workspace),
                    };
                    if let Err(error) = serde_json::to_writer(&mut file, &record) {
                        write_error = Some(error.to_string());
                        termination_reason = "WRITE_ERROR";
                        break;
                    }
                    if let Err(error) = file.write_all(b"\n") {
                        write_error = Some(error.to_string());
                        termination_reason = "WRITE_ERROR";
                        break;
                    }
                    count += 1;
                    overhead = overhead.saturating_add(elapsed(sample_started));
                    if target_unavailable {
                        termination_reason = "TARGET_UNAVAILABLE";
                        break;
                    }
                    next += Duration::from_millis(100);
                    while next < Instant::now() {
                        missed = missed.saturating_add(1);
                        next += Duration::from_millis(100);
                    }
                    let (lock, cv) = &*signal;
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
                let flush_error = file.flush().err().map(|error| error.to_string());
                let sync_error = file
                    .get_ref()
                    .sync_all()
                    .err()
                    .map(|error| error.to_string());
                let target_lost = termination_reason == "TARGET_UNAVAILABLE";
                let complete = write_error.is_none()
                    && flush_error.is_none()
                    && sync_error.is_none()
                    && !target_lost;
                let availability = if target_lost {
                    "PARTIAL_TARGET_UNAVAILABLE"
                } else if complete {
                    "COMPLETE"
                } else {
                    "ERROR"
                };
                Ok(json!({
                    "sampler_pid": sampler_pid,
                    "clock_domain": clock_domain,
                    "utc_anchor_ns": utc_anchor_ns,
                    "samples": count,
                    "missed_ticks": missed,
                    "overhead_ns": overhead,
                    "buffer_bytes": 65536,
                    "target_interval_ns": 100_000_000,
                    "termination_reason": termination_reason,
                    "write_error": write_error,
                    "flush_status": if flush_error.is_none() { "OK" } else { "ERROR" },
                    "flush_error": flush_error,
                    "sync_status": if sync_error.is_none() { "OK" } else { "ERROR" },
                    "sync_error": sync_error,
                    "availability": availability,
                    "complete": complete,
                }))
            })?;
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
            .map_err(|_| std::io::Error::other("target sampler panicked"))?
    }

    fn stop_now(&self) {
        let (lock, cv) = &*self.stop;
        *lock.lock().unwrap() = true;
        cv.notify_all();
    }
}

impl Drop for TargetSampler {
    fn drop(&mut self) {
        self.stop_now();
        if let Some(thread) = self.thread.take() {
            let _ = thread.join();
        }
    }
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
                let record = SampleRecord {
                    schema_version: 3,
                    clock_domain: &clock_domain,
                    utc_anchor_ns: &utc_anchor_ns,
                    offset_ns: elapsed(origin),
                    sample: process_snapshot(),
                    workspace: workspace_usage(&workspace),
                };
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
        let value = serde_json::to_value(value).unwrap();
        let text = value.as_str().unwrap();
        assert!(text.starts_with("01234567"));
        assert!(text.ends_with("[TRUNCATED_AT_TELEMETRY_CAP]"));
        std::fs::remove_file(path).unwrap();
    }

    #[test]
    fn capped_proc_reader_preserves_complete_short_input() {
        let path = std::env::temp_dir().join(format!("granular-proc-{}.txt", uuid::Uuid::new_v4()));
        std::fs::write(&path, b"short").unwrap();
        assert_eq!(
            serde_json::to_value(read_text_capped(&path, 8).unwrap()).unwrap(),
            json!("short")
        );
        std::fs::remove_file(path).unwrap();
    }
    #[test]
    fn fixed_proc_text_matches_lossy_utf8_and_truncation() {
        let path = std::env::temp_dir().join(format!("granular-proc-{}.txt", uuid::Uuid::new_v4()));
        for bytes in [
            b"a\xffb\xe2\x82".as_slice(),
            b"\xf0\x9f\x92\xa9zz".as_slice(),
            b"\xff\xff\xff".as_slice(),
        ] {
            std::fs::write(&path, bytes).unwrap();
            for cap in 0..=bytes.len() + 1 {
                let text = read_text_capped(&path, cap).unwrap().unwrap();
                let mut expected =
                    String::from_utf8_lossy(&bytes[..bytes.len().min(cap)]).into_owned();
                if bytes.len() > cap {
                    expected.push_str("\n[TRUNCATED_AT_TELEMETRY_CAP]");
                }
                assert_eq!(serde_json::to_value(text).unwrap(), json!(expected));
            }
        }
        std::fs::remove_file(path).unwrap();
    }
    #[test]
    fn typed_resources_preserve_schema_and_absent_role_semantics() {
        let snapshot = serde_json::to_value(process_snapshot()).unwrap();
        assert_eq!(snapshot["scope"], "process_including_collector");
        assert_eq!(snapshot["proc_text_cap_bytes"], PROC_TEXT_CAP);
        for key in ["cpu.stat", "memory.current", "memory.peak", "memory.events"] {
            assert!(snapshot["cgroup"]["values"].get(key).is_some());
        }
        let mut roles = RoleBytes::default();
        roles.0[0] = Some(0);
        roles.0[3] = Some(17);
        assert_eq!(
            serde_json::to_value(roles).unwrap(),
            json!({"trace_spool":0,"input":17})
        );
        assert!(std::mem::size_of::<ProcessSnapshot>() < 128 * 1024);
    }
    #[test]
    fn workspace_dropped_directory_is_partial() {
        let root =
            std::env::temp_dir().join(format!("granular-workspace-{}", uuid::Uuid::new_v4()));
        std::fs::create_dir(&root).unwrap();
        for i in 0..=WORKSPACE_DIRECTORY_CAP {
            std::fs::create_dir(root.join(i.to_string())).unwrap();
        }
        assert_eq!(workspace_usage(&root).availability, "PARTIAL");
        std::fs::remove_dir_all(root).unwrap();
    }
    #[test]
    fn linux_directory_records_are_bounded_and_preserve_non_utf8_names() {
        let mut bytes = [0u8; 32];
        bytes[0] = 1;
        bytes[16..18].copy_from_slice(&32u16.to_ne_bytes());
        bytes[19..23].copy_from_slice(&[b'x', 255, b'y', 0]);
        let (length, name) = linux_directory_record(&bytes).unwrap();
        assert_eq!(length, 32);
        assert_eq!(name.to_bytes(), &[b'x', 255, b'y']);
        assert!(linux_directory_record(&bytes[..19]).is_err());
        bytes[16..18].copy_from_slice(&40u16.to_ne_bytes());
        assert!(linux_directory_record(&bytes).is_err());
        bytes[16..18].copy_from_slice(&19u16.to_ne_bytes());
        assert!(linux_directory_record(&bytes).is_err());
        bytes[16..18].copy_from_slice(&32u16.to_ne_bytes());
        bytes[19..].fill(b'x');
        assert!(linux_directory_record(&bytes).is_err());
    }
    #[test]
    fn workspace_walk_preserves_role_precedence_and_exact_file_bytes() {
        let root =
            std::env::temp_dir().join(format!("granular-workspace-roles-{}", uuid::Uuid::new_v4()));
        for directory in [
            "trace",
            "spill/nested",
            "auxiliary",
            "other/trace",
            "other/spill",
        ] {
            std::fs::create_dir_all(root.join(directory)).unwrap();
        }
        std::fs::write(root.join("trace/chunk.parquet"), [0; 7]).unwrap();
        std::fs::write(root.join("spill/nested/input.parquet"), [0; 11]).unwrap();
        std::fs::write(root.join("auxiliary/item"), [0; 3]).unwrap();
        std::fs::write(root.join("direct.parquet"), [0; 5]).unwrap();
        std::fs::write(root.join("other/trace/item"), [0; 2]).unwrap();
        std::fs::write(root.join("other/spill/item.parquet"), [0; 6]).unwrap();
        let usage = workspace_usage(&root);
        assert_eq!(usage.availability, "MEASURED");
        assert_eq!(
            usage.bytes_by_role.0,
            [Some(7), Some(11), Some(3), Some(11), Some(2)]
        );
        assert_eq!(usage.examined_directories, 8);
        assert_eq!(usage.examined_entries, 13);
        std::fs::remove_dir_all(root).unwrap();
    }
    #[test]
    fn sampler_writes_typed_records_and_stops_cleanly() {
        let root = std::env::temp_dir().join(format!("granular-sampler-{}", uuid::Uuid::new_v4()));
        std::fs::create_dir(&root).unwrap();
        let path = root.join("samples.jsonl");
        let sampler = Sampler::start(path.clone()).unwrap();
        let summary = sampler.finish().unwrap();
        let text = std::fs::read_to_string(&path).unwrap();
        let rows: Vec<Value> = text
            .lines()
            .map(|line| serde_json::from_str(line).unwrap())
            .collect();
        assert!(!rows.is_empty());
        assert_eq!(summary["samples"].as_u64().unwrap(), rows.len() as u64);
        assert_eq!(summary["complete"], true);
        for row in rows {
            assert_eq!(row["schema_version"], 3);
            assert_eq!(row["clock_domain"], summary["clock_domain"]);
            assert_eq!(row["sample"]["scope"], "process_including_collector");
            assert_eq!(row["workspace"]["scope"], "attempt_directory");
            assert!(row["sample"]["cgroup"]["values"].get("cpu.stat").is_some());
        }
        std::fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn target_sampler_records_unavailable_target_separately_and_stops_cleanly() {
        let root =
            std::env::temp_dir().join(format!("granular-target-sampler-{}", uuid::Uuid::new_v4()));
        std::fs::create_dir(&root).unwrap();
        let path = root.join("target-samples.jsonl");
        let sampler = TargetSampler::start_for_target(
            path.clone(),
            TargetIdentity {
                pid: 0,
                start_ticks: u64::MAX,
            },
        )
        .unwrap();
        let summary = sampler.finish().unwrap();
        let text = std::fs::read_to_string(&path).unwrap();
        let rows: Vec<Value> = text
            .lines()
            .map(|line| serde_json::from_str(line).unwrap())
            .collect();
        assert_eq!(rows.len(), 1);
        let row = &rows[0];
        assert_eq!(row["schema_version"], 4);
        assert_eq!(row["clock_domain"], summary["clock_domain"]);
        assert_eq!(row["sampler_pid"], summary["sampler_pid"]);
        assert!(row["clock_domain"]
            .as_str()
            .unwrap()
            .starts_with("target-sampler-"));
        assert_eq!(row["target"]["schema_version"], 4);
        assert_eq!(row["target"]["pid"], 0);
        assert_eq!(row["target"]["cpu"], Value::Null);
        assert_eq!(row["target"]["memory"], Value::Null);
        assert!(matches!(
            row["target"]["availability"].as_str(),
            Some("INVALID" | "UNSUPPORTED")
        ));
        assert_eq!(row["target"]["cgroup_availability"], "NOT_READ");
        assert_eq!(
            row["sampler_process"]["scope"],
            "process_including_collector"
        );
        assert_eq!(row["workspace"]["scope"], "attempt_directory");
        assert_eq!(summary["termination_reason"], "TARGET_UNAVAILABLE");
        assert_eq!(summary["availability"], "PARTIAL_TARGET_UNAVAILABLE");
        assert_eq!(summary["complete"], false);
        assert_eq!(summary["flush_status"], "OK");
        assert_eq!(summary["sync_status"], "OK");
        assert_eq!(summary["samples"], 1);
        std::fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn target_sampler_refuses_to_truncate_existing_output() {
        let root = std::env::temp_dir().join(format!(
            "granular-target-sampler-existing-{}",
            uuid::Uuid::new_v4()
        ));
        std::fs::create_dir(&root).unwrap();
        let path = root.join("target-samples.jsonl");
        std::fs::write(&path, b"preserve this evidence\n").unwrap();
        let result = TargetSampler::start_for_target(
            path.clone(),
            TargetIdentity {
                pid: 0,
                start_ticks: u64::MAX,
            },
        );
        assert_eq!(
            result
                .err()
                .expect("existing output must be rejected")
                .kind(),
            std::io::ErrorKind::AlreadyExists
        );
        assert_eq!(std::fs::read(&path).unwrap(), b"preserve this evidence\n");
        std::fs::remove_dir_all(root).unwrap();
    }
}
