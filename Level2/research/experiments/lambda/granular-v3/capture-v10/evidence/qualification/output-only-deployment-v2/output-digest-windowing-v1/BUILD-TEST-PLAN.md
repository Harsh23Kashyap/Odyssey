# Bounded digest candidate: root-executed build/test recipe

This recipe is for a new immutable output-role source candidate derived from
archived-r3. It is not a campaign admission or a request to change the frozen
main worker. The current digest patch applies to the shared Rust digest helper;
the main controller still routes T operator cells to the main role, so this
patch alone does not qualify or route T cells.

## 1. Source candidate preparation

Run from `capture-v10` with the existing pinned local Python. First run the
read-only preflight and retain its raw output. It must report the archived-r3
source manifest `4e7b92ec8dc816613008daf1974e3e6b4888e90fc1b78fc3e18af58a789da35c`,
auxiliary baseline `95e1ecf5a3c50344f7ce639fe7f0b9705c43e364ec2761a496ea69c106860b46`,
candidate auxiliary `66c88393e4bc4e4ec7d3e667544fd7a49da559a907ef7cf701178d5907892af6`,
diff `abf19cea838907ca6d081fc3599f618166f9efffa3933f44c5f5c94a2df0afef`,
and source-review receipt `e3502c935335cfdb7dcc1b243d1bbafdbb4da261ae4c51ed8ffda669ad2fd7e9`.

```sh
python3 evidence/qualification/output-only-deployment-v2/output-digest-windowing-v1/prepare_source_candidate.py
```

Only after root reviews that read-only result, root may execute `--prepare`
with a fresh destination path. The preparer uses `/bin/cp -cR`, replaces only
`src/auxiliary.rs`, regenerates
`provenance/source/runtime-candidate-identities.json` and
`SOURCE-CANDIDATE-MANIFEST.json`, then verifies every source byte and the exact
file set. It binds the review receipt and the candidate source/test identities;
the status remains not built, not Linux qualified, not deployed, and not
admitted. Existing archived-r3 and failed r5 evidence stay immutable.

## 2. Focused native tests

Use the candidate root as working directory, the pinned local Rust toolchain,
offline cargo configuration, and the same new external `CARGO_TARGET_DIR` used
for the later release build, keyed by the candidate manifest hash:
`evidence/build/output-role-candidate/<manifest-sha>/attempt-1/cargo-target`.
The native tests and x86 build share that one external target directory, but
cross-architecture fingerprint reuse is possible rather than guaranteed. The
test runner disables dev/test debug info and incremental compilation to bound
test-artifact growth; those test-only environment settings are stripped from
the separately pinned release build environment. It keeps Cargo away from the
active checkout's default `target/debug`. Do not use the archived-r3 build runner without a reviewed
successor: its candidate pin and output-path assumptions are stale. The
root-executable `run_native_tests.py` makes a read-only plan by default and
runs with `--execute`; it polls every second and stops/reaps the Cargo process
group if free space drops below 48 GiB. It saves stdout, stderr and a typed
result under the candidate-hash attempt directory. Root must review the plan
and current headroom first; the reported margin is narrow.

```sh
python3 evidence/qualification/output-only-deployment-v2/output-digest-windowing-v1/run_native_tests.py \
  --candidate-manifest-sha256 a796dff3405a03e1bb96571604716621f306135f97da89aa98d93b5a7c4b1482
python3 evidence/qualification/output-only-deployment-v2/output-digest-windowing-v1/run_native_tests.py \
  --candidate-manifest-sha256 a796dff3405a03e1bb96571604716621f306135f97da89aa98d93b5a7c4b1482 --execute
```

The `auxiliary::tests` filter selects the 14 tests in the actual library
module. They include the 300-row digest-boundary test, typed decimal/null/date
and duplicate/order checks, all three fixture sizes in IPC and Parquet, and
corruption rejection. The recorded summary must show exactly `14 passed` and
zero failures; Cargo success with zero or a different number of tests fails.
The new boundary test compares logical digest fields for one 300-row batch
and three 100-row batches, while checking physical array-byte totals and batch
counts against each actual partition. Do not infer Linux/AL2023 behavior from
these native tests.

## 3. Exact x86_64 Lambda binary build

After the focused tests pass, reuse their exact external `CARGO_TARGET_DIR`.
Use a separately reviewed successor build runner or direct root-recorded
command with the same 48 GiB process-group guard and a new external lambda
output directory. Bind the build plan to manifest
`a796dff3405a03e1bb96571604716621f306135f97da89aa98d93b5a7c4b1482` and its
native test receipt. The pinned `tools/cargo-lambda-v1.9.2/cargo-lambda` CLI
requires the `lambda build` subcommand pair:

```sh
<capture>/tools/cargo-lambda-v1.9.2/cargo-lambda lambda build \
  --release --locked --offline --x86-64 --features lambda \
  --bin bootstrap --lambda-dir <new-external-output>/lambda \
  --output-format binary -j 4
```

Set `CARGO_TARGET_DIR` to
`<capture>/evidence/build/output-role-candidate/a796dff3405a03e1bb96571604716621f306135f97da89aa98d93b5a7c4b1482/attempt-1/cargo-target`.
Use the verified Zig 0.14.1 path from the candidate's
`config/build-toolchain.json` and the same sanitized environment as the native
tests. Recheck candidate, source freeze and toolchain pins immediately before
launch and during the build. Stop the process
group if free space reaches the existing 48 GiB floor. Record the resulting
ELF SHA/size and `file`/ELF architecture evidence. A successful build only
establishes a candidate binary; it does not qualify the runtime.

## 4. Required Linux follow-up

Root must run the exact resulting ELF through all six W fixtures in the
existing isolated AL2023 harness, one helper/worker process, with the original
16 MiB telemetry heap and full trace archive. The r5 W10000 abort is the
motivating failure. A successful unit test or build is not a substitute for
those six requests. Any future T routing requires its own versioned role and
request/identity review; it must not silently change the five frozen main
query worker requests.
