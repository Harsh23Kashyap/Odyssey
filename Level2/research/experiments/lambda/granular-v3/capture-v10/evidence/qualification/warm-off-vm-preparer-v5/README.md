# Warm-off VM preparer v5

Source-only candidate for a fresh `warm-off-run004` Linux x86 diagnostic. It has not been run; it creates no seed, disk child, output tree, or VM until the preparer is separately approved and executed.

The preparer inherits the v4 pins for the 14-file original packet, unchanged probe ELF/build result, canonical warm20-run011 helper and launcher, AL2023 image and overlay, three-image ancestor chain/seal, and `vm_guard.py`. It additionally requires the relocated nine-file `warm-off-observed-shape-candidate-v2` inventory and candidate-manifest hashes. It stages the full v2 packet and overlays its runner, artifact-shape module, comparator, and allocator-failure parser before hashing the diagnostic file manifest.

The generated guest command runs 20 warm rounds with a 13-second sampler window and helper mmap threshold 131072 bytes. Its two-round fresh-process control uses the same helper-only threshold and remains unpaced. The compiled helper and worker probe are reused byte-for-byte; the 40 MiB `RLIMIT_AS`, 31 MiB Rust allocator cap, 16 MiB worker heap, 8 MiB telemetry budget, and zero-event policy remain pinned.

The existing inner QMP host guard keeps its 1800-second deadline and no-NIC route. A separate outer storage guard owns the launch command using `Popen(start_new_session=True)`. It requires at least 48 GiB plus 1 GiB free before launch, checks free space every 100 ms, and cancels only its child process group if free space falls below 48 GiB plus 512 MiB. It writes a storage-guard receipt for every launch attempt and an explicit cancellation receipt when start headroom is absent, the disk threshold is crossed, or a launched command is interrupted by the guard. No late PID observer is used.

The source includes focused policy and guest-adaptation tests only. Do not run the preparer or launch script before independent review. This is an offline diagnostic candidate, not AWS/Lambda evidence, a fix claim, or campaign qualification.
