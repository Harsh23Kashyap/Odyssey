use std::{
    alloc::{GlobalAlloc, Layout},
    future::Future,
    hint::black_box,
    io::{self, Write},
    pin::Pin,
    ptr,
    sync::atomic::{AtomicUsize, Ordering},
    task::{Context, Poll},
    thread,
};
use telemetry_fixed_heap::{AllocationScope, ScopedFuture, ScopedGlobalAlloc};

const HEAP_CAPACITY: usize = 16 * 1024 * 1024;
const SATURATION_ROUNDS: usize = 8;
const SATURATION_BLOCK_BYTES: usize = 8 * 1024;
const MAX_SATURATION_BLOCKS: usize = 2048;

#[global_allocator]
static ALLOCATOR: ScopedGlobalAlloc = ScopedGlobalAlloc::new();

fn main() {
    if let Err(error) = qualify() {
        eprintln!("heap_qualify: {error}");
        std::process::exit(1);
    }
}

fn qualify() -> Result<(), Box<dyn std::error::Error>> {
    if std::env::args().skip(1).collect::<Vec<_>>() != ["--run"] {
        return Err("usage: heap_qualify --run".into());
    }

    let heap = ALLOCATOR.initialize(HEAP_CAPACITY)?;
    // Demonstrate that the unscoped baseline is routed to System.
    let baseline = Box::new(0x51_u64);
    let baseline_is_fixed = ALLOCATOR.owns_pointer((&*baseline as *const u64).cast());
    if baseline_is_fixed {
        return Err("unscoped baseline unexpectedly used fixed heap".into());
    }
    drop(baseline);

    let cross_scope = {
        let _scope = AllocationScope::enter();
        let mut values = Vec::with_capacity(256);
        values.extend(0..256_u64);
        if !ALLOCATOR.owns_pointer(values.as_ptr().cast()) {
            return Err("scoped Vec did not use fixed heap".into());
        }
        let boxed = Box::new(String::from("tracked string payload"));
        if !ALLOCATOR.owns_pointer((&*boxed as *const String).cast()) {
            return Err("scoped Box did not use fixed heap".into());
        }
        drop(values);
        boxed
    };
    // The pointer was allocated in a scope and is freed by another thread
    // after the creating scope has ended.
    if !ALLOCATOR.owns_pointer((&*cross_scope as *const String).cast()) {
        return Err("cross-scope Box pointer is outside fixed heap".into());
    }
    thread::spawn(move || drop(cross_scope))
        .join()
        .map_err(|_| "free thread panicked")?;

    let async_pointer = AtomicUsize::new(0);
    let future = async {
        let mut values = Vec::with_capacity(64);
        values.extend(0..64_u32);
        async_pointer.store(values.as_ptr() as usize, Ordering::Relaxed);
        black_box(values);
    };
    let mut future = Box::pin(ScopedFuture::new(future));
    let waker = std::task::Waker::noop();
    let mut context = Context::from_waker(waker);
    match Pin::as_mut(&mut future).poll(&mut context) {
        Poll::Ready(()) => {}
        Poll::Pending => return Err("deterministic qualification future was pending".into()),
    }
    let async_address = async_pointer.load(Ordering::Relaxed) as *const u8;
    if !ALLOCATOR.owns_pointer(async_address) {
        return Err("scoped future allocation did not use fixed heap".into());
    }
    drop(future);

    // Probe exhaustion directly through GlobalAlloc. Do not perform any
    // infallible allocation while the scoped heap is intentionally full.
    let exhaustion_layout = Layout::from_size_align(HEAP_CAPACITY, 16)?;
    let exhaustion_returned_null = {
        let _scope = AllocationScope::enter();
        let pointer = unsafe { GlobalAlloc::alloc(&ALLOCATOR, exhaustion_layout) };
        if !pointer.is_null() {
            unsafe { GlobalAlloc::dealloc(&ALLOCATOR, pointer, exhaustion_layout) };
            false
        } else {
            true
        }
    };
    if !exhaustion_returned_null {
        return Err("oversized scoped allocation unexpectedly succeeded".into());
    }

    let (saturated_blocks_min, saturated_blocks_max) = saturate_and_recover()?;

    let snapshot = heap.snapshot();
    if snapshot.requested_live_bytes != 0 || snapshot.charged_live_bytes != 0 {
        return Err("fixed heap did not return to zero live bytes".into());
    }
    if snapshot.denied_allocations == 0 {
        return Err("failed allocation was not recorded".into());
    }
    let saturation_permille = snapshot
        .charged_peak_bytes
        .saturating_mul(1000)
        .checked_div(snapshot.capacity_bytes)
        .unwrap_or(0);
    if snapshot.charged_peak_bytes > snapshot.capacity_bytes || saturation_permille < 900 {
        return Err("near-cap saturation did not reach 90 percent of the configured cap".into());
    }

    let vm_size_kib = proc_vm_size_kib();
    let mut out = io::stdout().lock();
    writeln!(
        out,
        "{{\"result\":\"pass\",\"cap_bytes\":{},\"fixed_metadata_bytes\":{},\"requested_peak_bytes\":{},\"charged_peak_bytes\":{},\"charged_saturation_permille\":{},\"requested_live_final_bytes\":{},\"charged_live_final_bytes\":{},\"denied_allocations\":{},\"unscoped_baseline_used_fixed_heap\":{},\"scoped_vec_box_string_fixed_heap\":true,\"cross_scope_thread_free\":true,\"scoped_future_poll_fixed_heap\":true,\"exhaustion_returned_null\":{},\"saturation_rounds\":{},\"saturated_blocks_min\":{},\"saturated_blocks_max\":{},\"saturation_recovered_each_round\":true,\"proc_vm_size_kib_observation\":{}}}",
        snapshot.capacity_bytes,
        snapshot.fixed_metadata_bytes,
        snapshot.requested_peak_bytes,
        snapshot.charged_peak_bytes,
        saturation_permille,
        snapshot.requested_live_bytes,
        snapshot.charged_live_bytes,
        snapshot.denied_allocations,
        baseline_is_fixed,
        exhaustion_returned_null,
        SATURATION_ROUNDS,
        saturated_blocks_min,
        saturated_blocks_max,
        vm_size_kib.map_or("null".to_owned(), |value| value.to_string()),
    )?;
    Ok(())
}

