# Hosted native54 adoption design v1

Status: DRAFT_FOR_ROOT_REVIEW_NOT_IMPLEMENTED. No gate, source freeze, build manifest or admission is issued. Phase B actual outcome remains a prerequisite for qualification adoption.

## Evidence and precise scope

Recorded parity audits 8b85e4fc331340e490a66aea72406066 and 3fc6abf054e046d3a65cdd109833c1c1 prove all 24,408 candidate54 members equal current bytes/sizes. The reverse difference is exactly four historical Mac toolchain records plus five campaign provenance records; no managed Cargo source is absent. Cargo coverage is all440 checksum maps/all21,302 declared files. Candidate SHA54d22f729c00594b08b956d4d877e61ef49f65678bf9c38cccebf9d9a11f458a; native run42029882842/headf4520ea677477be6ce0ba43b4eee4e27e39f949f completed success. Revalidate all identities at adoption time, not trust this text.

Do not widen campaign.build --reuse-identical-worker or local_native_qualification_compatibility: their historical equality claims are different and current compiler inputs have4 additions/3 changes versus CF.

## Minimal implementation surface

1. New versioned python/hosted_native_adoption.py verifier, with inspect(root, contract) read-only and verify(root, contract, root_review) approval-bound. Contract binds the two native terminal/run/artifact records and full-S3-readback receipts, source54 manifest/source audit, Linux toolchain manifest/archive audit, exact selected bootstrap/helper/launcher ELF rows, profiles/commands/environment and native test supplement identity. No network, extraction side effects or hidden compilation in verification.

2. Explicit opt-in verify-local flag --hosted-native-evidence <reviewed-contract>, mutually exclusive with --reuse-identical-native-tests. Existing campaign.verify_local runs current Python tests/reference/auxiliary compatibility checks and stable before/after source identity. New proof substitutes only hosted native test execution evidence, emits FRESH_HOSTED_NATIVE_TESTS_ADOPTED_NOT_LOCAL_EXECUTION. It must verify complete native suites/terminal mode, actual source54 + exact3-file supplement, test source hashes, toolchain and archived tests output. Source parity includes path/type/mode/size/SHA, and no unexplained current managed member may be absent. Fresh global controller/provenance identity remains current; it is not pretended to have run in hosted Cargo tests.

3. Existing freeze-source may run only after the new verify-local receipt is current. Existing archive.freeze_sources creates the real current global freeze, including controller and nine provenance inputs. Preserve old CF; candidate54 remains a build-source manifest, not rename it as global freeze.

4. Explicit build --adopt-hosted-native-evidence <same-reviewed-contract>, mutually exclusive with --reuse-identical-worker. require_verified_sources and before/after source identity remain mandatory. Verify source54 managed closure parity again; independently verify selected Linux compiler/toolchain records. Stage only verified selected native executables into evidence/build/artifacts/<fresh-freeze-SHA>/lambda/bootstrap/bootstrap, lambda/telemetry-extension/bootstrap and telemetry-limit-launcher, refusing symlinks/nonregular/preexisting mismatches. No path taken directly from untrusted ZIP/tar headers; scoped source bytes must already have reviewed retention/extraction provenance. Cap reads and preserve Mac48GiB floor; stream selected files if needed.

5. Reuse existing campaign.build ELF checks and packaging at lines650–696. Extract only this existing block into small private helper(s) if necessary, shared by compile/reuse/adopt routes, preserving exact ZIP bytes: timestamp2026-01-01, DEFLATED, worker member bootstrap0755; layer extensions/granular-telemetry0755, granular-telemetry/telemetry-extension0755 and granular-telemetry/musl-COPYRIGHT.txt0644. Validate launcher ELF64 little-endian x86_64/version/program headers/noPT_INTERP. License/source SHA come from fresh frozen managed source.

6. Reuse schema5 manifest construction at lines697–743, with build_mode ADOPTED_VERIFIED_HOSTED_NATIVE_ARTIFACTS, hosted_adoption proof/ref/review hash, actual hosted commands/toolchain/profiles. Set reuse_identical_worker_requested false and no false historical reuse_check/reason. Keep build_toolchain schema compatibility explicitly: represent actual Linux toolchain here, retain old Mac toolchain separately as historical/current-global-freeze provenance. Audit all manifest consumers before deciding schema5 extension versus schema6; do not place Linux records under existing Mac paths. Preserve all memory constants/profile/install paths, emit NOT_DEPLOYED/PENDING_DEPLOYMENT exactly as existing semantics. Immutable packages first, supersede mutable manifest only after full verification, then issue ordinary recorded build receipt.

7. New versioned qualification verifier/receipt after actual Phase B review. It binds fresh global freeze/build/package/layer/ELF hashes and exact reviewed source/production snapshot relation, proves required memory scope, healthy/fault cases and enforcement caps. Phase B fixture-only success is insufficient automatically: review actual production coverage and remaining required qualification first. Add a narrow new pinned receipt branch to require_telemetry_allocation_qualification without altering the existing parent or controller-only compatibility verifier. Deployment remains blocked until full scope is proven and ordinary forecast/input/source prerequisites pass.

## Source/toolchain mapping rule

Managed source is exact .cargo/config/crates/src/vendor plus Cargo.toml/lock as source54. Nine extra conservative reuse-classified inputs are separate immutable provenance: old Mac cargo-lambda archive/executable, Mac Zig wheel/executable, dependencies index, three approvals and engineering decision. Verify exact list against reverse-compiler-coverage-v1.json; unexplained tenth extra is refusal. Hosted commands must use reviewed Linux tools and approved release profiles. No missing vendor checksums, stubs, removed Cargo checksum files or narrowed engine source.

## Focused refusal cases

- Mutated/missing/extra managed source, nested vendor target omission, altered mode/symlink, or source changed during adoption.
- Wrong run/head/mode/status; artifact ZIP/S3 readback identity mismatch; truncated terminal; native-tests evidence replaced by build-only terminal.
- Unreviewed supplement, changed test source, incomplete suite or absent source/test-source binding.
- Wrong Linux tool SHA/version/command/profile/ambient override; old Mac identity presented as actual hosted compiler.
- Selected ELF SHA/size/mode mismatch, wrong architecture, dynamic launcher PT_INTERP, altered license/source.
- Archive traversal/link/duplicate entry; bounded metadata/file limits exceeded; preexisting destination mismatch; partial copy/packaging failure must not supersede manifest or issue gate.
- Wrong root-review/source/build/proof SHA; source freeze not the identity checked by verify-local; stale gate/config/ledger binding.
- Missing/failed/incomplete Phase B, insufficient production scope, changed helper40MiB/whole64MiB contract, changed192MiB/CPU/PID/container limits; no deployment despite successful native adoption.

## Alternatives rejected and implementation stop

Broadening historical reuse would misstate equality. Recompiling on Mac repeats expensive work without using successful reviewed native artifacts. Recommended route is explicit proof-bound adoption with shared unchanged packager and separate fresh qualification. Root design review and actual Phase B outcome precede implementation. No cloud actions, campaign queries, protected-file reads or gate mutations are part of this design.
