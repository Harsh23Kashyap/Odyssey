Exact-helper warm lifecycle fixture — STAGED, NOT EXECUTED

This is a reduced helper allocation reproduction, not an exact main Q6 workload reproduction. The exact deployed helper197369… and launcher13b78… are unchanged. The frozen safe-ID local runner uses the already qualified local output worker77c88… rather than deployed main workerb896…; that distinction remains explicit. No replacement/native build, cap relaxation or benchmark qualification is implied. Actual main/Q6 reproduction remains pending a separately bound local request/input/reference set and warm Runtime API route; the controller must not dispatch a new cloud query for this fixture.

prepare_runner.py verifies the exact frozen safeids runner649c2122…, then changes only lifecycle repetition/instrumentation and summary scope. Original six W positives (three sizes × IPC/Parquet) repeat eight cycles,48 total, each with unique safe attempt/request/artifact prefix. Descriptor negatives are not run or claimed. Same worker/helper processes remain alive throughout; every preceding invocation must produce COMPLETE+trace_complete receipt before continuing. The existing source/plan/ELF/helper checks, production trace validation, full tracing,16MiB worker,40MiB helper launcher,100ms resource sampler and total mock PUT cap remain unchanged. The instrumentation allocates in the separate Python harness, not the capped helper. It cannot establish native Lambda memory qualification.

Evidence: helper PID/start_ticks is bound once. Before INVOKE/Begin, first .gtrace mock PUT, and after complete receipt, save full bounded /proc/status and maps, task IDs and SHA-bound checkpoint rows. The first .gtrace PUT proves writer readiness occurred earlier; it is explicitly a LATE READY WITNESS, not the exact ready timestamp. Prefix ownership comes from the PUT object key rather than mutable Runtime.next state. No fixed pre-Begin→ready timing is inferred. Original helper.stderr.log retains allocator failures; no allocator snapshots are fabricated. A failure stops the original fixture and retains partial checkpoint/output evidence. Observe maps/task count growth versus allocator live counts before proposing release/reuse changes.

Local validation: three tests PASS actionc8fb4e841e3f4f82b6fd5faf1d2e1cf3. They compile the rendered runner, reject changed base source, assert unchanged exact binaries/receipt guards, and exercise fake-proc identity/map/task/duplicate/bound behavior. No actual preparation, binary, container, VM, AWS or query execution occurred.

Root review recipe (no launch):

    python3 -B evidence/qualification/helper-warm-lifecycle-fixture-v1/prepare_runner.py --output "$PWD/evidence/qualification/helper-warm-lifecycle-fixture-v1/prepared-r1"

Root must review generated runner and manifest. For later execution, reuse the already reviewed safeids AL2023 image+44773 Python overlay+outer TLS preparation and no-NIC QEMU/container recipe; mount this new prepared directory read-only next to the unchanged tools. Use guest-local root-owned results and bounded finish-copy, never direct container writes to host9p. Preserve local floorwatch policy and deadline;48 cycles may exceed the old6-case VM deadline, so no unchanged old launch script is approved by this README. Root must bind a bounded new deadline/result-disk budget before execution. A smaller first local run requires a separate explicitly reviewed cycles constant, not silent editing of this frozen source.

Inside that pinned no-NIC AL2023 container, invocation shape is:

    /var/lang/bin/python3.12 /warm-fixture/warm_runner.py --plan /tools/fixture-plan-r4.json --source-root /sources --compat-harness /tools/full_bootstrap_container.py --worker /fixture-bin/bootstrap --launcher /fixture-bin/telemetry-limit-launcher --extension /opt/granular-telemetry/telemetry-extension --output /output-root/result

The mounts/paths above follow the existing safeids fixture contract; this package does not create new guest assets or claim their current readiness. Preserve exact plan3105f167… and source manifest/a796 pins already enforced by the base runner. No network may be added. TLS private assets remain guest-local/private and are not copied into evidence. After execution root reviews all receipts, trace validation and helper PID continuity; success means only local helper warm allocation stress succeeded. Failure retains original classifications, never engine OOM or eligible benchmark outcome.

Exact image, Docker restrictions and mounts are recorded in LINUX-RECIPE.md.
