//! Unqualified diagnostic wrapper around the unchanged telemetry exporter.
//! Keep this binary separate from the canonical worker, helper, and launcher.

use std::alloc::{GlobalAlloc, Layout};
use std::ffi::c_void;
use std::sync::atomic::{AtomicBool, Ordering};

#[path = "../../../../../src/bin/telemetry_extension.rs"]
mod implementation;
#[path = "../../../../../src/bin/telemetry_process_limit.rs"]
mod telemetry_process_limit;

const STACK_DEPTH: usize = 64;
const PAD_ENV: &str = "GRANULAR_ALLOC_DIAGNOSTIC_VM_PAD_BYTES";
static CAPTURE_ACTIVE: AtomicBool = AtomicBool::new(false);

struct DiagnosticAllocator {
    inner: implementation::telemetry_extension_allocator::CappedSystemAllocator,
}

#[global_allocator]
static ALLOCATOR: DiagnosticAllocator = DiagnosticAllocator {
    inner: implementation::telemetry_extension_allocator::CappedSystemAllocator::new(
        implementation::telemetry_extension_allocator::DEFAULT_CAP_BYTES,
    ),
};

extern "C" {
    fn backtrace(buffer: *mut *mut c_void, size: libc::c_int) -> libc::c_int;
    fn backtrace_symbols_fd(buffer: *const *mut c_void, size: libc::c_int, fd: libc::c_int);
}

unsafe impl GlobalAlloc for DiagnosticAllocator {
    unsafe fn alloc(&self, layout: Layout) -> *mut u8 {
        let before = self.inner.snapshot();
        let fits = before
            .live_bytes
            .checked_add(layout.size())
            .is_some_and(|requested| requested <= before.cap_bytes);
        let ptr = unsafe { self.inner.alloc(layout) };
        if ptr.is_null() && fits {
            emit_failure(b"alloc", layout.size());
        }
        ptr
    }

    unsafe fn alloc_zeroed(&self, layout: Layout) -> *mut u8 {
        let before = self.inner.snapshot();
        let fits = before
            .live_bytes
            .checked_add(layout.size())
            .is_some_and(|requested| requested <= before.cap_bytes);
        let ptr = unsafe { self.inner.alloc_zeroed(layout) };
        if ptr.is_null() && fits {
            emit_failure(b"alloc_zeroed", layout.size());
        }
        ptr
    }

    unsafe fn dealloc(&self, ptr: *mut u8, layout: Layout) {
        unsafe { self.inner.dealloc(ptr, layout) }
    }

    unsafe fn realloc(&self, ptr: *mut u8, old: Layout, new_size: usize) -> *mut u8 {
        let before = self.inner.snapshot();
        let reserve = new_size.saturating_sub(old.size());
        let fits = before
            .live_bytes
            .checked_add(reserve)
            .is_some_and(|requested| requested <= before.cap_bytes);
        let result = unsafe { self.inner.realloc(ptr, old, new_size) };
        if result.is_null() && fits {
            emit_failure(b"realloc", new_size);
        }
        result
    }
}

/// One-time diagnostic warm-up before SDK initialization. GNU's
/// backtrace_symbols_fd is used because it writes symbols directly to an fd;
/// it avoids returning an allocated symbol array. The one-time call also
/// resolves libgcc's lazy backtrace initialization before the failure path.
fn warm_backtrace() {
    let fd = unsafe { libc::open(c"/dev/null".as_ptr(), libc::O_WRONLY | libc::O_CLOEXEC) };
    if fd < 0 {
        raw_write(b"ALLOC_DIAG_WARMUP_FAILED open_dev_null\n");
        return;
    }
    let mut frames = [std::ptr::null_mut(); STACK_DEPTH];
    let n = unsafe { backtrace(frames.as_mut_ptr(), STACK_DEPTH as libc::c_int) };
    if n > 0 {
        unsafe { backtrace_symbols_fd(frames.as_ptr(), n, fd) };
    }
    unsafe { libc::close(fd) };
    raw_write(b"ALLOC_DIAG_WARMUP complete symbols_fd=direct_fd_only\n");
}

