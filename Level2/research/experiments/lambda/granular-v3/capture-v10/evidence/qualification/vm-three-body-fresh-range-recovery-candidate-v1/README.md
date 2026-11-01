# Exact failed-offload fresh ranged read recovery

SOURCE ONLY, pending independent review and exact future root authorization. No actual subject, SDK call, lock, large-body hash, VM read or unlink was performed by this candidate. It does not implement a reclaimer. Existing packets/actions remain immutable.

## Existing mechanisms reused and exact incident

This finite successor reuses the exact V3 preserve.py and operations.py by hash-pinned import: original-byte/index/backing checks, original inherited streaming tar verifier, actual native campaign lock, absent ACK, protected112/current source/canonical/ledger/historical-reference guards. Range response/coverage semantics follow existing parallel-range-verifier-v1/verify_ranges.py; direct positional assembly follows finished-overlay-preservation-v1/backup_compressed_finished_overlay_leaves_v2.py without that tool's part files, upload path or retry loop. Neither old range tool is run or modified. This packet's actual new range code is separately pinned/reviewed.

It binds only the original plan92d2, completed archive/index/receipt, old conditional upload intent, FAILED6183 action and READ_ONLY_HEAD4849 action. It also preserves both local-prefix checks: failedcaad (atime-sensitive comparison) and succeededa2aaa. The old partial is1,311,878,320B/SHA c4cf781081cfac4d34a2fd735f996f718bf7c7c4a82f645b6e55a77fedb1a976. It is a preserved local failed-GET prefix, NEVER remote full-object proof and NEVER copied/reused into this fresh download. No original PUT response/version is invented. No PUT, invoke or delete API exists in this tool.

## Fresh read protocol

Under the genuine campaign lock and an exact future root review:

1. Revalidate actual failed/HEAD provenance, all subject source refs, original plan/index/archive identities, old partial size/SHA/stable metadata, original VM bodies and protected source/ordinary ledgers/canonical/census. This future actual preparation/recovery may read large existing bodies as explicitly authorized; no such reads occur in source tests.
2. Fresh HEAD with ChecksumMode=ENABLED must equal the separately recorded HEAD identity: length, quoted ETag, VersionId state, last-modified, metadata and returned checksum fields. User metadata SHA and CRC32 are not treated as the decisive SHA body proof. Actual STS must match account356764711652; region/bucket/profile derive from actual frozen config.
3. Create exactly one new O_EXCL/O_NOFOLLOW file, final logical size1,481,913,275B. Four workers retrieve every byte fresh in fixed32MiB disjoint ranges; each read buffer is at most1MiB. No per-range body files, prefix copy or suffix spool. Every request uses the same IfMatch ETag and VersionId when returned. Each requires HTTP206, request ID, RetryAttempts0, exact ContentRange start/end/total, ContentLength, ETag and version state. SDK total_max_attempts=1; no automatic range retry.
4. Direct pwrite uses only declared offsets and rejects short writes. A shared mutex serializes free-space-check+pwrite and metadata publications. Per-range request/response header records precede streaming; each successful range is fsynced and its offset/end/bytes/SHA/ETag/version/request ID persisted. Each body must contain exactly its range and EOF, then close. Failure stops not-yet-started requests; all started workers finish/close before failure terminal. Already-started ranges may fail due to peer stop; no partial is silently retried.
5. Require a complete ordered gapless/nonoverlapping range map covering0..length-1, all finished receipts, file identity and full assembled SHA matching the original archive. Fresh after-HEAD must equal before-HEAD. No VersionId is invented for an unversioned object; this is ETag-conditioned, freshly complete ranged object content proof, not a numeric-version attestation or a single GET.
6. Fully stream-decode the new archive using the unchanged original tar verifier against the genuine original index. Recheck VM originals, old partial, protected source/canonical/ordinary ledgers/census and exact spool bounds. Only then publish recovery-receipt.json: FRESH_RANGED_REMOTE_FULL_BYTE_SHA_AND_DECODE_VERIFIED_ORIGINALS_PRESERVED_NOT_RECLAIM; single_full_get=false, fresh_every_remote_byte=true, old_partial_reused=false, unlink_authorized=false. Original failed action remains FAILED. No synthetic originalsuccess/oldremote-receipt is produced.

Each successful range has independently retained offset/length/hash/headers/request metadata. A future separately reviewed continuation could reuse those genuine conditional receipts after revalidation; this tool has NO resume/retry path. A failed recovery retains the new sparse/incomplete file and failure/progress records. Holes or zero-filled unwritten regions cannot qualify without exact range coverage, full expected SHA and decode.

## Finite storage authority

Original complete archive1,481,913,275 + old failed prefix1,311,878,320 + one new fresh file1,481,913,275 =4,275,704,870B. This is below4GiB=4,294,967,296B, with19,262,426B logical slack. Each compressed file remains<=2GiB. The wrapper also checks allocated-block totals (rounded new file before start and actual blocks after). No extra large body copy or decompressed filesystem tree is created. Metadata<=4MiB is reserved separately, with individual records<=64KiB and prepublication total-cap enforcement;160MiB physical metadata reserve remains. Free space must cover the entire remaining new full file plus these reserves before any read; each serialized write/publication checks headroom again. No claim that19MB is the operational metadata reserve.

Worker/query floor48GiB remains unchanged. Exact root review must explicitly authorize this bounded no-query spool operation below that floor. No worker setting, attempt allocation, cap, model, gate or scientific selection changes.

## Future root-only CLI

```sh
python3 -B evidence/qualification/vm-three-body-fresh-range-recovery-candidate-v1/recover.py --prepare-subject --output evidence/qualification/vm-three-body-range-subjects-v1/NEW/subject.json
python3 -B evidence/qualification/vm-three-body-fresh-range-recovery-candidate-v1/recover.py --subject SUBJECT --subject-sha256 SHA --review ROOT_REVIEW --output evidence/qualification/vm-three-body-preservation/NEW-FRESH-RANGES
```

Preparation acquires the real lock and writes only an UNAPPROVED subject binding current exact sources/action/protected context and spool identities. No SDK in preparation. Execution requires ROOT_APPROVED_EXACT_FRESH_RANGE_VM_READ_RECOVERY_NOT_UNLINK with exact subject_ref/tool_ref/range_tool_ref;three_spool_total_bytes4275704870;three_spool_cap_bytes4294967296;metadata_reserve_bytes167772160;temporary_spool_below_worker_floor=true;worker_floor_bytes51539607552. Future actual review/subject are NOT created here. Root must record actual execution in the normal pinned environment.

## Tests and honest limits

Eight tiny tests passed in final rerun ca9b72 (0.115seconds): fake S3 fresh complete assembly, exact ranges/short last range, old prefix untouched, no part bodies, bad status/range/length/ETag/version/retry count, short/extra/wrongSHA/postHEAD failure, initial physical/cumulative cap refusal, source ordering/pins/no-upload/no-unlink and actual CLI missing-authority refusal. Tests patch only tiny core chunk/read sizes. Native context/large bodies/real SDK/operational lock are NOT exercised. Wrapper order is source-asserted, not a mocked end-to-end native qualification claim. No performance estimate is made.

Before original unlink, root still needs actual successful fresh recovery/action-bound result plus independent full SHA/decode/protected-state assessment and a separately reviewed finite reclaimer bridge for all3 spool cleanups. Existing V3 reclaimer does NOT accept this new schema/status and must not be tricked into calling it a single-full-GET or the failed6183 original success. No unlink authorization here.
