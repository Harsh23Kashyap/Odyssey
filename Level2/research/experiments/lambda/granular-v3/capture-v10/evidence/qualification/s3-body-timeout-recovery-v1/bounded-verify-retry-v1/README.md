# Exact pending original-response recovery: bounded full-GET transport retry

Prepared for root review; no apply, AWS call, ACK or gate change has been performed by the author. This is a small process-scoped adaptation, not a new campaign implementation.

Target: original readiness attempt `777b21a0-ee55-475d-8f53-07f8cb675e5f`, Q18/SF1/10,240 MB/N1. The saved `invoke-response.bin` and metadata remain immutable. The normal `campaign.py reconcile` command is used with the existing FINAL_INVOKE_RESPONSE proof; no query-invocation retry, worker timing rewrite or budget bypass is added. If normal settlement creates an archive-auditor session, its existing admission/accounting code charges it normally.

Only `remote_archive.verify_remote_reference` is replaced in this process, and restored in `finally`. Each logical verifier call permits **three total complete verification attempts** (initial + at most two retries, 0.5/1 s delays). Retries apply only to actual botocore ReadTimeoutError, ConnectTimeoutError, ConnectionClosedError, ResponseStreamingError and EndpointConnectionError instances/subclasses. An arbitrary same-named exception, TLS error, checksum, size, ETag, version, identity or logic failure is not retried.

Every attempt still executes the unchanged original full-object verifier. It performs fresh HEAD/conditional GET, verifies full length and SHA-256, closes the body and removes its own temporary file on errors. There is no byte-range resume, partial-file reuse, HEAD-only success or replacement checksum. The wrapper uses a dedicated named-profile S3 backend configured with **10 s connect, 30 s read, total SDK attempts 1**, and an STS account check. Only this full-verifier backend changes; normal controller and auditor clients remain untouched. Thus SDK retries cannot multiply the wrapper's three GET attempts. Each new logical verification call has its own logged call ID.

References must use the original request's bucket and artifact-prefix subtree. Reserve/confirmation keys and traversal segments are rejected before the backend. Source files, current freeze/build/qualification/config identities, original request/response/proof, and exact worker/analysis ledger baselines are hash-pinned in `prepared-manifest.json`. Preflight requires this attempt to be the sole pending worker, no pending analysis sessions, no existing OUTCOME/RESOLUTION or artifact index, and no protected confirmation/reserve ledger. It reads no protected ledger content.

All verifier starts, failures, retries and successes are appended and fsynced in `apply-evidence/full-get-retries.jsonl`. Original failed normal reconciliation receipts are retained. A failed or interrupted wrapper remains visibly attempted through its evidence directory; it cannot automatically apply twice. If normal settlement appends an OUTCOME and then another step fails, preflight refuses a rerun; recover the remaining archival step separately.

## Current frozen identities

- Manifest SHA-256: `6cdb46b539a9b0ce532478410e6ed07f24394d6da3e7f1ae155518a083a780ef`.
- `recover.py`: `633413a9a0acc84367e3895347a8828b3b5a5584923af98c14626dd01dce0bd0`.
- `retry_verifier.py`: `0a8f291f466e7a48c731501b7fe3abf8437c23a1e884df4ccea258b1f0e10ce8`.

The manifest pins 70 source/context files. The extra preflight test added afterward changes no production code or manifest. Default offline preflight passed against the actual original pending request. Recorded local test action `712214dd588f4524bcb5bc92918a982f` passed seven tests, including real verifier body timeout/cleanup and max-three GET exhaustion, TLS/checksum/fake-class refusal, profile/timeouts, foreign-reference rejection and preflight outcome/index/unresolved/drift guards. Tests use fake S3 and temporary fixture ledgers; no AWS.

## Root commands after independent review

Default offline preflight:

```text
python recover.py --root ABSOLUTE_CAPTURE_ROOT --manifest-sha 6cdb46b539a9b0ce532478410e6ed07f24394d6da3e7f1ae155518a083a780ef
```

Root writes a review file under this package with exactly these semantic fields (reviewer must be nonempty):

```json
{"status":"ROOT_REVIEWED_BOUNDED_FULLGET_RECOVERY","manifest_sha256":"6cdb46b539a9b0ce532478410e6ed07f24394d6da3e7f1ae155518a083a780ef","attempt_id":"777b21a0-ee55-475d-8f53-07f8cb675e5f","max_full_verifications":3,"worker_reinvocation_allowed":false,"reviewer":"ROOT_REVIEWER"}
```

Then add `--review ABSOLUTE_REVIEW_PATH --apply` to the same command. Use the already configured pinned Python environment containing boto3/botocore. Root should record both preflight and apply through the normal engineering action recorder. The wrapper itself calls the normal campaign reconcile action, which records its own outcome and audit charges. No operational admission or phase advance is implied by this package.