fn emit_failure(operation: &[u8], requested_bytes: usize) {
    if CAPTURE_ACTIVE
        .compare_exchange(false, true, Ordering::AcqRel, Ordering::Acquire)
        .is_err()
    {
        return;
    }

    let snapshot = ALLOCATOR.inner.snapshot();
    let mut header = [0u8; 256];
    let mut used = 0;
    append(
        &mut header,
        &mut used,
        b"ALLOC_DIAGNOSTIC status=UNQUALIFIED_LOCAL_ONLY operation=",
    );
    append(&mut header, &mut used, operation);
    append(&mut header, &mut used, b" requested_bytes=");
    append_number(&mut header, &mut used, requested_bytes);
    append(&mut header, &mut used, b" cap_bytes=");
    append_number(&mut header, &mut used, snapshot.cap_bytes);
    append(&mut header, &mut used, b" live_bytes=");
    append_number(&mut header, &mut used, snapshot.live_bytes);
    append(&mut header, &mut used, b" high_water_bytes=");
    append_number(&mut header, &mut used, snapshot.high_water_bytes);
    append(&mut header, &mut used, b" pid=");
    append_number(&mut header, &mut used, unsafe { libc::getpid() as usize });
    append(&mut header, &mut used, b"\nALLOC_DIAGNOSTIC_PCS\n");
    raw_write(&header[..used]);

    let mut frames = [std::ptr::null_mut(); STACK_DEPTH];
    let count = unsafe { backtrace(frames.as_mut_ptr(), STACK_DEPTH as libc::c_int) };
    if count > 0 {
        for (index, frame) in frames[..count as usize].iter().enumerate() {
            let mut line = [0u8; 64];
            let mut n = 0;
            append(&mut line, &mut n, b"pc[");
            append_number(&mut line, &mut n, index);
            append(&mut line, &mut n, b"]=");
            append_hex(&mut line, &mut n, *frame as usize);
            append(&mut line, &mut n, b"\n");
            raw_write(&line[..n]);
        }
        // glibc's backtrace_symbols_fd writes symbolized frames directly,
        // without returning a heap-allocated symbol list.
        unsafe { backtrace_symbols_fd(frames.as_ptr(), count, libc::STDERR_FILENO) };
    } else {
        raw_write(b"ALLOC_DIAGNOSTIC_BACKTRACE unavailable\n");
    }
    emit_maps_snapshot();
    CAPTURE_ACTIVE.store(false, Ordering::Release);
}

/// Snapshot the process map directly through libc into a bounded stack buffer.
/// This makes raw PCs useful for offline address translation without heap use.
fn emit_maps_snapshot() {
    raw_write(b"ALLOC_DIAGNOSTIC_MAPS_BEGIN\n");
    let fd = unsafe {
        libc::open(
            c"/proc/self/maps".as_ptr(),
            libc::O_RDONLY | libc::O_CLOEXEC,
        )
    };
    if fd < 0 {
        raw_write(b"ALLOC_DIAGNOSTIC_MAPS_UNAVAILABLE\nALLOC_DIAGNOSTIC_MAPS_END\n");
        return;
    }
    let mut buffer = [0u8; 16 * 1024];
    let mut used = 0usize;
    let mut failed = false;
    loop {
        if used == buffer.len() {
            break;
        }
        let result =
            unsafe { libc::read(fd, buffer[used..].as_mut_ptr().cast(), buffer.len() - used) };
        if result == 0 {
            break;
        }
        if result < 0 {
            failed = true;
            break;
        }
        used += result as usize;
    }
    unsafe { libc::close(fd) };
    raw_write(&buffer[..used]);
    if failed {
        raw_write(b"ALLOC_DIAGNOSTIC_MAPS_READ_ERROR\n");
    } else if used == buffer.len() {
        raw_write(b"ALLOC_DIAGNOSTIC_MAPS_TRUNCATED\n");
    }
    raw_write(b"ALLOC_DIAGNOSTIC_MAPS_END\n");
}

