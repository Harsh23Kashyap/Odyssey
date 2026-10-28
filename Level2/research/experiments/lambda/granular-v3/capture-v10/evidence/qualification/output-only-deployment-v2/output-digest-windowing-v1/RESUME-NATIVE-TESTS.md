# Resume the candidate native test after the r1 disk stop

The first native attempt compiled dependencies and was stopped by the guarded
runner just below its 48 GiB floor, before the Rust test harness produced any
test summary. Its immutable result is
`evidence/build/output-role-candidate/a796dff3405a03e1bb96571604716621f306135f97da89aa98d93b5a7c4b1482/attempt-1/native-tests-r1/result.json`
(SHA-256 `b8cd419a3639b673aefb38878a0e8a1aa3dd22f85b9fb95299934714dbd493a7`).
It reports the expected `auxiliary::tests` command, `returncode: -2`,
`observed_pass_count: null`, and `stopped_for_disk_floor: true`.

The approved resume uses
`run_native_tests_resume.py` (SHA-256
`b0dabb5a183a81a6e854b18afc67364a7922f66344a28ceb550d61dee6705b89`). It
accepts only that exact stop receipt and the pinned candidate/runner identities.
It preserves r1 logs/result and the existing candidate-specific
`attempt-1/cargo-target`, writing only to a new `native-tests-r2` directory. It
does not clear or replace Cargo's partial build cache. The same exact command
is run with the original pinned toolchain, offline mode, test debug info and
incremental compilation disabled, one test thread, and a one-second
process-group disk monitor with the 48 GiB stop floor.

Root must first reclaim or otherwise confirm enough free space. The read-only
resume plan itself refuses when free space is below 48 GiB:

```sh
python3 evidence/qualification/output-only-deployment-v2/output-digest-windowing-v1/run_native_tests_resume.py
python3 evidence/qualification/output-only-deployment-v2/output-digest-windowing-v1/run_native_tests_resume.py --execute
```

The receipt must report exactly 14 passed tests and exit code 0. A resumed
Cargo command that again reaches the floor retains its r2 logs and stop receipt;
it does not imply a test result or build qualification.
