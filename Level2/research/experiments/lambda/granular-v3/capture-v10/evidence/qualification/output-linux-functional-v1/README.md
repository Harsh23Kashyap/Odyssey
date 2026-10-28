# Output-role AL2023 functional fixture

This is a local functional fixture for the exact output-role bootstrap and helper package. It is not a Lambda invocation, deployed execution, performance result, memory qualification, campaign gate, or main-campaign admission.

## Frozen inputs

- Prepared request plan: `fixture-plan-r4.json`, SHA-256 `06beed1540d212f067ca3b0f8faec8b7ce6b92ffc799fe18e6971a983a3b4ad2`, status `PREPARED_NOT_EXECUTED`.
- Output worker package: SHA-256 `7a5b1e96463151f47b032975232bf8503f33c65dbebd2bf63c6c4da621a32268`; bootstrap ELF SHA-256 `bb479bb7f7371d1d66f43f899026e89e4c2cfded760811515bc19c7e43fd822f`.
- Candidate source manifest: SHA-256 `4e7b92ec8dc816613008daf1974e3e6b4888e90fc1b78fc3e18af58a789da35c`.
- Telemetry layer ZIP: SHA-256 `613d82e995075e5712363269d3f56a577908a34fa0ee6edb7a8dbbe7faa29db7`; launcher SHA-256 `13b78ffc7cca4c437eca8d863d86effc230761a7c8f14d1d5296ddccbb9875bb`; helper SHA-256 `197369b9434606ae21c5221d56aa7a613d9122f45bd9ef048c6773e6e2702219`.
- Runtime protocol harness: `full-bootstrap-x86-v9/full_bootstrap_container.py`, SHA-256 `9489cef74201da19497a12c26b05b0a648e890bbeead7219291a8ce2117108ef`. The harness only supplies loopback Runtime API and S3 protocol utilities; platform events go to the real helper on port 4243.
- The fixture uses six production-built requests: W1000, W10000, and W100000, each encoded as Arrow IPC and Parquet. Each has zero source-Parquet inputs; the plan references the exact verified archived Arrow IPC fixture.

## Planned local execution

`prepare_guest_run.py` verifies all 24,479 candidate source files against the source manifest, pins the output ZIP/layer and protocol harness, verifies the sealed run-003 parent disk and AL2023 image archive, then creates a new sparse qcow2 overlay, NoCloud seed, extracted executable bundle, and empty result share. It does not start QEMU. The host disk floor is 48 GiB free. The source tree and AL2023 image archive are mounted read-only; only the separate result share is writable.

The planned outer guest is the existing x86_64 run-003 Ubuntu Docker host, booted from a fresh overlay under QEMU TCG with 2 vCPUs, 2 GiB RAM, and no NIC. Inside that guest, the pinned AL2023 image is loaded offline, checked for the expected image ID and Amazon Linux 2023 identity, and run with `--pull=never --platform=linux/amd64 --network=none --read-only`, a 2 GiB container memory ceiling, and the real output ELF/helper. These are local fixture limits, not Lambda resource claims.

After independent source review, the intended staging command from the capture-v10 repository root is:

```sh
python3 evidence/qualification/output-linux-functional-v1/prepare_guest_run.py \
  --source-root evidence/qualification/output-only-deployment-v2/source-candidates/archived-r3 \
  --package-root evidence/build/output-role-package-r3/prepared-r1 \
  --plan evidence/qualification/output-linux-functional-v1/fixture-plan-r4.json \
  --runner evidence/qualification/output-linux-functional-v1/al2023_output_fixture_runner.py \
  --compat-harness evidence/qualification/memory-probe/full-bootstrap-x86-v9/full_bootstrap_container.py \
  --parent-disk evidence/qualification/memory-probe/full-system-x86-v1/run-003/offline-run.qcow2 \
  --parent-seal evidence/qualification/memory-probe/full-bootstrap-x86-v3/supplemental-derived-parent-seal-v1.json \
  --host-guard evidence/qualification/memory-probe/full-system-x86-v1/vm_guard.py \
  --image-archive evidence/qualification/platform-group-allocation-v1/al2023-analysis/images/provided-al2023-linux-amd64-v1.tar \
  --work-dir evidence/qualification/output-linux-functional-v1/guest-run-r1 \
  --output-share evidence/qualification/output-linux-functional-v1/guest-output-r1
```

The resulting `PREPARED_NOT_LAUNCHED` manifest and generated guest/QEMU scripts must be reviewed before launching the separate `launch-through-guard.sh`. A fresh run directory is required; no prior output is overwritten.

## Coverage boundaries

The local runner serializes each Runtime API poll behind its matching helper `INVOKE` event and waits for both worker and helper shutdown before writing a success summary. Positive outputs must retain per-request observation and complete helper receipts. Positive traces are checked with the production streaming trace reader as well as direct decoded boundary records. Process and visible cgroup samples describe only the AL2023 container/guest.

Negative coverage is deliberately labeled by the layer actually exercised:

- Four altered descriptors (bytes, row count, schema, logical digest) must be rejected by the worker-embedded frozen-catalog preflight before any S3 GET.
- The altered full-object body must be rejected by the full-GET checksum verifier before IPC decoding, with an ineligible response and a request-bound observation retained.
- The planned `corrupt_ipc_payload` case is **not exercised**. The exact ELF embeds the frozen catalog and requires its SHA-256; a body mutation that preserves the request descriptor cannot reach IPC decode after full-object verification. This fixture will not relabel checksum rejection as IPC decoder coverage.

## Current status

The local runner and host staging recipe are staged for independent review. Python syntax checks, a local Runtime `/next` release-gate regression, and a compatibility-construction smoke check pass. The AL2023 container and QEMU guest have not been started. No AWS call, Lambda invocation, deployment, active source change, gate change, or campaign admission was performed.
