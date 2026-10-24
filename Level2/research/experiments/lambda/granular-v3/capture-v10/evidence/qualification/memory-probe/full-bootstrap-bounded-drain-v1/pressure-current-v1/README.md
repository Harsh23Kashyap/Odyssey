# Current-source simultaneous-pressure fixture (ops package)

Status: `INDEPENDENT_NAMESPACE_AWARE_COMPONENT_AUDIT_PASSED_NOT_ADMITTED`. This package adapts the
v6 simultaneous-pressure guest harness to the current bounded-drain source
freeze. It does not confer deployment qualification or admission status.

## Bound identities

- Source freeze: `a1e6b5b1be3556b473d8ab41e8d658ef2fc79d39b7fc33c7b9719c7b38f5fac1`
- Canonical build manifest: `b994bc8910adb65464bffa6423f941521fa26aafcc7bfd4cdccff79761b928da`
- Current x86 protocol probe identity: `521ea131c049e80841f668fe61b4e321edd5c2d523d5fb622390298a7cb680fe`
- Current remote trace protocol probe: `4c0693661dc9ffef4c9069aa148c9f3bb0505fbb2b3a7ac6e8df5bbf45ee00f9`
- Intended current candidate input: the Q3 staged bundle under
  `/private/tmp/edinburgh-qual/bounded-drain-v1/q3-001/bundle`; its selected
  manifest is separately bound by the staging receipt.

The harness and sampler in `template/` are byte-for-byte v6 copies. The guest
recipe is derived from v6 with a new run namespace, current-source labels, and
explicit 4 MiB arena / 100 ms producer-wait manifest checks. The verifier adds
checks against those values in the emitted trace index. `input-diff-v1.json`
and `adaptation-provenance-v1.json` record input identities and the exact
derivation. No v6 candidate binary or source snapshot is used as a current
input.

## Limits and required overlap

Keep worker fixed heap at 16,777,216 bytes, producer arena at 4,194,304 bytes,
helper Rust allocator cap at 32,505,856 bytes (31 MiB), helper `RLIMIT_AS` at
41,943,040 bytes (40 MiB), chunk limit at 8,388,608 bytes, trace cap at
17,179,869,184 bytes, and producer wait at 100 ms. These values must be
observed from current helper/worker receipts or decoded trace/index fields;
the fixture's request values alone are not proof.

The actual current telemetry extension and fixed-heap launcher must run inside
the existing loopback mock-TLS S3 fixture. The first successful chunk PUT must
be held while the supplemental worker keeps its synthetic fixed-heap ballast
live and continues producing/finishing the trace. Preserve the v6 process
identity checks, helper memory sampling, bounded container and VM limits, and
offline/no-NIC execution. The current source closure and current build/probe
hashes must be reverified before launch.

Any missing/invalid pin, failed allocator or RLIMIT readback, zero pressure
overlap, absent held-PUT sample, queue saturation without successful bounded
recovery, allocation denial in the success case, absent/duplicate/unverified
PUT bytes, incomplete trace/archive/resources/cleanup, or verifier error is a
failed qualification attempt. Preserve raw logs and receipts; do not convert a
failed or incomplete attempt into a complete trace claim. Supplemental
synthetic exhaustion remains a separate explicitly labelled fail-closed case.

## Prepared operations

`build_pressure_probe.py` snapshots and checks the current frozen source
closure, binds the canonical manifest/build gate and pinned tool versions, and
builds a separate supplemental Linux x86-64 probe. `prepare_current_candidate.py`
validates the selected staged bundle, current probe/build identities, and that
supplemental build receipt, then creates a new non-admission candidate. The build and candidate assembly succeeded, followed by guarded guest execution with exit 0. The first external verifier failed two PID-namespace identity/maps checks. That failed report remains preserved. A separately versioned independent auditor is required to resolve the observer-coordinate mismatch; this package is not admitted by guest success alone.

After review, the intended build command is:

```sh
python3 evidence/qualification/memory-probe/full-bootstrap-bounded-drain-v1/pressure-current-v1/build_pressure_probe.py \
  --expected-build-manifest-sha256 b994bc8910adb65464bffa6423f941521fa26aafcc7bfd4cdccff79761b928da
```

After that build succeeds and its receipt is reviewed, the intended candidate
assembly command is:

```sh
python3 evidence/qualification/memory-probe/full-bootstrap-bounded-drain-v1/pressure-current-v1/prepare_current_candidate.py \
  --bundle-dir /private/tmp/edinburgh-qual/bounded-drain-v1/q3-001/bundle \
  --bundle-manifest-sha256 0bce7ffac2927d9087f337696059952177462b3a794ba2fe47ea9d082d84f29a \
  --pressure-build evidence/qualification/memory-probe/full-bootstrap-bounded-drain-v1/pressure-current-v1/build-output-001 \
  --freeze-json evidence/source/freeze.json \
  --canonical-build-manifest evidence/build/manifest.json \
  --canonical-build-manifest-sha256 b994bc8910adb65464bffa6423f941521fa26aafcc7bfd4cdccff79761b928da \
  --probe-identity evidence/qualification/memory-probe/full-bootstrap-bounded-drain-v1/protocol-current-v1/build-output-001/protocol-current-binary-identity.json \
  --probe-identity-sha256 521ea131c049e80841f668fe61b4e321edd5c2d523d5fb622390298a7cb680fe \
  --canonical-build-action evidence/qualification/memory-probe/full-bootstrap-bounded-drain-v1/protocol-current-v1/fixture-v10/candidate-q3-run001/identities/canonical-build-action.json \
  --probe-build-action evidence/qualification/memory-probe/full-bootstrap-bounded-drain-v1/protocol-current-v1/fixture-v10/candidate-q3-run001/identities/probe-build-action.json \
  --output evidence/qualification/memory-probe/full-bootstrap-bounded-drain-v1/pressure-current-v1/candidate-q3-run001
```

These are command recipes only. The candidate command does not launch a VM or
start Docker.

## Current evidence

Build action `35c0c012fe17438bbabf119b8ded82d7`; candidate assembly `ccb0e19fe14e4adf9b5cd97f227cbac8`; VM preparation `7b491569204749dea38d634e67b250ec`; host run `f4217fd2ab9a407aa41bed84dd661c42`. Raw archive SHA-256 `de6db92f058828d7a01d579750a2d6e966d20b401f10382ac9be75e3d775f3b9`, 1,244,779 bytes. The original verifier compares in-container PID 11 to outer-VM PID 1336 directly; both observe start ticks 6537 and the exact helper executable. No production source or original candidate is changed to resolve this diagnostic issue.

The separately versioned `independent-audit-run001-v1.json` now passes all 24 checks after explicit namespace translation, with the original failed report preserved. It proves one stable outer helper identity across 104 rows, nine held-upload samples and eight bounded maps snapshots. Action `13ff967283954377a672892c24fd9ed9` records that audit; seven mapping checks passed in `efea9eacc0d9468d8c005ce591546a66`. This is still supplemental component evidence, not a replacement for a root-owned local-readiness receipt or deployed campaign admission.
