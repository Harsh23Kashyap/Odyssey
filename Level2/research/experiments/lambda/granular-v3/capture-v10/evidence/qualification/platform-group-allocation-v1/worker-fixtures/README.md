# Platform group allocation worker fixtures

These scripts adapt the preserved `full-bootstrap-buffer-repair-v1` workflow to the current source/build generation. `ops_common.py` derives `ROOT` as `HERE.parents[3]`; at this nested location it resolves to `capture-v10`. The prior scripts remain untouched.

## Pinned build and package review

- Source freeze SHA-256: `8b178c97e102f3bbe6390e0a07987d7525b4bd4d7d8beb4958ad6a54a8761eb3`, freeze action `a462524ec1fc4c1bb05d8bf487ba67c8`.
- Build manifest SHA-256: `058aa84b25035fde26c1d0fd7881160712b81d3eb84ea7f23eeabe03b3814976`, build action `03ebeba75d084672aa2d8708528c9261` (`SUCCEEDED`, `BUILT_NOT_DEPLOYED`).
- Package identity review action: `e54a7cdbe6a148fbaa25e0e19d30c699`; receipt: `package-review-v1.json`. It checks worker/layer ZIP contents and all three x86_64 ELF identities. It authorizes no launch or runtime qualification.
- Reviewed package identities: worker ZIP `eef900621130f138f19a8b3c45730bb2320ea5c2cff59d380671e12b5e0ed304`; layer ZIP `92fe600af0b297c76dd25cdd26d3e79003665def9847be27af55167669f72dba`; bootstrap ELF `e47d96429f37121969611045fbccb0778668fabd841d65fa6840263bda272e33`; telemetry extension ELF `5a6c9f40a8ae6466e74f60515051fe88843dde3ae4acede1b5072a269f6332b2`; launcher ELF `13b78ffc7cca4c437eca8d863d86effc230761a7c8f14d1d5296ddccbb9875bb`.

## Durable staging layout

`prepare_source_snapshot.py` creates `current-source-snapshot-v2/` as a bounded, freeze-checked source view plus the current canonical build manifest and worker/layer ZIPs. The fixture materializer rejects output paths nested under its source root. Passing this sibling source view preserves that guard while keeping all generated work under `evidence/`.

Current staged artifacts are:

- Q3: `q3-identity-lock-v3.json`, `q3-004/fixture`, `q3-004/bundle`, and `q3-004/vm/preparation-receipt.json`.
- Q9: `q9-identity-lock-v3.json`, `q9-001/fixture`, `q9-001/bundle`, and `q9-001/vm/preparation-receipt.json`.

The preparation receipts report `PREPARED_NOT_LAUNCHED` and `qemu_started: false`; the Q3 and Q9 output-share directories exist but are empty. These are prepared fixtures, not completed Q3/Q9 runs or qualification results. A root review is still required before launching either VM; no raw output archive or VM host guard exists yet.

Earlier Q3 attempts are preserved: the first draft pointed the output beneath the repository source root and failed its containment guard; the next draft omitted the current build package paths from its bounded source view. Those attempts did not launch a VM. The corrected v2 snapshot and Q3 attempt 004 preserve the containment and exact identity checks.

## Reproducible commands

These commands were used from the repository root. The review and preparation steps below do not contact AWS or launch QEMU/Docker.

```sh
python3 evidence/qualification/platform-group-allocation-v1/worker-fixtures/review_build.py \
  --build-action 03ebeba75d084672aa2d8708528c9261 \
  --expected-manifest-sha256 058aa84b25035fde26c1d0fd7881160712b81d3eb84ea7f23eeabe03b3814976

python3 evidence/qualification/platform-group-allocation-v1/worker-fixtures/prepare_source_snapshot.py

python3 evidence/qualification/platform-group-allocation-v1/worker-fixtures/stage_q3.py \
  --root-review-action e54a7cdbe6a148fbaa25e0e19d30c699 \
  --root-review-report evidence/qualification/platform-group-allocation-v1/worker-fixtures/package-review-v1.json

python3 evidence/qualification/platform-group-allocation-v1/worker-fixtures/stage_q9.py \
  --root-review-action e54a7cdbe6a148fbaa25e0e19d30c699 \
  --root-review-report evidence/qualification/platform-group-allocation-v1/worker-fixtures/package-review-v1.json

python3 evidence/qualification/platform-group-allocation-v1/worker-fixtures/prepare_q3.py
python3 evidence/qualification/platform-group-allocation-v1/worker-fixtures/prepare_q9.py
```
