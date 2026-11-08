# Worked calibration invocation: `Q3-sf10-m1769-n1`

**Conditioning sample** (attempt `6867904d-a8cd-4d5f-b978-3d69b854713d`); not a retained or qualification estimate.

Memory: 1769 MB. Controller round trip: 66053605833 ns.

Application boundary: `application-future-wall-v1`; clock: std::time::Instant; integer nanoseconds; invocation scoped.

Measured application stages (ns):
- `finalization_suffix_ns`: 1267460276 (MEASURED)
- `handler_ns`: 61773080005 (MEASURED)
- `handler_prefix_ns`: 60505619729 (MEASURED)

Outer partition (ns), from the local application timing join:
- `cleanup_ns`: 172775660
- `fetch_ns`: 42706377833
- `finalization_suffix_ns`: 1267460276
- `handler_ns`: 61773080005
- `input_verify_ns`: 17589084273
- `other_sequential_ns`: 37381963

Trace audit is COMPLETE with full GET proof. Its inclusive nested durations overlap and must not be summed as query wall time. Likewise `elapsed_compute` is an overlapping elapsed metric, not OS CPU time.

**Join detail unavailable for this attempt:** physical plan and raw execution stages are null; plan comparison is UNAVAILABLE, worker nodes are unavailable, and no observed operator probe status or probe-side identity is present. The local evidence does not support native join build/probe or per-operator elapsed timings.

Evidence files (local):
- `evidence/raw/calibration.jsonl` (SHA-256 `7da216478b31a1f9234427857efdef1ff29a100dffc3a9c4d55c2ec48429fc8b`)
- `evidence/attempts/calibration/Q3-sf10-m1769-n1/6867904d-a8cd-4d5f-b978-3d69b854713d/request.json` (SHA-256 `f41895e64b34f33bb3fa2221192024ba6b27823607caefbea5c05965375722f4`)
- `evidence/attempts/calibration/Q3-sf10-m1769-n1/6867904d-a8cd-4d5f-b978-3d69b854713d/application-timing-join.json` (SHA-256 `71665d829cc71d3d094c4548daedc1fe74c3ebe64021d82ac540f9d57d07749e`)
- `evidence/attempts/calibration/Q3-sf10-m1769-n1/6867904d-a8cd-4d5f-b978-3d69b854713d/plan-comparison.json` (SHA-256 `86bc8c57606d078ce53c498c56852154d7d90671b525001ba40bb8254acd416c`)
- `evidence/attempts/calibration/Q3-sf10-m1769-n1/6867904d-a8cd-4d5f-b978-3d69b854713d/trace-audit.json` (SHA-256 `7fa2d005c26d1df1e46000a4621b130a366ce5481d849129fc5a7e635954e9c5`)
- `evidence/attempts/calibration/Q3-sf10-m1769-n1/6867904d-a8cd-4d5f-b978-3d69b854713d/trace-auditor-receipt.json` (SHA-256 `64e33bd40e0d38b8850e06551de0185a3985735ab2b828f412353b7a7100b933`)
- `evidence/attempts/calibration/Q3-sf10-m1769-n1/6867904d-a8cd-4d5f-b978-3d69b854713d/artifact-index.json` (SHA-256 `cd8da1ce441315d9ebad95a182ac2847734dd660d67df5964c6b5e170e8c3916`)
