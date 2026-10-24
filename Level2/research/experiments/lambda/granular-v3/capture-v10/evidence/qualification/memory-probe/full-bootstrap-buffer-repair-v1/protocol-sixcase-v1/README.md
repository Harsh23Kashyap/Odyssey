# Current buffer-repair six-case protocol candidate

This is an unexecuted adaptation of the previously reviewed protocol-current-v1 preparation recipe. It binds the six existing protocol cases to the current source freeze and current canonical x86 build, and uses the current x86 protocol probe identity receipt. It does not compile, execute probes, start Docker/QEMU, invoke AWS, or qualify runtime/resource behavior. Existing candidates and outputs remain untouched.

The full-truststore pressure fixture is not a replacement for this six-case suite. It covers normal single-round, warm two-round, collector-sink-failure, and trace-cap-failure paths while instrumenting one real TLS chunk upload under simultaneous worker pressure. It does not include the tiny Q6 worker-query correctness case or the standalone runtime-response serialization/ownership case, which are required members of the established six-case suite. Those are the two coverage gaps; this candidate retains all six original cases.

Current identities pinned by the preparation script:

- Freeze: `4b8ed54372a49ae885e5f874b388a488590bc465dba52b5cf0f8b6abb6b1c6f0`.
- Canonical build manifest: `7705b0dde56eb805a37f8e07c9014cabbb58e10dce1ff9ea263bf2c59465f99a`, build action `ad4680ad1d6d4178a51b59045710f3d0`.
- Current protocol probe identity: `evidence/qualification/memory-probe/full-bootstrap-bounded-drain-v1/full-truststore-v1/protocol-build-output-current/protocol-current-binary-identity.json`, SHA-256 `ab97987e00869336d43a043108d061652ed1cda46869136bf219e90464b8f857`, action `99b56859b0b6426ba838a334f8f9097b`. Probe identities are unchanged from the earlier protocol build, but this new identity receipt binds them to the current freeze and build.
- Input bundle is the staged current Q9 full-bootstrap bundle at `/tmp/edinburgh-qual/buffer-repair-v1/q9-001/bundle`, selected-files manifest SHA-256 `6e0edc50521f6a1a2030f1e71496e09b66e5be56c2a8f6071fb9c8e91a9a9630`.

The required six cases are normal single-round trace, two-round same-worker/helper warm reuse, tiny Q6 worker query, collector-sink failure, trace-cap failure, and runtime-response serialization. Existing limits stay in place: 16 MiB worker heap, 31 MiB helper allocator cap, 40 MiB helper address-space limit, 192 MiB Docker memory, and 96 Docker PIDs. The suite remains no-NIC and not admission eligible.

The pinned candidate preparer will create only fresh paths: candidate `candidate-run001` and output `run001-output` in this folder; preparation work is `/tmp/edinburgh-qual/buffer-repair-v1/protocol-sixcase/run001-vm`. It requires the existing powered-off sealed x86 parent at SHA `5a0a0321726472b76b64b16ec20838cf5d7410a1fbcf863e8719bbfbb831c5d7` and the recorded seal/guard paths below. Preparation command, executed successfully through `python3 python/record_command.py` as action `b78d3d9599f140e4908a68083932cd6a` (exit code 0):

```sh
python3 evidence/qualification/memory-probe/full-bootstrap-buffer-repair-v1/protocol-sixcase-v1/prepare_protocol_suite.py \
  --bundle-root /tmp/edinburgh-qual/buffer-repair-v1/q9-001/bundle \
  --bundle-manifest-sha256 6e0edc50521f6a1a2030f1e71496e09b66e5be56c2a8f6071fb9c8e91a9a9630 \
  --canonical-build-manifest-sha256 7705b0dde56eb805a37f8e07c9014cabbb58e10dce1ff9ea263bf2c59465f99a \
  --probe-identity evidence/qualification/memory-probe/full-bootstrap-bounded-drain-v1/full-truststore-v1/protocol-build-output-current/protocol-current-binary-identity.json \
  --probe-identity-sha256 ab97987e00869336d43a043108d061652ed1cda46869136bf219e90464b8f857 \
  --freeze-json evidence/source/freeze.json \
  --canonical-build-action evidence/actions/ad4680ad1d6d4178a51b59045710f3d0/terminal.json \
  --probe-build-action evidence/actions/99b56859b0b6426ba838a334f8f9097b/terminal.json \
  --parent-disk evidence/qualification/memory-probe/full-system-x86-v1/run-003/offline-run.qcow2 \
  --parent-disk-sha256 5a0a0321726472b76b64b16ec20838cf5d7410a1fbcf863e8719bbfbb831c5d7 \
  --parent-seal evidence/qualification/memory-probe/full-bootstrap-x86-v3/supplemental-derived-parent-seal-v1.json \
  --host-guard evidence/qualification/memory-probe/full-system-x86-v1/vm_guard.py \
  --candidate evidence/qualification/memory-probe/full-bootstrap-buffer-repair-v1/protocol-sixcase-v1/candidate-run001 \
  --work-dir /tmp/edinburgh-qual/buffer-repair-v1/protocol-sixcase/run001-vm \
  --output-share evidence/qualification/memory-probe/full-bootstrap-buffer-repair-v1/protocol-sixcase-v1/run001-output
```

Preparation produced a 988-file candidate with manifest SHA-256 `80c05a630a25dd22240a7f0774b7209f826900648aa7cb21f709f7d3d6bd05c4` and a guarded VM preparation receipt at `/tmp/edinburgh-qual/buffer-repair-v1/protocol-sixcase/run001-vm/preparation-receipt.json`. Receipt status is `PREPARED_NOT_LAUNCHED`; it records `vm_launched=false` and `docker_started=false`. The guest limits in that receipt remain 16 MiB worker heap, 31 MiB helper allocator cap, 40 MiB helper address-space limit, 192 MiB Docker memory, and 96 Docker PIDs. The generated launch command has not been run and requires separate review. Any later suite result remains component-only, not combined 64 MiB qualification, Lambda deployment evidence, or campaign outcome.
