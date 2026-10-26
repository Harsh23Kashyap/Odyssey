# In-region archive auditor session stage

Evidence-only source package for one bounded Lambda invocation that audits a sequence of already completed query attempts. It does not invoke workers, execute SQL, alter campaign results, or mutate/delete raw artifact objects. `handler.py` remains the exact-object auditor core; `trace_reader.py` is its copied production reader.

## Runtime contract

The Lambda entry point is `session_handler.lambda_handler`. Runtime environment variables are `AUDITOR_SESSION_CONFIG` (JSON) and `AUDITOR_CODE_SHA256`. The event contains only `{"session_id":"<canonical UUID>"}`. The session config fixes the bucket, region, campaign, and S3 session prefix; it pins the session source closure, auditor code SHA, and core deployment. Limits are 1–64 jobs, at most 840 seconds, polling from 1–30 seconds, at least 45 seconds before beginning a job, and at least 5 seconds for the terminal write. Root configures these limits; event fields cannot override them.

For `<session_prefix>/<session_id>/`, the controller immutably writes sequential `jobs/job-00000000.json` objects, then later `CLOSE.json` with the next job number. The Lambda writes `START.json` before polling, one immutable `results/job-00000000.json` per consumed job, and `END.json` before returning. A session may expire before a job starts; in that case the job is left unconsumed for a separately admitted session. Job results are written only after the core's temporary audit directory has been removed. No result key is overwritten; duplicate immutable keys fail closed.

Jobs use `ANALYSIS` only for non-reserve blocks. The separately gated `INTEGRITY_ONLY` mode is accepted only for a reserve manifest with explicit `audit_mode: "INTEGRITY_ONLY"`; it outputs compact hash/count/version/byte-proof fields and no raw trace values, timings, operator metrics, object keys, or original request ID. A key SHA-256 binds each sealed proof to the exact submitted locator. Full GET byte completeness is reported separately from semantic trace completeness. `PARTIAL` results preserve successful full-byte proof prefixes and generic error codes; they never imply full verification. Trace-incomplete results retain all byte proofs but are not eligible as complete traces.

Schema-2 manifests can bind the worker observation containing its inline trace index, exact raw chunk ACK references, and optional helper-capture receipt/journal references. `supplemental_objects` must exactly bind raw retained uploads from that same helper journal. In both normal and sealed mode, every listed source object is HEAD-resolved, pinned to GET by current ETag/version, streamed in full, and checked against expected size and SHA-256. HEAD checksum metadata is compared only when S3 identifies it as `FULL_OBJECT`; composite checksums are not treated as full-file digests. The worker's full 16 GiB trace-byte allowance is preserved, with no lower event-count cap than the unchanged reader: 250,000,000 attempted/written events. The reader's maximum sequence bitset at that cap is 31,250,000 bytes (about 29.8 MiB); the cap is not empirically qualified by currently archived local traces. The auditor streams one downloaded raw trace chunk at a time through the unchanged pinned `trace_reader.inspect` and `IdentityAudit` implementation, deleting each temporary chunk before fetching the next. The configured total-read allowance is up to 32 GiB plus 21 MiB for a possible second retained copy of every trace chunk and bounded metadata; the object cap is 4,099 (observation, 2,048 worker chunks, two helper metadata objects, and up to 2,048 separate retained copies). A dynamic free-space check reserves at least 2 GiB for the reader's SQLite joins.

Normal analysis calls `trace_reader.inspect(..., integrity_only=False)` and preserves its boundary event counts and inclusive overlapping-duration summaries. Sealed reserve calls `integrity_only=True`; its response remains limited to counts, hashes, key hashes, versions/ETags, and proof/completeness flags. In both modes, `objects` is the complete unique S3 proof set and `supplemental_objects` is a subset for separately retained raw chunks; `object_count` counts the full set, while `expected_object_count` includes all planned refs. The normal response includes `expected_total_bytes`. Full byte verification remains separate from semantic trace completeness.

The session source closure is SHA-256 over length-framed `session_handler.py`, `handler.py`, and `trace_reader.py`. It is not the deployment ZIP digest. The controller must independently verify the published Lambda version's AWS `CodeSha256`, package/configuration, and source closure before invocation. Do not embed the ZIP's own digest in its contents.

## Offline verification

Run from the repository root:

```sh
python -u evidence/qualification/in-region-archive-auditor-v1/session-stage/test_session_handler.py
```

The suite uses a fake S3 client and synthetic trace bytes. It does not contact AWS. Deployment, IAM, runtime import, package reproducibility, global invocation-budget admission, and any live session invocation remain separate gates.