fn raw_write(mut bytes: &[u8]) {
    while !bytes.is_empty() {
        let written =
            unsafe { libc::write(libc::STDERR_FILENO, bytes.as_ptr().cast(), bytes.len()) };
        if written <= 0 {
            return;
        }
        bytes = &bytes[written as usize..];
    }
}

fn append(buffer: &mut [u8], length: &mut usize, bytes: &[u8]) {
    let count = bytes.len().min(buffer.len().saturating_sub(*length));
    buffer[*length..*length + count].copy_from_slice(&bytes[..count]);
    *length += count;
}

fn append_number(buffer: &mut [u8], length: &mut usize, mut value: usize) {
    let mut digits = [0u8; 20];
    let mut count = 0;
    loop {
        digits[count] = b'0' + (value % 10) as u8;
        count += 1;
        value /= 10;
        if value == 0 {
            break;
        }
    }
    while count > 0 {
        count -= 1;
        append(buffer, length, &digits[count..count + 1]);
    }
}

fn append_hex(buffer: &mut [u8], length: &mut usize, mut value: usize) {
    const HEX: &[u8; 16] = b"0123456789abcdef";
    let mut digits = [0u8; 2 * std::mem::size_of::<usize>()];
    let mut count = 0;
    loop {
        digits[count] = HEX[value & 0xf];
        count += 1;
        value >>= 4;
        if value == 0 {
            break;
        }
    }
    append(buffer, length, b"0x");
    while count > 0 {
        count -= 1;
        append(buffer, length, &digits[count..count + 1]);
    }
}

fn reserve_diagnostic_padding() -> Result<(), String> {
    let requested = match std::env::var(PAD_ENV) {
        Ok(value) if value == "0" => 0usize,
        Ok(value) if value == "180224" => 180_224usize,
        Ok(value) if value == "1048576" => 1_048_576usize,
        Ok(_) => return Err(format!("{PAD_ENV} accepts only 0, 180224, or 1048576")),
        Err(std::env::VarError::NotPresent) => 0,
        Err(_) => return Err(format!("{PAD_ENV} must be UTF-8")),
    };
    if requested == 0 {
        raw_write(
            b"ALLOC_DIAGNOSTIC_VM_PAD requested_bytes=0 label=UNQUALIFIED_LOCAL_DIAGNOSTIC_ONLY\n",
        );
        return Ok(());
    }
    let ptr = unsafe {
        libc::mmap(
            std::ptr::null_mut(),
            requested,
            libc::PROT_NONE,
            libc::MAP_PRIVATE | libc::MAP_ANONYMOUS | libc::MAP_NORESERVE,
            -1,
            0,
        )
    };
    if ptr == libc::MAP_FAILED {
        return Err(format!(
            "diagnostic PROT_NONE mmap failed: {}",
            std::io::Error::last_os_error()
        ));
    }
    let mut line = [0u8; 160];
    let mut used = 0;
    append(
        &mut line,
        &mut used,
        b"ALLOC_DIAGNOSTIC_VM_PAD requested_bytes=",
    );
    append_number(&mut line, &mut used, requested);
    append(
        &mut line,
        &mut used,
        b" label=UNQUALIFIED_LOCAL_DIAGNOSTIC_ONLY retained=process_lifetime\n",
    );
    raw_write(&line[..used]);
    Ok(())
}

fn main() {
    warm_backtrace();
    if let Err(error) = telemetry_process_limit::initialize() {
        eprintln!("GRANULAR_TELEMETRY_EXTENSION_FAILED address-space cap: {error}");
        std::process::exit(1);
    }
    if let Err(error) = reserve_diagnostic_padding() {
        eprintln!("ALLOC_DIAGNOSTIC_SETUP_FAILED {error}");
        std::process::exit(1);
    }
    if let Err(error) = implementation::run_standalone(&ALLOCATOR.inner) {
        eprintln!("GRANULAR_TELEMETRY_EXTENSION_FAILED {error:#}");
        std::process::exit(1);
    }
}
