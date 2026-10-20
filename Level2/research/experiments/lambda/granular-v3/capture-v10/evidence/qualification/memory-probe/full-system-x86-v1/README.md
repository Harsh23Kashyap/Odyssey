# Full-system x86 Linux qualification host

## Scope

This provides a QEMU TCG x86_64 Linux guest on Apple Silicon for exercising Linux `RLIMIT_AS`, `/proc`, and the current Docker fixture boundary. It is a functional emulation environment, not native x86 performance, Amazon Linux/Lambda behavior, or proof of combined 64 MiB telemetry ownership. Preserve the 40 MiB helper address-space limit and 16 MiB worker fixed-heap limit.

The full protocol fixture checks Linux and `/.dockerenv`; the current runner creates a Docker container with `--network=none`, `--read-only`, resource limits, and evidence mounts. Directly running `remote_trace_protocol_fixture.py` in the VM fails its guard. This recipe therefore installs Docker in a one-time networked provisioning boot, preloads the pinned image, then runs all cases in a second guest boot with no NIC. The cases are warm two-round remote trace, actual Q6 query plus evidence audit, both bounded fault cases, and runtime response. It also uses the immutable x86 bundle and copies it to guest ext4 before running to avoid 9p permissions affecting Docker bind mounts.

## Inputs

- Ubuntu 24.04 Noble amd64 cloud image dated 2026-10-17: [image](https://cloud-images.ubuntu.com/noble/20261017/noble-server-cloudimg-amd64.img), [official `SHA256SUMS`](https://cloud-images.ubuntu.com/noble/20261017/SHA256SUMS), and [package manifest](https://cloud-images.ubuntu.com/noble/20261017/noble-server-cloudimg-amd64.manifest). The manifest lists Python 3.12, OpenSSL, and cloud-init; Docker is installed during provisioning.
- Immutable fixture image: `python@sha256:2ed6491b93cd49272ee6de2b5a38440c3448360322c089fc23e370722d74179d`.
- Immutable host bundle: `evidence/build/qualification-host-v1/qualification-host-v1.tar.gz`, SHA-256 `528a452387f05107b386820b73d67586226835c65723553d73239aaa95f6e799`.
- Optional mechanism supplements: the x86_64 RLIMIT witness and production-capacity fixed-heap executable are copied only when their build receipts and expected binary hashes validate. Missing inventory is recorded as two explicit `SKIPPED` entries. These are standalone mechanisms, not a combined memory result.
- QEMU official reference for [9p `-virtfs`](https://www.qemu.org/docs/master/system/invocation.html#virtfs); cloud-init [NoCloud seed format](https://docs.cloud-init.io/en/latest/reference/datasources/nocloud.html). The macOS host creates the `CIDATA` seed ISO with `hdiutil makehybrid`.

## Prepare only

The host has QEMU 11.1.1 and the `virtio-9p` device was confirmed present. The Ubuntu image download is being prepared separately under `downloads-001`; the script below waits for the completed image, checks the official dated checksum-list entry and expected SHA-256, and reuses that path without another download. From `capture-v10`, it verifies the pinned bundle and each member manifest, conditionally stages the two supplemental binaries only with their expected hashes, then builds seed/disk inputs and prints the one-time provisioning command plus the offline-run command:

```sh
bash evidence/qualification/memory-probe/full-system-x86-v1/prepare-host.sh
```

For a later frozen bundle revision, pass its immutable archive path, digest, and archive root explicitly (`QUAL_BUNDLE_ROOT=qualification-host-v2` for v2), for example `QUAL_BUNDLE_ARCHIVE=/path/to/new.tar.gz QUAL_BUNDLE_SHA256=<64-hex-sha> bash .../prepare-host.sh /new/run-directory`. The chosen path and both expected/observed hashes are retained in `host-inputs.txt`.

The default bundle is the currently retained qualification-host-v1 snapshot. If the source/profile update produces a replacement bundle, pass that exact archive and SHA-256 through `QUAL_BUNDLE_ARCHIVE` and `QUAL_BUNDLE_SHA256`; do not silently reuse the older snapshot.

The script prepared `run-002` using qualification-host-v2 with its explicit archive-root override. It does not download the image or boot a VM. The provisioning boot subsequently completed, and its separate offline overlay is running; inspect actual receipts before treating a case as passed.

## Two boot sequence

1. Start the printed provisioning command. It uses two vCPUs, 2 GiB RAM, single-threaded TCG, a 16 GiB sparse qcow2 disk, serial log, and user-mode NAT without `hostfwd`. Cloud-init installs `docker.io`, preloads the pinned image, installs the qualification systemd unit, sets a provisioned marker, and powers down after cloud-init finishes.
2. Start the generated `run-offline.sh`. It attaches immutable input and writable output 9p shares, sets `-nic none`, and boots the provisioned guest overlay. The systemd unit runs the hashed `guest-run.sh` wrapper. The wrapper copies the bundle from read-only 9p to guest ext4, verifies every member against `selected-files.sha256.json`, runs the fixtures in separate result directories, audits Q6 output, hashes the retained results, writes a single `.tar.gz.partial` then atomically renames it to `.tar.gz`, writes a hash receipt, marks the run consumed, and powers off. Failed cases are preserved in the same archive and represented in the case status list. Two optional, separately labeled supplemental runs check the x86 RLIMIT witness through the exact launcher and the 16 MiB fixed-heap qualification binary; absent or invalid hash inventory produces two explicit `SKIPPED` statuses.

Guest memory is bounded at 2 GiB. The Docker fixture itself retains the existing 192 MiB outer container memory limit, `--network=none`, readonly source, no capabilities, and the helper's 40 MiB limit. Worker heap remains 16 MiB. No host ports or bridged interfaces are used. The first boot has outbound access only for package/image provisioning; the test boot has no NIC, and each fixture container has `--network=none`.

## Execution limits

QEMU TCG on Apple Silicon may be slow. The runner's existing timeout is retained and failures/timeouts must remain visible; do not adjust caps to get a pass. Preserve QEMU command/version, guest kernel and `uname`, Docker version/image digest, bundle and binary identities, serial logs, per-case receipts, standard output/error, Q6 audit, and raw outputs. A complete fixture receipt under this VM demonstrates Linux functional behavior only. It does not promote qualification or establish a whole-process or full 64 MiB bound.

## First offline result and host corrections

Run-002 archived all failures. Docker rejected the protocol/runtime cases because the guest exposed one CPU while the unchanged fixture requested two. The supplemental programs also failed to execute because guest copies preserved macOS UID 501 and mode 0700, and the container correctly had DAC capabilities removed. No result is a worker-memory failure or pass. Run-003 exposes two guest CPUs and normalizes ownership/executable modes on verified guest-only copies. Worker/helper caps and binary hashes remain unchanged. Run-002 snapshots remain intact.
