# Current build six-case protocol fixture

This folder adapts the preserved `full-bootstrap-buffer-repair-v1/protocol-sixcase-v1` preparation workflow for current source freeze `8b178c97e102f3bbe6390e0a07987d7525b4bd4d7d8beb4958ad6a54a8761eb3` and canonical build manifest `058aa84b25035fde26c1d0fd7881160712b81d3eb84ea7f23eeabe03b3814976` (build action `03ebeba75d084672aa2d8708528c9261`). The earlier workflow remains unchanged.

## Probe reuse proof

The protocol probes were previously built from freeze `4b8ed54372a49ae885e5f874b388a488590bc465dba52b5cf0f8b6abb6b1c6f0` and build `7705b0dde56eb805a37f8e07c9014cabbb58e10dce1ff9ea263bf2c59465f99a`, by action `99b56859b0b6426ba838a334f8f9097b`. The adapter does not assert that these identities match the current worker build. Before reuse, it checks the old action receipt and output identity, pinned compiler/toolchain identity, successful locked offline x86 release commands, and byte-for-byte equality of every selected Rust compile-input path between the old and current freeze manifests.

The proof covers 24,380 paths: workspace Cargo manifests and lock, `.cargo` configuration, every Rust source except the separate telemetry-extension binary module, all of `crates/`, and the complete `vendor/` tree. All 24,380 paths have the same path set, byte counts, and SHA-256 values in both freezes. The only changed source paths are `python/budget_policy.py`, `python/campaign.py`, `python/controller.py`, and `src/bin/telemetry_extension.rs`; the Python files are not Cargo inputs, and `telemetry_extension.rs` is selected only by the separate `telemetry_extension_main.rs` target. The actual x86 helper and launcher binaries come from the current Q9 bundle. The proof file is included in the candidate at `candidate-run003/identities/probe-reuse-input-equivalence-v1.json`.

## Six cases and limits

The prepared suite retains all six reviewed cases: normal single-round trace, two-round same-worker/helper warm reuse, synthetic 4,096-row Snappy Q6 correctness, collector-sink failure, trace-cap failure, and runtime-response serialization. These are component fixtures; the Q6 input is not TPC-H SF1. Existing limits are unchanged: 16 MiB worker heap, 31 MiB helper allocator cap, 40 MiB helper address-space limit, 192 MiB container memory, 96 PIDs, two x86 vCPUs, 2 GiB guest memory, and no network. The candidate is marked `NOT_QUALIFIED_NOT_ADMISSION`.

## Current preparation

`candidate-run003/` is the current pinned candidate (989 files; manifest SHA-256 `b6d571d6e935fedc9bbb4b9158dcb408c5e27f3f57e0efd4885bb1779d277217`). Its probe-input equivalence proof SHA-256 is `c58100b2ae636c64c18c75251853800710c0a94ed9414f575153f6fcf63ed67b` and includes the complete vendor tree. `run003-work/preparation-receipt.json` (SHA-256 `65b021cf222f0864e2612ccf7bc144d982275e302026def0e8dbb23c1f862276`) reports `PREPARED_NOT_LAUNCHED`, `vm_launched: false`, and `docker_started: false`; `run003-output/` is empty. The work folder contains a fresh overlay, seed ISO, wrappers, and a QMP path pointer file only; no VM or Docker process was started. Launch requires root review of the prepared artifacts.

Earlier local staging attempts are preserved and unlaunched. Run 001 had stale old-freeze/namespace guest labels; run 002 corrected those labels but its probe-input comparison did not yet cover all patched vendor dependencies. Run 003 includes the corrected guest pins and the full vendored-source comparison. Do not launch runs 001 or 002.

## Reproducible preparation command

Run from the repository root. It stages the candidate and no-NIC VM preparation artifacts only. It does not execute the launch wrapper, probes, Docker, AWS, or any reserve operation.

