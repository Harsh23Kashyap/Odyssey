use std::{alloc::{GlobalAlloc, Layout}, hint::black_box, pin::Pin, ptr, sync::atomic::{AtomicUsize, Ordering}, task::{Context, Poll}, thread};
use telemetry_fixed_heap::{AllocationScope, ScopedFuture, ScopedGlobalAlloc};
const HEAP_CAPACITY: usize = 16 * 1024 * 1024;
const SATURATION_ROUNDS: usize = 8;
const SATURATION_BLOCK_BYTES: usize = 8 * 1024;
const MAX_SATURATION_BLOCKS: usize = 2048;
#[global_allocator] static ALLOCATOR: ScopedGlobalAlloc = ScopedGlobalAlloc::new();
fn main(){ if let Err(e)=qualify(){eprintln!("worker-fixed-heap-probe: {e}");std::process::exit(1)} }
fn qualify()->Result<(),Box<dyn std::error::Error>>{
 let heap=ALLOCATOR.initialize(HEAP_CAPACITY)?;
 let baseline=Box::new(0x51_u64); let baseline_is_fixed=ALLOCATOR.owns_pointer((&*baseline as *const u64).cast()); drop(baseline);
 let mut fixed=false; { let _s=AllocationScope::enter();let mut v=Vec::with_capacity(1024);v.extend(0..1024_u64);fixed=ALLOCATOR.owns_pointer(v.as_ptr().cast()); }
 if !fixed||baseline_is_fixed{return Err("scoped/unscoped ownership contract failed".into())}
 let cross_scope={let _s=AllocationScope::enter();Box::new(String::from("scope-free"))};
 if !ALLOCATOR.owns_pointer((&*cross_scope as *const String).cast()){return Err("scope allocation escaped".into())}
 thread::spawn(move||drop(cross_scope)).join().map_err(|_|"cross-thread free failed")?;
 let async_ptr=AtomicUsize::new(0);let f=async{let mut v=Vec::with_capacity(128);v.extend(0..128_u32);async_ptr.store(v.as_ptr() as usize,Ordering::Relaxed);black_box(v);};
 let mut future=Box::pin(ScopedFuture::new(f));let waker=std::task::Waker::noop();let mut cx=Context::from_waker(waker);
 if Pin::as_mut(&mut future).poll(&mut cx)!=Poll::Ready(()){return Err("scoped future pending".into())}
 if !ALLOCATOR.owns_pointer(async_ptr.load(Ordering::Relaxed) as *const u8){return Err("scoped future escaped".into())}drop(future);
 let layout=Layout::from_size_align(HEAP_CAPACITY,16)?;let denied={let _s=AllocationScope::enter();let p=unsafe{GlobalAlloc::alloc(&ALLOCATOR,layout)};if p.is_null(){true}else{unsafe{GlobalAlloc::dealloc(&ALLOCATOR,p,layout)};false}};
 if !denied{return Err("full-cap allocation was not denied".into())}
 let recovery_layout=Layout::from_size_align(4096,16)?; let recovery={let _s=AllocationScope::enter();let q=unsafe{GlobalAlloc::alloc(&ALLOCATOR,recovery_layout)}; if q.is_null(){false}else{unsafe{GlobalAlloc::dealloc(&ALLOCATOR,q,recovery_layout)};true}}; if !recovery{return Err("allocation did not recover after denial".into())}
 let snapshot=heap.snapshot();let permille=snapshot.charged_peak_bytes.saturating_mul(1000)/snapshot.capacity_bytes;
 if snapshot.denied_allocations==0||snapshot.charged_peak_bytes>HEAP_CAPACITY as u64||permille<900{return Err("bounded saturation assertions failed".into())}
 println!(r#"{"status":"PASS_COMPONENT_ONLY","cap_bytes":{},"requested_peak_bytes":{},"charged_peak_bytes":{},"charged_saturation_permille":{},"denied_allocations":{},"full_cap_request_denied":{},"scope_ownership_checks":true,"cross_thread_free":true,"scoped_future_poll":true,"recovery_after_denial":{},"physical_rss_claim":false}"#,snapshot.capacity_bytes,snapshot.requested_peak_bytes,snapshot.charged_peak_bytes,permille,snapshot.denied_allocations,denied,recovery);
 Ok(())
}
