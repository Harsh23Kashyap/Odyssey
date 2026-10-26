# e760 existing-trace auditor pilot runner

This package prepares one posthoc trace-audit session over the completed, nonreserve readiness attempt `e760a375-3e48-40f7-9dc1-39721a7613e4` (`Q6-sf5-m10240-n2`). It does not rerun the capture worker or SQL query. The default command is local-only. `--run-reviewed` is a separate AWS operation and must not be used until the root-reviewed template is complete, the deployment is Active, the query-dispatch freeze is current, and the root explicitly authorizes the pilot.

## Prepared evidence

`e760-pilot-preparation-v1/` is a local-only intermediate prepared before dual job-ledger snapshot fields were added; it is retained as staging history and is not eligible for root approval. After the server/package sources are final, rerun preparation to a fresh output path (shown below) to create the current review candidate. The generated one-job `ANALYSIS` manifest binds to the original e760 `request.json`, `artifact-index.json`, mirrored `observation.json`, worker trace index, and helper-retention receipts. Every source S3 object reference must have an existing downloaded-full-object SHA proof in the original artifact index, and its local mirror is rehashed before the manifest is made. The manifest has 58 acknowledged chunks and the existing helper-retention journal. No reserve input or payload is read.

The preparation receipt and job-plan SHA are local evidence only. The root-review template is intentionally unapproved and contains empty query-freeze fields. A completed receipt must retain action `RECORD_ANALYSIS_DISPATCH`, set `pilot_action` to `RUN_ONE_POSTHOC_ANALYSIS_SESSION`, bind the pinned function ARN/version and package/source/config/build hashes, and include the exact current query-dispatch-freeze receipt plus the fresh combined-ledger snapshot fields required by `admission.py`. The approval must explicitly cover only this session UUID and job-plan SHA.

## Budget and dispatch order

The runner applies the proposed caps of 1,536 auditor sessions and 46,752 analysis jobs, in addition to the unchanged combined 15,584 query-plus-auditor invocation cap. It appends an fsynced session `DISPATCH` under the same project shared-dispatch lock used by the controller and an `AUDIT_JOB_ASSIGNMENT` to both controller-stage job ledgers (`job-budget.jsonl` and `job-registry.jsonl`) under the canonical `job-budget.jsonl.lock`. Both job ledgers must agree exactly, and their current count and hashes are bound into root review. Assignments are consumed without refund. Any ambiguous invoke transport is retained as ambiguous and is not retried.

The pilot sequence is:

1. Verify the root-review hash, package build/workflow pins, frozen query-dispatch receipt, and current ledger fingerprint.
2. Confirm AWS caller account/profile and fetch the exact published Lambda version configuration. Require `Active`, the expected package `CodeSha256`, role, runtime, architecture, timeout, memory, ephemeral storage, and environment pins.
3. HEAD only the five exact session keys and require all to be absent. Do not list the session prefix or reuse partial state.
4. Append and fsync the analysis `DISPATCH` row and matching dual-ledger job assignment.
5. Conditionally publish the numbered job, then full-GET it with the returned S3 version ID or ETag condition and verify the exact SHA-256 and length.
6. Write and fsync an `INVOKE_STARTED` record, then call the published auditor exactly once with `RequestResponse` and SDK retries disabled. The invoke thread writes and fsyncs the exact response as soon as it receives it, independently of the S3 polling thread.
7. Poll for the job result while that call is pending. When result zero appears, conditionally publish `CLOSE.json` with `next_job_number: 1`; full-GET and hash-check it. Join the invoke thread; never abandon a still-running SDK call.
8. Full-GET START, result, and END; require `CLOSED`, exactly one successful job, the exact manifest/code/session-source/trace-reader pins, complete full-object hash proofs for every input reference, and a trace audit equal to the accepted local e760 audit. Only then write terminal evidence and append a durable `OUTCOME`.

An error after `INVOKE_STARTED` is unresolved unless AWS returned a definitive response and the S3 proof is reconciled. If S3 result polling or CLOSE publication fails after the auditor returns, the exact response and poll error remain durably recorded before the runner exits. Do not rerun this session, create a replacement session, or issue a second Lambda request after a transport ambiguity. Preserve all partial S3 objects and local action receipts for root review.

## Commands

Local preparation and offline tests:

```sh
python evidence/qualification/in-region-archive-auditor-v1/pilot-runner-v1/pilot_runner.py \
  --prepare \
  --output-dir evidence/qualification/in-region-archive-auditor-v1/pilot-runner-v1/e760-pilot-preparation-v2
python -m unittest discover \
  -s evidence/qualification/in-region-archive-auditor-v1/pilot-runner-v1 \
  -p 'test_*.py'
```

After separate root approval, the only live entry point is:

```sh
python evidence/qualification/in-region-archive-auditor-v1/pilot-runner-v1/pilot_runner.py \
  --run-reviewed \
  --job-plan evidence/qualification/in-region-archive-auditor-v1/pilot-runner-v1/e760-pilot-preparation-v2/job-plan.json \
  --review-receipt PATH_TO_ROOT_APPROVED_RECEIPT \
  --review-sha256 EXACT_APPROVED_RECEIPT_SHA256 \
  --output-dir evidence/qualification/in-region-archive-auditor-v1/pilot-runner-v1/e760-pilot-live-action-v1
```

No AWS operation was run while staging this runner. The first package rebuild with the deployment-reconciliation fixes passed 13 session protocol tests, 7 deployment tests, Python 3.13.14 offline import verification, and deterministic ZIP rebuild checks. Package build pins must be refreshed after the coordinated session-server fix is complete; the intermediate build receipt is not final authorization.