```sh
python3 evidence/qualification/platform-group-allocation-v1/worker-fixtures/protocol/prepare_protocol_suite_current.py \
  --bundle-root evidence/qualification/platform-group-allocation-v1/worker-fixtures/q9-001/bundle \
  --bundle-manifest-sha256 217d97eafbb77193cc075ba4bf143fd152a172ba8e1af1175b771b13722b65e3 \
  --canonical-build-manifest-sha256 058aa84b25035fde26c1d0fd7881160712b81d3eb84ea7f23eeabe03b3814976 \
  --probe-identity evidence/qualification/memory-probe/full-bootstrap-bounded-drain-v1/full-truststore-v1/protocol-build-output-current/protocol-current-binary-identity.json \
  --probe-identity-sha256 ab97987e00869336d43a043108d061652ed1cda46869136bf219e90464b8f857 \
  --freeze-json evidence/source/freeze.json \
  --canonical-build-action evidence/actions/03ebeba75d084672aa2d8708528c9261/terminal.json \
  --probe-build-action evidence/actions/99b56859b0b6426ba838a334f8f9097b/terminal.json \
  --parent-disk evidence/qualification/memory-probe/full-system-x86-v1/run-003/offline-run.qcow2 \
  --parent-disk-sha256 5a0a0321726472b76b64b16ec20838cf5d7410a1fbcf863e8719bbfbb831c5d7 \
  --parent-seal evidence/qualification/memory-probe/full-bootstrap-x86-v3/supplemental-derived-parent-seal-v1.json \
  --host-guard evidence/qualification/memory-probe/full-system-x86-v1/vm_guard.py \
  --candidate evidence/qualification/platform-group-allocation-v1/worker-fixtures/protocol/candidate-run003 \
  --work-dir evidence/qualification/platform-group-allocation-v1/worker-fixtures/protocol/run003-work \
  --output-share evidence/qualification/platform-group-allocation-v1/worker-fixtures/protocol/run003-output
```

The exact preparation receipt is `run003-work/preparation-receipt.json`. Root review is required before any VM launch.

## Independent archive audit

`audit_protocol_sixcase_run003_v2.py` is the current-run adaptation of the preserved v3 auditor. It binds to candidate run 003, the current 8b178c97 freeze and 058aa84b build, the current canonical build action, and the old probe-build receipt only through the 24,380-path byte-equivalence proof. It checks all six cases, the guest's file/hash inventory, every mock-S3 body, the runtime-response requests, candidate source/binary identities, the no-NIC QEMU/container settings, and a clean guest/host shutdown. Archive reading is bounded to 128 MiB compressed, 20,000 members, 80 MiB per file, and 256 MiB total regular-file bytes; the 80 MiB member cap accommodates the pinned 68.5 MB query probe included in the raw results. It extracts only to `run003-independent-audit-work-v2/` outside the candidate.

The first recorded audit attempt is preserved as action `c4a1539a03024c3384f585d0528878d3`; it stopped before extraction because the initial 64 MiB per-file limit was too low for that identity-pinned probe. This is an auditor-bound correction, not a test result. The final audit report remains pending until v2 completes.

Do not run the auditor until run 003 has a terminal archive and sibling receipt and the host guard has exited and reaped QEMU. Then supply the exact archive SHA-256 and byte count from that receipt and hash the receipt file locally:

```sh
python3 evidence/qualification/platform-group-allocation-v1/worker-fixtures/protocol/audit_protocol_sixcase_run003_v2.py \
  --archive evidence/qualification/platform-group-allocation-v1/worker-fixtures/protocol/run003-output/<archive-name>.tar.gz \
  --archive-sha256 <receipt-archive-sha256> \
  --archive-bytes <receipt-archive-bytes> \
  --receipt evidence/qualification/platform-group-allocation-v1/worker-fixtures/protocol/run003-output/<archive-name>.receipt.json \
  --receipt-sha256 <sha256-of-receipt-file>
```

Until those terminal files exist, the six-case runtime result is unknown. Any successful audit reports component evidence only; it cannot establish combined 64 MiB qualification or admission eligibility.
