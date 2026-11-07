# W high-memory functional qualification candidate (V12)

Inactive, local-only candidate. It reuses the pinned W build artifact and worker bytes; it does not rebuild Rust, dispatch AWS Lambda, or issue qualification.

The six positives are the exact `W{ipc,parquet}-{1000,10000,100000}-m10240` catalog rows. They are derived from the V11 plan using the pinned 12-cell workload catalog. All five existing descriptor/full-GET negative case names and mutation semantics remain unchanged and use the valid projected first request as control. The runner sets simulated Lambda memory from that projected positive request. Docker remains limited to 2 GiB for a local functional-only check; this candidate makes no 10 GiB cgroup, memory-capacity, Lambda-memory, or performance claim.

The 1,769 MB proof remains a separate run; unioning both local runs can prove 12-cell functional coverage only after root review. Deployment/readbacks and role qualification remain separately required.
