//! Versioned sampler for an explicitly identified Linux process. This remains
//! separate from the schema-3 self sampler until a caller migrates deliberately.

use super::{read_text_capped, ProcText, PROC_TEXT_CAP};
use serde::Serialize;
use std::{io, path::Path, path::PathBuf};
const TARGET_FD_CAP: usize = 4096;

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct TargetIdentity {
    pub pid: u32,
    pub start_ticks: u64,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
struct ParsedStat {
    pid: u32,
    start_ticks: u64,
    user_ticks: u64,
    system_ticks: u64,
    virtual_bytes: u64,
    resident_pages: i64,
}

#[derive(Serialize)]
struct TargetCpu {
    user_ticks: u64,
    system_ticks: u64,
    unit: &'static str,
    ticks_per_second: Option<u64>,
}

#[derive(Serialize)]
struct TargetMemory {
    virtual_bytes: u64,
    resident_pages: i64,
    page_size_bytes: Option<u64>,
    resident_bytes: Option<u64>,
}

#[derive(Serialize)]
pub(super) struct TargetProcessRecord {
    schema_version: u32,
    scope: &'static str,
    consistency: &'static str,
    availability: &'static str,
    reason: Option<&'static str>,
    pid: u32,
    expected_start_ticks: u64,
    observed_start_ticks: Option<u64>,
    cpu: Option<TargetCpu>,
    memory: Option<TargetMemory>,
    proc_stat: Option<ProcText>,
    proc_status: Option<ProcText>,
    proc_io: Option<ProcText>,
    open_fds: Option<usize>,
    open_fds_cap: usize,
    open_fds_capped: bool,
    open_fds_availability: &'static str,
    proc_text_cap_bytes: usize,
    clock_ticks_per_second: Option<u64>,
    page_size_bytes: Option<u64>,
    cgroup_scope: &'static str,
    cgroup_availability: &'static str,
}

impl TargetProcessRecord {
    pub(super) fn terminal_unavailable(&self) -> bool {
        matches!(self.availability, "INVALID" | "UNSUPPORTED")
    }
}

impl TargetProcessRecord {
    fn invalid(identity: TargetIdentity, reason: &'static str) -> Self {
        Self::invalid_with_reads(
            identity, reason, None, None, None, None, None, false, "NOT_READ",
        )
    }

    #[allow(clippy::too_many_arguments)]
    fn invalid_with_reads(
        identity: TargetIdentity,
        reason: &'static str,
        observed_start_ticks: Option<u64>,
        proc_stat: Option<ProcText>,
        proc_status: Option<ProcText>,
        proc_io: Option<ProcText>,
        open_fds: Option<usize>,
        open_fds_capped: bool,
        open_fds_availability: &'static str,
    ) -> Self {
        Self {
            schema_version: 4,
            scope: "identified_target_process",
            consistency: "pid_start_ticks_checked_before_and_after_non_atomic_procfs_read_window",
            availability: "INVALID",
            reason: Some(reason),
            pid: identity.pid,
            expected_start_ticks: identity.start_ticks,
            observed_start_ticks,
            cpu: None,
            memory: None,
            proc_stat,
            proc_status,
            proc_io,
            open_fds,
            open_fds_cap: TARGET_FD_CAP,
            open_fds_capped,
            open_fds_availability,
            proc_text_cap_bytes: PROC_TEXT_CAP,
            clock_ticks_per_second: clock_ticks_per_second(),
            page_size_bytes: page_size_bytes(),
            cgroup_scope: "target_process_cgroup_not_read",
            cgroup_availability: "NOT_READ",
        }
    }

    fn unsupported(identity: TargetIdentity) -> Self {
        let mut record = Self::invalid(identity, "UNSUPPORTED_PLATFORM");
        record.availability = "UNSUPPORTED";
        record
    }
}

/// Read the Linux process start time in clock ticks so later samples can be
/// bound to the same PID incarnation. Non-Linux builds report Unsupported.
pub fn discover_target_identity(pid: u32) -> io::Result<TargetIdentity> {
    #[cfg(target_os = "linux")]
    {
        let stat = read_stat(Path::new("/proc"), pid)?;
        if stat.pid != pid {
            return Err(io::Error::new(
                io::ErrorKind::InvalidData,
                "proc stat PID does not match requested PID",
            ));
        }
        Ok(TargetIdentity {
            pid,
            start_ticks: stat.start_ticks,
        })
    }
    #[cfg(not(target_os = "linux"))]
    {
        let _ = pid;
        Err(io::Error::new(
            io::ErrorKind::Unsupported,
            "target process sampling is supported only on Linux",
        ))
    }
}

/// Serialize one schema-4 sample for a target process. The process identity is
/// checked both before and after the procfs reads; self-process rusage and
/// collector cgroup observations are not substituted for target measurements.
pub fn write_target_process_snapshot(
    identity: TargetIdentity,
    output: impl io::Write,
) -> serde_json::Result<()> {
    let record = snapshot_for_target(identity);
    serde_json::to_writer(output, &record)
}

pub(super) fn snapshot_for_target(identity: TargetIdentity) -> TargetProcessRecord {
    #[cfg(target_os = "linux")]
    {
        sample_at(Path::new("/proc"), identity)
    }
    #[cfg(not(target_os = "linux"))]
    {
        TargetProcessRecord::unsupported(identity)
    }
}

#[cfg(target_os = "linux")]
fn sample_at(proc_root: &Path, identity: TargetIdentity) -> TargetProcessRecord {
    sample_at_with_units(
        proc_root,
        identity,
        clock_ticks_per_second(),
        page_size_bytes(),
    )
}

fn sample_at_with_units(
    proc_root: &Path,
    identity: TargetIdentity,
    ticks_per_second: Option<u64>,
    page_size: Option<u64>,
) -> TargetProcessRecord {
    let before = match read_stat(proc_root, identity.pid) {
        Ok(stat) if stat.pid == identity.pid && stat.start_ticks == identity.start_ticks => stat,
        Ok(_) => {
            return TargetProcessRecord::invalid(identity, "PID_STARTTIME_MISMATCH_BEFORE_READS")
        }
        Err(_) => {
            return TargetProcessRecord::invalid(identity, "TARGET_STAT_UNAVAILABLE_BEFORE_READS")
        }
    };

    let process_dir = proc_root.join(identity.pid.to_string());
    let (proc_status, status_error) = read_optional(&process_dir.join("status"));
    let (proc_io, io_error) = read_optional(&process_dir.join("io"));
    let (open_fds, fd_status) = count_target_fds(&process_dir.join("fd"));
    let (proc_stat, stat_error) = read_optional(&process_dir.join("stat"));
    finish_sample(
        identity,
        before,
        proc_stat,
        stat_error,
        proc_status,
        status_error,
        proc_io,
        io_error,
        open_fds,
        fd_status,
        ticks_per_second,
        page_size,
    )
}

#[allow(clippy::too_many_arguments)]
fn finish_sample(
    identity: TargetIdentity,
    before: ParsedStat,
    proc_stat: Option<ProcText>,
    stat_error: bool,
    proc_status: Option<ProcText>,
    status_error: bool,
    proc_io: Option<ProcText>,
    io_error: bool,
    open_fds: FdCount,
    fd_status: &'static str,
    ticks_per_second: Option<u64>,
    page_size: Option<u64>,
) -> TargetProcessRecord {
    if stat_error {
        return TargetProcessRecord::invalid_with_reads(
            identity,
            "TARGET_STAT_UNAVAILABLE_AFTER_READS",
            None,
            proc_stat,
            proc_status,
            proc_io,
            open_fds.count,
            open_fds.capped,
            fd_status,
        );
    }
    let Some(proc_stat) = proc_stat else {
        return TargetProcessRecord::invalid_with_reads(
            identity,
            "TARGET_STAT_MISSING_AFTER_READS",
            None,
            None,
            proc_status,
            proc_io,
            open_fds.count,
            open_fds.capped,
            fd_status,
        );
    };
    if proc_stat.truncated {
        return TargetProcessRecord::invalid_with_reads(
            identity,
            "TARGET_STAT_TRUNCATED_AFTER_READS",
            None,
            Some(proc_stat),
            proc_status,
            proc_io,
            open_fds.count,
            open_fds.capped,
            fd_status,
        );
    }
    let after = match parse_proc_stat(text_bytes(&proc_stat)) {
        Ok(stat) if stat.pid == identity.pid => stat,
        _ => {
            return TargetProcessRecord::invalid_with_reads(
                identity,
                "TARGET_STAT_MALFORMED_AFTER_READS",
                None,
                Some(proc_stat),
                proc_status,
                proc_io,
                open_fds.count,
                open_fds.capped,
                fd_status,
            )
        }
    };
    if after.start_ticks != identity.start_ticks || before.start_ticks != after.start_ticks {
        return TargetProcessRecord::invalid_with_reads(
            identity,
            "PID_REPLACED_DURING_SAMPLE",
            Some(after.start_ticks),
            Some(proc_stat),
            proc_status,
            proc_io,
            open_fds.count,
            open_fds.capped,
            fd_status,
        );
    }

    let files_unavailable = status_error || proc_status.is_none() || io_error || proc_io.is_none();
    let files_truncated = proc_status.as_ref().is_some_and(|text| text.truncated)
        || proc_io.as_ref().is_some_and(|text| text.truncated);
    let units_unavailable = ticks_per_second.is_none() || page_size.is_none();
    let resident_bytes = page_size.and_then(|page| {
        u64::try_from(after.resident_pages)
            .ok()
            .and_then(|pages| pages.checked_mul(page))
    });
    let memory_unavailable =
        after.resident_pages < 0 || (page_size.is_some() && resident_bytes.is_none());
    let reason = if files_unavailable {
        Some("TARGET_PROC_FILE_UNAVAILABLE")
    } else if files_truncated {
        Some("TARGET_PROC_FILE_TRUNCATED")
    } else if fd_status != "MEASURED" {
        Some("TARGET_OPEN_FDS_PARTIAL")
    } else if memory_unavailable {
        Some("TARGET_MEMORY_VALUE_UNAVAILABLE")
    } else if units_unavailable {
        Some("UNIT_METADATA_UNAVAILABLE")
    } else {
        None
    };
    TargetProcessRecord {
        schema_version: 4,
        scope: "identified_target_process",
        consistency: "pid_start_ticks_checked_before_and_after_non_atomic_procfs_read_window",
        availability: if reason.is_some() {
            "PARTIAL"
        } else {
            "MEASURED"
        },
        reason,
        pid: identity.pid,
        expected_start_ticks: identity.start_ticks,
        observed_start_ticks: Some(after.start_ticks),
        cpu: Some(TargetCpu {
            user_ticks: after.user_ticks,
            system_ticks: after.system_ticks,
            unit: "clock_ticks",
            ticks_per_second,
        }),
        memory: Some(TargetMemory {
            virtual_bytes: after.virtual_bytes,
            resident_pages: after.resident_pages,
            page_size_bytes: page_size,
            resident_bytes,
        }),
        proc_stat: Some(proc_stat),
        proc_status,
        proc_io,
        open_fds: open_fds.count,
        open_fds_cap: TARGET_FD_CAP,
        open_fds_capped: open_fds.capped,
        open_fds_availability: fd_status,
        proc_text_cap_bytes: PROC_TEXT_CAP,
        clock_ticks_per_second: ticks_per_second,
        page_size_bytes: page_size,
        cgroup_scope: "target_process_cgroup_not_read",
        cgroup_availability: "NOT_READ",
    }
}

fn read_optional(path: &Path) -> (Option<ProcText>, bool) {
    match read_text_capped(path, PROC_TEXT_CAP) {
        Ok(value) => (value, false),
        Err(_) => (None, true),
    }
}

struct FdCount {
    count: Option<usize>,
    capped: bool,
}

fn count_target_fds(path: &Path) -> (FdCount, &'static str) {
    count_target_fds_capped(path, TARGET_FD_CAP)
}

fn count_target_fds_capped(path: &Path, cap: usize) -> (FdCount, &'static str) {
    let entries = match std::fs::read_dir(path) {
        Ok(entries) => entries,
        Err(_) => {
            return (
                FdCount {
                    count: None,
                    capped: false,
                },
                "PARTIAL_ERROR",
            )
        }
    };
    let mut count = 0usize;
    for entry in entries {
        let entry = match entry {
            Ok(entry) => entry,
            Err(_) => {
                return (
                    FdCount {
                        count: Some(count),
                        capped: false,
                    },
                    "PARTIAL_ERROR",
                )
            }
        };
        let name = entry.file_name();
        if name == "." || name == ".." {
            continue;
        }
        if count == cap {
            return (
                FdCount {
                    count: Some(cap),
                    capped: true,
                },
                "PARTIAL_CAPPED",
            );
        }
        count += 1;
    }
    (
        FdCount {
            count: Some(count),
            capped: false,
        },
        "MEASURED",
    )
}

fn read_stat(proc_root: &Path, pid: u32) -> io::Result<ParsedStat> {
    let path: PathBuf = proc_root.join(pid.to_string()).join("stat");
    let Some(text) = read_text_capped(&path, PROC_TEXT_CAP)? else {
        return Err(io::Error::new(
            io::ErrorKind::NotFound,
            "target stat missing",
        ));
    };
    if text.truncated {
        return Err(io::Error::new(
            io::ErrorKind::InvalidData,
            "target stat exceeded proc text cap",
        ));
    }
    parse_proc_stat(text_bytes(&text))
}

fn text_bytes(text: &ProcText) -> &[u8] {
    &text.bytes[..text.len]
}

/// Parse `/proc/<pid>/stat` using the final `)` as the comm terminator. The
/// comm field may itself contain spaces and parentheses. Field numbers here
/// follow proc_pid_stat(5): post-comm token 11 is utime, 12 stime, 19 starttime,
/// 20 vsize, and 21 rss.
fn parse_proc_stat(bytes: &[u8]) -> io::Result<ParsedStat> {
    let open = bytes
        .iter()
        .position(|byte| *byte == b'(')
        .ok_or_else(|| invalid_stat("missing comm opener"))?;
    let pid = std::str::from_utf8(&bytes[..open])
        .map_err(|_| invalid_stat("invalid PID encoding"))?
        .trim()
        .parse::<u32>()
        .map_err(|_| invalid_stat("invalid PID"))?;
    let close = bytes
        .iter()
        .rposition(|byte| *byte == b')')
        .filter(|close| *close > open && bytes.get(close + 1).is_some_and(u8::is_ascii_whitespace))
        .ok_or_else(|| invalid_stat("missing comm terminator"))?;
    let mut user = None;
    let mut system = None;
    let mut start = None;
    let mut virtual_size = None;
    let mut resident = None;
    for (index, field) in bytes[close + 1..]
        .split(u8::is_ascii_whitespace)
        .filter(|field| !field.is_empty())
        .enumerate()
    {
        match index {
            11 => user = Some(field),
            12 => system = Some(field),
            19 => start = Some(field),
            20 => virtual_size = Some(field),
            21 => resident = Some(field),
            _ => {}
        }
    }
    let parse_u64 = |index| -> io::Result<u64> {
        let value = match index {
            11 => user,
            12 => system,
            19 => start,
            20 => virtual_size,
            _ => None,
        };
        std::str::from_utf8(required_stat_field(value)?)
            .map_err(|_| invalid_stat("invalid numeric stat field"))?
            .parse()
            .map_err(|_| invalid_stat("invalid numeric stat field"))
    };
    let resident_pages = std::str::from_utf8(required_stat_field(resident)?)
        .map_err(|_| invalid_stat("invalid resident page field"))?
        .parse::<i64>()
        .map_err(|_| invalid_stat("invalid resident page field"))?;
    Ok(ParsedStat {
        pid,
        start_ticks: parse_u64(19)?,
        user_ticks: parse_u64(11)?,
        system_ticks: parse_u64(12)?,
        virtual_bytes: parse_u64(20)?,
        resident_pages,
    })
}

fn required_stat_field(value: Option<&[u8]>) -> io::Result<&[u8]> {
    value.ok_or_else(|| invalid_stat("missing stat field"))
}

fn invalid_stat(message: &'static str) -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, message)
}

fn clock_ticks_per_second() -> Option<u64> {
    #[cfg(target_os = "linux")]
    {
        let value = unsafe { libc::sysconf(libc::_SC_CLK_TCK) };
        u64::try_from(value).ok().filter(|value| *value > 0)
    }
    #[cfg(not(target_os = "linux"))]
    {
        None
    }
}

fn page_size_bytes() -> Option<u64> {
    #[cfg(target_os = "linux")]
    {
        let value = unsafe { libc::sysconf(libc::_SC_PAGESIZE) };
        u64::try_from(value).ok().filter(|value| *value > 0)
    }
    #[cfg(not(target_os = "linux"))]
    {
        None
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::Value;
    use std::fs;

    fn stat_line(pid: u32, comm: &str, user: u64, system: u64, start: u64) -> Vec<u8> {
        stat_line_with_rss(pid, comm, user, system, start, 3)
    }

    fn stat_line_with_rss(
        pid: u32,
        comm: &str,
        user: u64,
        system: u64,
        start: u64,
        rss_pages: i64,
    ) -> Vec<u8> {
        // 22 fields total; post-comm index 11/12/19/20/21 correspond to
        // utime/stime/starttime/vsize/rss.
        let mut fields = vec![b"S".to_vec()];
        for index in 1..22 {
            let value = match index {
                11 => user.to_string(),
                12 => system.to_string(),
                19 => start.to_string(),
                20 => "4096".to_owned(),
                21 => rss_pages.to_string(),
                _ => "1".to_owned(),
            };
            fields.push(value.into_bytes());
        }
        let mut line = format!("{pid} ({comm}) ").into_bytes();
        for (index, field) in fields.iter().enumerate() {
            if index > 0 {
                line.push(b' ');
            }
            line.extend_from_slice(field);
        }
        line
    }

    fn fixture_sample(root: &Path, identity: TargetIdentity) -> TargetProcessRecord {
        sample_at_with_units(root, identity, Some(100), Some(4096))
    }

    fn text_record(bytes: &[u8], truncated: bool) -> ProcText {
        let mut text = ProcText {
            bytes: [0; PROC_TEXT_CAP + 1],
            len: bytes.len().min(PROC_TEXT_CAP),
            truncated,
        };
        text.bytes[..text.len].copy_from_slice(&bytes[..text.len]);
        text
    }

    #[test]
    fn parses_stat_with_spaces_and_parentheses_in_command_name() {
        let parsed = parse_proc_stat(&stat_line(123, "worker (stage 2)", 45, 6, 789)).unwrap();
        assert_eq!(parsed.pid, 123);
        assert_eq!(parsed.user_ticks, 45);
        assert_eq!(parsed.system_ticks, 6);
        assert_eq!(parsed.start_ticks, 789);
        assert_eq!(parsed.virtual_bytes, 4096);
        assert_eq!(parsed.resident_pages, 3);
    }

    #[test]
    fn target_record_is_bound_to_pid_starttime_and_keeps_cgroup_unread() {
        let root = std::env::temp_dir().join(format!("target-proc-{}", std::process::id()));
        let process = root.join("123");
        fs::create_dir_all(&process).unwrap();
        fs::create_dir(process.join("fd")).unwrap();
        let original = stat_line(123, "fixture process", 12, 4, 555);
        fs::write(process.join("stat"), &original).unwrap();
        fs::write(process.join("status"), b"Name:\tfixture\n").unwrap();
        fs::write(process.join("io"), b"read_bytes: 10\n").unwrap();
        fs::write(process.join("fd/0"), b"").unwrap();
        fs::write(process.join("fd/1"), b"").unwrap();
        let record = fixture_sample(
            &root,
            TargetIdentity {
                pid: 123,
                start_ticks: 555,
            },
        );
        let value: Value = serde_json::to_value(record).unwrap();
        assert_eq!(value["schema_version"], 4);
        assert_eq!(value["availability"], "MEASURED");
        assert_eq!(value["cpu"]["user_ticks"], 12);
        assert_eq!(value["cpu"]["unit"], "clock_ticks");
        assert_eq!(value["memory"]["resident_pages"], 3);
        assert!(value["memory"]["page_size_bytes"].as_u64().unwrap() > 0);
        assert_eq!(value["open_fds"], 2);
        assert_eq!(value["open_fds_availability"], "MEASURED");
        assert_eq!(value["cgroup_availability"], "NOT_READ");
        assert_eq!(
            value["consistency"],
            "pid_start_ticks_checked_before_and_after_non_atomic_procfs_read_window"
        );

        let mismatch = fixture_sample(
            &root,
            TargetIdentity {
                pid: 123,
                start_ticks: 556,
            },
        );
        let value = serde_json::to_value(mismatch).unwrap();
        assert_eq!(value["availability"], "INVALID");
        assert_eq!(value["cpu"], Value::Null);
        assert_eq!(value["reason"], "PID_STARTTIME_MISMATCH_BEFORE_READS");
        fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn target_process_missing_data_is_partial_without_zero_cpu_fabrication() {
        let root = std::env::temp_dir().join(format!("target-proc-partial-{}", std::process::id()));
        let process = root.join("124");
        fs::create_dir_all(&process).unwrap();
        fs::write(process.join("stat"), stat_line(124, "partial", 7, 9, 222)).unwrap();
        let record = fixture_sample(
            &root,
            TargetIdentity {
                pid: 124,
                start_ticks: 222,
            },
        );
        let value = serde_json::to_value(record).unwrap();
        assert_eq!(value["availability"], "PARTIAL");
        assert_eq!(value["cpu"]["user_ticks"], 7);
        assert_eq!(value["reason"], "TARGET_PROC_FILE_UNAVAILABLE");
        assert_eq!(value["proc_status"], Value::Null);
        assert_eq!(value["proc_io"], Value::Null);
        fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn fd_count_is_capped_and_errors_are_partial() {
        let root = std::env::temp_dir().join(format!("target-fds-{}", std::process::id()));
        fs::create_dir_all(&root).unwrap();
        fs::write(root.join("0"), b"").unwrap();
        fs::write(root.join("1"), b"").unwrap();
        fs::write(root.join("2"), b"").unwrap();
        let (count, availability) = count_target_fds_capped(&root, 2);
        assert_eq!(count.count, Some(2));
        assert!(count.capped);
        assert_eq!(availability, "PARTIAL_CAPPED");
        let (missing, availability) = count_target_fds(&root.join("missing"));
        assert_eq!(missing.count, None);
        assert!(!missing.capped);
        assert_eq!(availability, "PARTIAL_ERROR");
        fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn malformed_or_truncated_stat_is_invalid() {
        assert!(parse_proc_stat(b"42 (bad) S").is_err());
        let root =
            std::env::temp_dir().join(format!("target-proc-truncated-{}", std::process::id()));
        let process = root.join("125");
        fs::create_dir_all(&process).unwrap();
        let oversized = vec![b'x'; PROC_TEXT_CAP + 10];
        fs::write(process.join("stat"), oversized).unwrap();
        let identity = TargetIdentity {
            pid: 125,
            start_ticks: 1,
        };
        let value = serde_json::to_value(fixture_sample(&root, identity)).unwrap();
        assert_eq!(value["availability"], "INVALID");
        assert_eq!(value["cpu"], Value::Null);
        fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn missing_target_is_invalid_not_a_zero_sample() {
        let root = std::env::temp_dir().join(format!("target-proc-missing-{}", std::process::id()));
        let value = serde_json::to_value(fixture_sample(
            &root,
            TargetIdentity {
                pid: 126,
                start_ticks: 999,
            },
        ))
        .unwrap();
        assert_eq!(value["availability"], "INVALID");
        assert_eq!(value["cpu"], Value::Null);
        assert_eq!(value["reason"], "TARGET_STAT_UNAVAILABLE_BEFORE_READS");
    }

    #[test]
    fn unsupported_platform_is_not_reported_as_invalid_target() {
        let value = serde_json::to_value(TargetProcessRecord::unsupported(TargetIdentity {
            pid: 1,
            start_ticks: 2,
        }))
        .unwrap();
        assert_eq!(value["availability"], "UNSUPPORTED");
        assert_eq!(value["reason"], "UNSUPPORTED_PLATFORM");
        assert_eq!(value["cpu"], Value::Null);
        assert_eq!(value["memory"], Value::Null);
    }

    #[test]
    fn truncated_after_stat_is_invalid_and_retains_capped_raw_text() {
        let bytes = stat_line(127, "truncated", 2, 3, 777);
        let before = parse_proc_stat(&bytes).unwrap();
        let mut after_bytes = bytes.clone();
        after_bytes.extend(std::iter::repeat(b' ').take(PROC_TEXT_CAP));
        let after = text_record(&after_bytes, true);
        let record = finish_sample(
            TargetIdentity {
                pid: 127,
                start_ticks: 777,
            },
            before,
            Some(after),
            false,
            Some(text_record(b"Name: target\n", false)),
            false,
            Some(text_record(b"read_bytes: 0\n", false)),
            false,
            FdCount {
                count: Some(1),
                capped: false,
            },
            "MEASURED",
            Some(100),
            Some(4096),
        );
        let value = serde_json::to_value(record).unwrap();
        assert_eq!(value["availability"], "INVALID");
        assert_eq!(value["reason"], "TARGET_STAT_TRUNCATED_AFTER_READS");
        assert_eq!(value["cpu"], Value::Null);
        assert!(value["proc_stat"]
            .as_str()
            .unwrap()
            .ends_with("[TRUNCATED_AT_TELEMETRY_CAP]"));
    }

    #[test]
    fn starttime_change_during_read_window_is_invalid() {
        let before_bytes = stat_line(130, "before", 2, 3, 780);
        let after_bytes = stat_line(130, "after", 8, 9, 781);
        let before = parse_proc_stat(&before_bytes).unwrap();
        let record = finish_sample(
            TargetIdentity {
                pid: 130,
                start_ticks: 780,
            },
            before,
            Some(text_record(&after_bytes, false)),
            false,
            Some(text_record(b"Name: target\n", false)),
            false,
            Some(text_record(b"read_bytes: 0\n", false)),
            false,
            FdCount {
                count: Some(1),
                capped: false,
            },
            "MEASURED",
            Some(100),
            Some(4096),
        );
        let value = serde_json::to_value(record).unwrap();
        assert_eq!(value["availability"], "INVALID");
        assert_eq!(value["reason"], "PID_REPLACED_DURING_SAMPLE");
        assert_eq!(value["observed_start_ticks"], 781);
        assert_eq!(value["cpu"], Value::Null);
        assert_eq!(
            value["proc_stat"].as_str().unwrap(),
            String::from_utf8(after_bytes).unwrap()
        );
    }

    #[test]
    fn truncated_status_and_negative_rss_are_partial_not_measured() {
        let before_bytes = stat_line(128, "partial", 2, 3, 778);
        let before = parse_proc_stat(&before_bytes).unwrap();
        let record = finish_sample(
            TargetIdentity {
                pid: 128,
                start_ticks: 778,
            },
            before,
            Some(text_record(&before_bytes, false)),
            false,
            Some(text_record(&vec![b'x'; PROC_TEXT_CAP], true)),
            false,
            Some(text_record(b"read_bytes: 0\n", false)),
            false,
            FdCount {
                count: Some(1),
                capped: false,
            },
            "MEASURED",
            Some(100),
            Some(4096),
        );
        let value = serde_json::to_value(record).unwrap();
        assert_eq!(value["availability"], "PARTIAL");
        assert_eq!(value["reason"], "TARGET_PROC_FILE_TRUNCATED");
        assert!(value["proc_status"]
            .as_str()
            .unwrap()
            .ends_with("[TRUNCATED_AT_TELEMETRY_CAP]"));

        let negative = stat_line_with_rss(129, "negative rss", 2, 3, 779, -1);
        let before = parse_proc_stat(&negative).unwrap();
        let record = finish_sample(
            TargetIdentity {
                pid: 129,
                start_ticks: 779,
            },
            before,
            Some(text_record(&negative, false)),
            false,
            Some(text_record(b"Name: target\n", false)),
            false,
            Some(text_record(b"read_bytes: 0\n", false)),
            false,
            FdCount {
                count: Some(1),
                capped: false,
            },
            "MEASURED",
            Some(100),
            Some(4096),
        );
        let value = serde_json::to_value(record).unwrap();
        assert_eq!(value["availability"], "PARTIAL");
        assert_eq!(value["reason"], "TARGET_MEMORY_VALUE_UNAVAILABLE");
        assert_eq!(value["memory"]["resident_pages"], -1);
        assert_eq!(value["memory"]["resident_bytes"], Value::Null);
    }
}
