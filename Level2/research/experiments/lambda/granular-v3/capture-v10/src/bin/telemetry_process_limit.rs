//! Linux address-space limit for the standalone external telemetry exporter.
//! This is an exporter process limit, not a worker or whole-invocation cap.

fn parse_vm_size_kib(status: &[u8]) -> Result<u64, String> {
    let text =
        std::str::from_utf8(status).map_err(|_| "process status is not valid UTF-8".to_owned())?;
    for line in text.lines() {
        if let Some(value) = line.strip_prefix("VmSize:") {
            let mut fields = value.split_whitespace();
            let kib = fields
                .next()
                .ok_or("VmSize has no value")?
                .parse::<u64>()
                .map_err(|_| "VmSize is not an integer")?;
            if fields.next() != Some("kB") || fields.next().is_some() {
                return Err("VmSize has an unexpected unit or fields".into());
            }
            return Ok(kib);
        }
    }
    Err("VmSize is missing from /proc/self/status".into())
}

fn select_limit(requested: u64, inherited: libc::rlimit) -> Result<libc::rlimit, String> {
    let requested = requested as libc::rlim_t;
    let soft = requested.min(inherited.rlim_cur).min(inherited.rlim_max);
    let hard = requested.min(inherited.rlim_max);
    if soft > hard {
        return Err("selected RLIMIT_AS soft limit exceeds hard limit".into());
    }
    Ok(libc::rlimit {
        rlim_cur: soft,
        rlim_max: hard,
    })
}

#[cfg(target_os = "linux")]
mod linux {
    use super::{parse_vm_size_kib, select_limit};
    use std::{fs::File, io::Read};

    const REQUESTED_MIB: u64 = 31;
    const BYTES_PER_MIB: u64 = 1024 * 1024;
    const STATUS_CAP: usize = 16 * 1024;
    fn current_vm_size_kib() -> Result<u64, String> {
        let mut file = File::open("/proc/self/status")
            .map_err(|error| format!("open /proc/self/status: {error}"))?;
        let mut bytes = [0u8; STATUS_CAP + 1];
        let mut len = 0;
        while len < bytes.len() {
            match file.read(&mut bytes[len..]) {
                Ok(0) => break,
                Ok(count) => len += count,
                Err(error) if error.kind() == std::io::ErrorKind::Interrupted => continue,
                Err(error) => return Err(format!("read /proc/self/status: {error}")),
            }
        }
        if len > STATUS_CAP {
            return Err(format!("/proc/self/status exceeds {STATUS_CAP}-byte cap"));
        }
        parse_vm_size_kib(&bytes[..len])
    }

    pub fn set_limit(mib: u64, log_prefix: &str) -> Result<(), String> {
        let requested = mib
            .checked_mul(BYTES_PER_MIB)
            .ok_or("RLIMIT_AS byte conversion overflow")?;
        let mut inherited = std::mem::MaybeUninit::<libc::rlimit>::uninit();
        if unsafe { libc::getrlimit(libc::RLIMIT_AS, inherited.as_mut_ptr()) } != 0 {
            return Err(format!(
                "getrlimit(RLIMIT_AS) failed: {}",
                std::io::Error::last_os_error()
            ));
        }
        let requested_limit = select_limit(requested, unsafe { inherited.assume_init() })?;
        let current_kib = current_vm_size_kib()?;
        let current_bytes = current_kib
            .checked_mul(1024)
            .ok_or("current VmSize byte conversion overflow")?;
        if current_bytes >= requested_limit.rlim_cur as u64 {
            return Err(format!(
                "effective RLIMIT_AS {} bytes is not above current VmSize {current_bytes} bytes (requested {requested})",
                requested_limit.rlim_cur
            ));
        }
        if unsafe { libc::setrlimit(libc::RLIMIT_AS, &requested_limit) } != 0 {
            return Err(format!(
                "setrlimit(RLIMIT_AS, {requested}) failed: {}",
                std::io::Error::last_os_error()
            ));
        }
        let mut actual = std::mem::MaybeUninit::<libc::rlimit>::uninit();
        if unsafe { libc::getrlimit(libc::RLIMIT_AS, actual.as_mut_ptr()) } != 0 {
            return Err(format!(
                "getrlimit(RLIMIT_AS) readback failed: {}",
                std::io::Error::last_os_error()
            ));
        }
        let actual = unsafe { actual.assume_init() };
        if actual.rlim_cur != requested_limit.rlim_cur
            || actual.rlim_max != requested_limit.rlim_max
            || actual.rlim_cur < current_bytes as libc::rlim_t
        {
            return Err(format!("RLIMIT_AS readback differs from selected requested/inherited bounds: current={} max={} requested={} selected_soft={} selected_hard={} process_vm_size={}", actual.rlim_cur, actual.rlim_max, requested, requested_limit.rlim_cur, requested_limit.rlim_max, current_bytes));
        }
        eprintln!("{log_prefix} requested_bytes={requested} effective_bytes={} readback_bytes={} hard_bytes={} process_vm_size_bytes={}", requested_limit.rlim_cur, actual.rlim_cur, actual.rlim_max, current_bytes);
        Ok(())
    }

    pub fn initialize() -> Result<(), String> {
        set_limit(
            REQUESTED_MIB,
            "GRANULAR_TELEMETRY_RLIMIT_AS scope=external_exporter_only",
        )
    }
}

#[cfg(target_os = "linux")]
pub use linux::initialize;
#[cfg(target_os = "linux")]
pub use linux::set_limit;

#[cfg(not(target_os = "linux"))]
pub fn initialize() -> Result<(), String> {
    Err("external telemetry exporter requires Linux RLIMIT_AS support".into())
}

#[cfg(not(target_os = "linux"))]
pub fn set_limit(_: u64, _: &str) -> Result<(), String> {
    Err("RLIMIT_AS probe is supported only on Linux".into())
}

#[cfg(test)]
mod tests {
    use super::{parse_vm_size_kib, select_limit};

    #[test]
    fn parses_vm_size_line() {
        assert_eq!(
            parse_vm_size_kib(b"Name:\ttest\nVmSize:\t123 kB\n").unwrap(),
            123
        );
    }

    #[test]
    fn rejects_missing_or_malformed_vm_size() {
        assert!(parse_vm_size_kib(b"Name:\ttest\n").is_err());
        assert!(parse_vm_size_kib(b"VmSize: nope kB\n").is_err());
        assert!(parse_vm_size_kib(b"VmSize: 1 MB\n").is_err());
    }

    #[test]
    fn selection_never_raises_inherited_limits() {
        let inherited = libc::rlimit {
            rlim_cur: 24 * 1024 * 1024,
            rlim_max: 28 * 1024 * 1024,
        };
        let selected = select_limit(31 * 1024 * 1024, inherited).unwrap();
        assert_eq!(selected.rlim_cur, inherited.rlim_cur);
        assert_eq!(selected.rlim_max, inherited.rlim_max);
    }

    #[test]
    fn selection_caps_inherited_infinity_at_requested_limit() {
        let inherited = libc::rlimit {
            rlim_cur: libc::RLIM_INFINITY,
            rlim_max: libc::RLIM_INFINITY,
        };
        let selected = select_limit(31 * 1024 * 1024, inherited).unwrap();
        assert_eq!(selected.rlim_cur, 31 * 1024 * 1024);
        assert_eq!(selected.rlim_max, 31 * 1024 * 1024);
    }
}