fn saturate_and_recover() -> Result<(usize, usize), Box<dyn std::error::Error>> {
    let block_layout = Layout::from_size_align(SATURATION_BLOCK_BYTES, 16)?;
    let mut minimum_blocks = usize::MAX;
    let mut maximum_blocks = 0usize;
    for round in 0..SATURATION_ROUNDS {
        let mut pointers = [ptr::null_mut(); MAX_SATURATION_BLOCKS];
        let pattern = (round as u8).wrapping_add(0x40);
        let mut count = 0usize;
        let mut exhausted = false;
        let mut payloads_valid = true;
        {
            let _scope = AllocationScope::enter();
            while count < pointers.len() {
                let pointer = unsafe { GlobalAlloc::alloc(&ALLOCATOR, block_layout) };
                if pointer.is_null() {
                    exhausted = true;
                    break;
                }
                if !ALLOCATOR.owns_pointer(pointer) {
                    payloads_valid = false;
                }
                unsafe { ptr::write_bytes(pointer, pattern, SATURATION_BLOCK_BYTES) };
                pointers[count] = pointer;
                count += 1;
            }

            // Check the payloads while the arena is full. These operations use
            // only stack data and raw reads; no formatting or infallible heap
            // allocation occurs until all blocks have been returned.
            for pointer in pointers[..count].iter().copied() {
                for offset in [0, SATURATION_BLOCK_BYTES / 2, SATURATION_BLOCK_BYTES - 1] {
                    if unsafe { pointer.add(offset).read() } != pattern {
                        payloads_valid = false;
                    }
                }
            }
            for pointer in pointers[..count].iter().copied().rev() {
                unsafe { GlobalAlloc::dealloc(&ALLOCATOR, pointer, block_layout) };
            }
        }
        if !exhausted {
            return Err("saturation block array filled before fixed heap exhaustion".into());
        }
        if !payloads_valid {
            return Err("saturation allocation escaped the fixed heap or payload changed".into());
        }
        let snapshot = ALLOCATOR.heap().expect("initialized above").snapshot();
        if snapshot.requested_live_bytes != 0 || snapshot.charged_live_bytes != 0 {
            return Err("saturation round did not recover all live allocations".into());
        }
        minimum_blocks = minimum_blocks.min(count);
        maximum_blocks = maximum_blocks.max(count);
    }
    Ok((minimum_blocks, maximum_blocks))
}

fn proc_vm_size_kib() -> Option<usize> {
    let status = std::fs::read_to_string("/proc/self/status").ok()?;
    status.lines().find_map(|line| {
        let value = line.strip_prefix("VmSize:")?.split_whitespace().next()?;
        value.parse().ok()
    })
}
