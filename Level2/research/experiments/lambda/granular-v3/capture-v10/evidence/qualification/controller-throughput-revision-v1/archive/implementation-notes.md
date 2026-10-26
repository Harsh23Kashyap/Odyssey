# Controller throughput revision v1 — review packet

Scope: controller-only, post-response settlement. No worker, invocation, archive rules, qualification caps, reserve reads, or live AWS changes.

## Proposed implementation

1. Create a per-`settle_response` `ArtifactMirrorSession` containing a lock and a `Future` map. Its key is the canonical tuple `(bucket, key, version_id, etag, sha256, bytes, version_state)`; do not use SHA/path alone. The session is never persisted or shared across attempts.
2. Make `mirror_artifact(..., session=None)` retain the existing full verifier path when no session is supplied. With a session, the first caller performs `verify_remote_reference` exactly as today, recording the original full verification receipt plus the resulting path. Followers wait on the same future. Before reuse, revalidate the receipt's exact identity fields and `verification == DOWNLOADED_FULL_OBJECT_SHA256`, then rehash the local target and check size. A malformed/missing receipt, symlink, local mismatch, exception, or mismatched identity is a cache miss/failure; never claim new download proof. On a hit issue `head_object` pinned with `VersionId` where provided and `IfMatch` for a known ETag; check returned version, ETag, content length, plus ChecksumSHA256 when present against base64(SHA256). Keep the verifier receipt unchanged and retain acquisition time only in private session state; label each reused result separately without mutating the original receipt. HEAD never substitutes for the original byte proof.
3. Use a bounded `ThreadPoolExecutor(max_workers=4)` to mirror the observation artifact list (ordinary artifacts, pre-collection/output, sink ACKs) after the observation is decoded. Collect futures into their original indices, so artifact-index order remains deterministic. `mirror_artifact`'s timed call remains per-artifact; contextvars do not automatically propagate, so submit a `contextvars.copy_context().run(...)` per job. The executor context manager joins all tasks before settlement returns or raises.
4. Pass the same session to application completion and helper-capture ingestion through their mirror callback. Their artifacts are generally sequential and can still benefit from exact-object dedupe; do not alter their validation logic. A session is created only after successful response settlement begins, and is discarded on return.

## Integrity constraints

The existing `verify_remote_reference` remains authoritative for first acquisition. Do not modify archive/cache guards, full-trace assertions, caps, worker protocol, or qualification accounting. Any archive entry produced from a reuse must contain both the original `remote_verification` proof and explicit reuse metadata, with the original verification time unchanged. A distinct key/version/ETag/size/hash is always a distinct download. Any local byte or proof conflict must fail closed.

## Regression matrix to add

- Same exact identity: one full GET, second call HEAD revalidation + local rehash, both receipts retain `DOWNLOADED_FULL_OBJECT_SHA256` and identify reuse.
- Different key, bucket, version (including null/unversioned state), ETag, SHA, size: no reuse.
- Wrong HEAD ETag/version/size/checksum: fail closed; no reused artifact result.
- Tampered local file, symlink target, missing/malformed persisted receipt: fail closed or full verification according to the final chosen cache policy; never a reuse claim.
- First full GET failure: future propagates the failure; subsequent explicit retry may perform a fresh full GET.
- Concurrent duplicate callers: exactly one full GET; all results complete before return; output order matches input order when completions are deliberately out of order.
- Controller timing context is present in worker threads and is sealed with no unfinished scopes.

## State

This packet is design/review only. Active `python/controller.py`, helper modules, and tests are untouched. No tests or AWS calls were run.

## Executable staged implementation

The staged copy and tests are now present at `stage/python/controller.py` and `stage/tests/test_archive_throughput_revision.py`. The staged controller adds an attempt-local `ArtifactMirrorSession`: exact identity keys include bucket, key, version ID, ETag, SHA-256, byte count, and version state; the initial full GET proof is retained unchanged in memory and its acquisition timestamp is held separately in the session; reuse rechecks proof fields, local size/hash, and a fresh pinned HEAD (including SHA-256 checksum when S3 returns it). A failure propagates and removes the failed future so a later explicit retry can perform a new full GET. Initial observation artifact refs use a four-worker executor, maintain index order, wait for all futures before returning/raising, and copy the parent `contextvars` context into each job. Completion and helper-capture ingestion receive the same session-bound callback.

