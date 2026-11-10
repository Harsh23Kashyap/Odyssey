#[path="telemetry_extension_allocator.rs"] mod production_allocator;
use std::alloc::{GlobalAlloc,Layout};
use production_allocator::{CappedSystemAllocator,DEFAULT_CAP_BYTES};
#[global_allocator] static ALLOCATOR:CappedSystemAllocator=CappedSystemAllocator::new(DEFAULT_CAP_BYTES);
fn main(){
 let big=Layout::from_size_align(30*1024*1024,16).expect("layout");
 let p=unsafe{GlobalAlloc::alloc(&ALLOCATOR,big)};
 if p.is_null(){eprintln!("initial allocation failed");std::process::exit(2)}
 let more=Layout::from_size_align(2*1024*1024,16).expect("layout");
 let more_ptr=unsafe{GlobalAlloc::alloc(&ALLOCATOR,more)}; let denied=more_ptr.is_null();
 if !denied { unsafe{GlobalAlloc::dealloc(&ALLOCATOR,more_ptr,more)}; }
 unsafe{GlobalAlloc::dealloc(&ALLOCATOR,p,big)};
 let recovery=Layout::from_size_align(4096,16).expect("layout");let r=unsafe{GlobalAlloc::alloc(&ALLOCATOR,recovery)};
 if !denied||r.is_null(){eprintln!("cap denial or recovery failed");std::process::exit(3)}
 unsafe{GlobalAlloc::dealloc(&ALLOCATOR,r,recovery)};
 let s=ALLOCATOR.snapshot();
 println!(r#"{{"status":"PASS_COMPONENT_ONLY","cap_bytes":{},"live_bytes":{},"high_water_bytes":{},"denied_allocations":{},"cap_denial_observed":{},"recovery_after_denial":{},"coverage":"Rust GlobalAlloc only; excludes native malloc/mmap, stacks, RSS"}}"#,s.cap_bytes,s.live_bytes,s.high_water_bytes,s.denied_allocations,denied,!r.is_null());
 if s.cap_bytes!=DEFAULT_CAP_BYTES||s.denied_allocations==0||s.high_water_bytes>s.cap_bytes||s.live_bytes>s.cap_bytes{std::process::exit(4)}
}
