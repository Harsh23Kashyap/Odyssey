# telemetry-shared-ring

Prototype fixed-size, file-backed POSIX mmap ring for fixed 176-byte encoded trace records. It has no production integration and makes no whole-process or physical-memory cap claim.

## Layout and bounds

- 64-byte, 64-aligned header with magic/version, capacities, shared atomic positions, and sticky incomplete flag.
- 256-byte, 64-aligned slots: 176 payload bytes plus sequence/kind state and padding.
- Capacity is a nonzero power of two. Header + slots must fit within 16 MiB.
- File length is rounded up to the native page size and that rounded value is recorded in the header; the full rounded mapping counts toward the 16 MiB limit. Openers cache the validated capacity for all indexing.
- `try_reserve`/`commit` and `try_pop` do not allocate. Mapping, opening, and error construction can allocate.
- Multiproducer/single-consumer only. `Ring::claim_consumer` atomically claims the sole consumer across process mappings; the returned non-Clone, non-Sync consumer exposes only `&mut self` pop. Reservation admission is linearized with producer close by a single atomic head word. Drop publishes an explicit abandoned slot and marks incomplete. Process death between reservation and publication remains `PendingReservation` and never appears drained. `Full` is transient and does not itself mark incomplete. The crate `publish` API retries for a cooperative budget of at most 100 ms, pauses for at most 100 μs or the remaining budget, then marks overflow/incomplete only when the final wait budget expires. It checks the nominal deadline before retrying admission. It reports actual elapsed monotonic time and retry count; OS scheduling can overshoot the nominal deadline.
- The consumer claim is released when its handle is dropped normally. A process crash can leave the claim bit set; this prototype has no stale-claim recovery protocol.
- Shared-file creation is exclusive and no-follow. Open rejects symlinks, non-regular files, truncated/oversized files, and incompatible headers.
- Participants must not truncate the backing file or modify header/slot state outside the ring protocol. Passing an FD with seals/SCM_RIGHTS can strengthen this at future integration.
- `Ring::create` and `Ring::open` are unsafe because ordinary filesystem APIs can still truncate or mutate a mapped file. The caller must uphold the no-truncate/no-out-of-protocol-write contract for every live mapping. Consumer claim is released when its handle is dropped normally; a process crash can leave the claim bit set, and this prototype has no stale-claim recovery.

## Local commands

Run offline from this directory:

```sh
cargo test --offline --locked
cargo run --offline --locked --bin ring_qualify -- create /tmp/telemetry-ring.bin 128
cargo run --offline --locked --bin ring_qualify -- write /tmp/telemetry-ring.bin 16
cargo run --offline --locked --bin ring_qualify -- publish /tmp/telemetry-ring.bin 16 25
cargo run --offline --locked --bin ring_qualify -- write-tagged /tmp/telemetry-ring.bin 0 16
cargo run --offline --locked --bin ring_qualify -- close /tmp/telemetry-ring.bin
cargo run --offline --locked --bin ring_qualify -- read /tmp/telemetry-ring.bin
cargo run --offline --locked --bin ring_qualify -- remove /tmp/telemetry-ring.bin
```

Use separate processes for each command. `write-tagged PATH PRODUCER_ID COUNT` writes records with producer ID (u64 LE), ordinal (u64 LE), checksum (u64 LE), and zero-filled remainder. The checksum is `producer.rotate_left(17) ^ ordinal.rotate_right(11) ^ 0x54454c454d455452`. `verify-tagged-read PATH WRITER_COUNT RECORDS_PER_WRITER` checks exact uniqueness, count, and checksum after close. `abandon PATH` drops a reservation and leaves a consumable Abandoned marker; `crash PATH` exits with a live reservation, simulating producer death and leaving the reader PendingReservation. `hold-consumer PATH MILLIS` prints and flushes a claimed line, then holds the claim for the bounded duration; a competing `read` should fail with AlreadyExists. `slow-read PATH [MILLIS]` claims first, then waits before draining. Truncating the backing file before `read` exercises open rejection. This prototype does not provide recovery, timeout wrappers, event decoding, durable journaling, physical memory accounting, or helper-death policy.

`publish PATH COUNT WAIT_MS` invokes the bounded producer policy for each fixed record, prints each record's retry count and actual elapsed nanoseconds, then prints totals and the final ring snapshot. `WAIT_MS` above 100 returns `invalid_wait` without modifying the ring. A final `full` result marks overflow/incomplete and includes its actual retry count and elapsed time; `closed` and `corrupt_slot` remain distinct failures. The budget is cooperative rather than a hard scheduling deadline.
