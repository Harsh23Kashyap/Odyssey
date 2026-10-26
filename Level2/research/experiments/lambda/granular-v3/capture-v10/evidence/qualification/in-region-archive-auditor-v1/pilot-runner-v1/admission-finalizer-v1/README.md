# Root-reviewed query-close and pilot-review finalizer

Status: prepared for root review only. The script has not been executed. It does not call AWS, invoke Lambda, or read reserve outcome payloads.

## Purpose

The deployed auditor is active at published version 1, but its admission ledger is separate from the query controller. This finalizer closes the query side for the current source generation so the single e760 posthoc analysis job can use the existing `QUERY_DISPATCH_FROZEN` admission mode. The closure is scoped to the current `config/campaign.json` SHA-256 and active `python/controller.py` SHA-256. It does not pause the overall research goal. Install a combined-ledger bridge before any new query generation; that new generation is outside this closure.

The finalizer requires, while holding the canonical shared-dispatch budget lock:

1. Every nonreserve query `DISPATCH` has exactly one matching `OUTCOME` or `RESOLUTION`; a second terminal record of any combination, torn ledgers, orphan terminals, unresolved dispatches, and mismatched counts fail closed. Reserve ledgers are accessed only via the existing count-only admission snapshot. A nonzero reserve dispatch count stops the finalizer because this code does not inspect protected reserve outcome IDs.
2. The active query controller process scan finds no executed `python/campaign.py <action>` process from this or any configured related campaign root. It detects absolute and relative script paths, including the DNS wrapper form `... -- python/campaign.py readiness`, while ignoring compile and source-inspection operands. It repeats the check during application under the shared lock.
3. The current stop request is byte-pinned to SHA-256 `05952a787ddab1725009b7151061d1daa1e18d3c41f631e8cf1cd362d333cb33`. The current resume acknowledgement is byte-pinned to `48959de91270782eb19d892b7adb8ba16822eb73c6b91b17d346d404cafa2c9e`.
4. The active resume acknowledgement is copied byte-for-byte to `evidence/control/history/stop-resumed.json.<sha256>.json`, fsynced, then removed from the active control path. The existing stop request is not modified. The finalizer calls the actual active `python/controller.py::stop_requested` function and requires the exact `STOP_REQUESTED` result.
5. The latest query snapshot and all per-ledger hashes/counts are written into a `QUERY_DISPATCH_CLOSED` receipt with `no_future_query_dispatches: true`. The separate approval file is hash-bound to the current snapshot, e760 plan/session, deployed package, active version-1 inspection, and resume acknowledgement.
6. The finalizer writes a new `PENDING_ROOT_REVIEW` document. It runs `admission._load_review` against a temporary in-memory copy whose status is temporarily set to `APPROVED`; the approved copy is never persisted. This checks all package, plan, freeze, source, and budget pins before a human can approve the actual pending review file.

If execution is interrupted after the exact resume acknowledgement has been archived and deactivated, a rerun can recover the same byte-identical history object and continue, provided the root authorization and all current pins still match. It never reconstructs acknowledgement bytes from parsed JSON.

## Root review and execution

Generate the approval template only after the readiness batch has settled:

```sh
python evidence/qualification/in-region-archive-auditor-v1/pilot-runner-v1/admission-finalizer-v1/finalize_admission.py \
  --write-authorization-template evidence/qualification/in-region-archive-auditor-v1/pilot-runner-v1/admission-finalizer-v1/root-authorization-template-v3.json
```

Root must inspect the actual settled ledgers and template. Only after deciding to finalize, root may change the template status to `APPROVED` and set both `allow_*` fields to `true`. Preserve all bound snapshot fields and compute the exact file SHA-256. Then the root can execute:

```sh
python evidence/qualification/in-region-archive-auditor-v1/pilot-runner-v1/admission-finalizer-v1/finalize_admission.py \
  --apply \
  --authorization evidence/qualification/in-region-archive-auditor-v1/pilot-runner-v1/admission-finalizer-v1/root-authorization-v3.json \
  --authorization-sha256 EXACT_ROOT_APPROVED_FILE_SHA256
```

This local operation is not a pilot approval. It creates a fresh review candidate that still requires separate root review and approval before `pilot_runner.py --run-reviewed` can be considered. Do not invoke the auditor as part of this finalizer. Any changed ledger, live controller, stop-request bytes, stop-ack bytes, package, function inspection, or source generation causes a refusal or requires a newly reviewed template.

## Validation

Offline helper tests:

```sh
python -m unittest discover \
  -s evidence/qualification/in-region-archive-auditor-v1/pilot-runner-v1/admission-finalizer-v1 \
  -p 'test_*.py'
```

The tests cover exact DISPATCH settlement, torn/orphan/duplicate rows, actual readiness/stress process command shapes and DNS wrapping, source-inspection false positives, byte-identical acknowledgement archival/deactivation, and root-authorization scope checking. No test runs the finalizer's `--apply` path.
