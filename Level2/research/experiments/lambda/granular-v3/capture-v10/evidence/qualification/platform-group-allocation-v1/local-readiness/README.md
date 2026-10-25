# Local readiness receipt operations

These operations are prepared but have not been run. The issuer refuses to write
a candidate without explicit full-truststore pressure audit, archive, raw
sidecar, preparation, and host-guard paths and SHA-256 values. The focused
platform fixture at 21 MiB VmSize is not accepted as the simultaneous-pressure
substitute.

The current identity pins are source freeze
`8b178c97e102f3bbe6390e0a07987d7525b4bd4d7d8beb4958ad6a54a8761eb3`, build
manifest `058aa84b25035fde26c1d0fd7881160712b81d3eb84ea7f23eeabe03b3814976`,
and canonical precondition `1d11d11b7d832ddab2d212ef786dc216d085f9f57dbf4fd69b69589b56e90ddd`.

The issuer requires the current run002 full-truststore audit plus the 34-check
platform-batch fixture and seven-check same-process post-pressure event audit.
Run it from the repository root; the issuer itself pins and validates each
run002 path and SHA-256 value:

```sh
python3 evidence/qualification/platform-group-allocation-v1/local-readiness/prepare_local_readiness_candidate_v1.py \
  --freeze-sha256 8b178c97e102f3bbe6390e0a07987d7525b4bd4d7d8beb4958ad6a54a8761eb3 \
  --manifest-sha256 058aa84b25035fde26c1d0fd7881160712b81d3eb84ea7f23eeabe03b3814976 \
  --canonical-sha256 1d11d11b7d832ddab2d212ef786dc216d085f9f57dbf4fd69b69589b56e90ddd \
  --pressure-audit <path> --pressure-audit-sha256 <sha256> \
  --pressure-archive <path> --pressure-archive-sha256 <sha256> \
  --pressure-sidecar <path> --pressure-sidecar-sha256 <sha256> \
  --pressure-preparation <path> --pressure-preparation-sha256 <sha256> \
  --pressure-host-guard <path> --pressure-host-guard-sha256 <sha256>
```

Candidate issuance remains noncanonical. The promoter is a separate root-review
operation and must not be run until the complete candidate bytes and active
canonical hash have been independently reviewed:

```sh
python3 evidence/qualification/platform-group-allocation-v1/local-readiness/promote_local_readiness_v1.py \
  --candidate-sha256 <reviewed-candidate-sha256> \
  --canonical-sha256 1d11d11b7d832ddab2d212ef786dc216d085f9f57dbf4fd69b69589b56e90ddd \
  --root-review
```

The receipt scope is the finite `LOCAL_PINNED_X86_READINESS` allocation envelope:
16 MiB additive worker telemetry heap plus 40 MiB helper `RLIMIT_AS`; it does
not claim physical RSS, full 64 MiB saturation, AWS qualification, or main
campaign admission. The active canonical receipt is preserved under its exact
hash before atomic replacement, and the promoter rolls back if the live build
gate rejects the replacement.