Validation run on the staged copy with active repository dependencies on `PYTHONPATH`:

- `python -m py_compile evidence/qualification/controller-throughput-revision-v1/archive/stage/python/controller.py evidence/qualification/controller-throughput-revision-v1/archive/stage/tests/test_archive_throughput_revision.py` — passed.
- `python evidence/qualification/controller-throughput-revision-v1/archive/stage/tests/test_archive_throughput_revision.py` — 10 mocked tests passed, covering duplicate full GET elimination, key/version separation, wrong ETag/version/checksum, tampered local bytes/proof, failed full GET retry, deterministic order with deliberately varied completion time, concurrent duplicate callers, and controller timing propagation/sealing.

No active source or tests were changed. No AWS calls, Rust commands, reserve reads, or full repository suite were run.

## Timing concurrency correction

Review identified that `ControllerTimings.stack` in active `operations.py` is shared mutable state and cannot safely represent nested scopes from copied ContextVars on multiple worker threads. The staged packet now includes `stage/python/operations.py` as a companion copy: the nesting stack is a ContextVar tuple, active-scope accounting is lock-protected, and JSONL appends already use `flock` in `actions.append_jsonl`. This preserves the copied parent scope and prevents concurrent push/pop from corrupting parent IDs. The timing regression now checks two real overlapping stream intervals, each mirror scope's parent link to the operation total, child stream links, and sealed unfinished count zero.

## Failed-attempt recovery / bounded stream analysis

`settle_function_failure` has no response artifact list to mirror, so the settlement cache is not used there. Its current orphan salvage path (`operations.salvage_attempt_artifacts`) lists only the exact original attempt prefix and is bounded by 32 pages, 8,192 objects, and 20 GiB by default. It downloads each listed object as a 1 MiB streaming loop, enforces listed-size and cumulative-byte bounds while reading, hashes the entire stream, checks producer SHA metadata when present, closes the body, and records per-object failures without manufacturing trace completeness. It does not retry transient failed stream reads. Recovery can be retried through the existing no-new-invocation reconciliation path, which reruns bounded salvage and gets a new salvage folder; it does not resume partial temporary files or trust an old local partial as a downloaded-full-object proof. This is conservative but may repeat bandwidth after a transient failure. Safe optimization would require a durable per-object receipt binding bucket/key/version/ETag/size/SHA and local complete bytes, followed by pinned HEAD plus local rehash; absent that proof, re-download is required. Do not add automatic unbounded retries or let executor workers continue after a timeout/return.

Additional staged integrity fix: reuse now pins the resolved ETag and version from the original full-GET proof even when the producer omitted those fields. It compares those resolved identities on fresh HEAD. `ChecksumSHA256` is compared with the file SHA only when `ChecksumType == FULL_OBJECT`; composite checksum metadata is retained in reuse metadata without treating it as an object SHA.

Validation rerun after the timing and checksum revisions:

- `python -m py_compile .../stage/python/controller.py .../stage/python/operations.py .../stage/tests/test_archive_throughput_revision.py` — passed.
- `python .../stage/tests/test_archive_throughput_revision.py` — 12 mocked tests passed.

Portability and recovery-driver review follow-up: the regression locates the repository by bounded ancestor search for `Cargo.toml`, `config/campaign.json`, and `python/`, so it runs both from this archive tree and after copying the test under repository `tests/`. The e760 staged recovery driver pins the staged controller and operations hashes above, prevalidates the single unresolved dispatch and request/response/metadata hashes, then rechecks under `campaign_lock`; `resolve_attempt` checks final response hashes again. Its AWS client factory returns `client=None` and the path calls no dispatch/invoke routine. Its fresh full-GET retry monkeypatch is effective for the staged controller's runtime import of `remote_archive`. Caution for any failed apply: if settlement wrote some immutable files before failing but did not append the outcome, a second settlement can hit immutable conflicts (including timestamped artifact-index content). Inspect partial outputs before any retry; once an outcome/resolution exists, `resolve_attempt` rejects replay.


Replay-conflict correction: an application timing join stores the verifier receipt immutably, so adding an internal `verified_at_ns` field to the initial `remote_verification` would break recovery replay immediately. The staged future now stores `(unchanged mirror result, private acquisition timestamp)`; the owner result is regression-compared with the pre-optimization mirror result for exact equality, and reused outputs carry the original acquisition time only in their separate `reuse` object. Current final suite: 13 mocked tests pass.
