# Finite in-region original-archive verifier

SOURCE ONLY. No SDK, deployment, invocation, real archive/index/input read, operational lock or original-file cleanup was performed by this packet. Existing auditor code/version/configuration and scientific measurement gates remain unchanged. This proposes a separately qualified preservation helper, not a benchmark worker.

## Fixed scope and configuration

Source is verifier.py; deterministic ZIP stores those exact bytes as handler.py. Lambda handler is handler.lambda_handler. Proposed deployment is Python3.13/x86_64/1024MB/900seconds/3072MBephemeral with the existing execution role only if actual IAM permissions permit. Source/local tests, package identity, exact new qualified configuration/code/environment readback and genuine charge-before-invoke admission MUST pass before root dispatch. This packet neither deploys nor grants that admission.

Fixed source constants bind account356764711652/us-west-1/bucket harsh-lambda-full-v1-356764711652, the actual1,481,913,275-byte archive SHA89e69e7f5ed623e13468c075d33aa056d15e68995f9de922817ae491e7aa37db, original conditional key and quoted ETag8199ce0d9588786e84e4c8537bd42f0c. Small existing remote index is the archive key's parent+/index.json,2171B/SHA215d4adcab2c428a63af0c6964a2fea03546462bdb1b10f4d26871f4e67db472. It was uploaded separately by root; no original names/body hashes are copied into a new configuration document.

builder.config_for_job(job_id,index_key=None,restore_manifest_ref=None) produces a source-only config dict for a supplied canonical UUID. encoded uses sorted indent2 JSON plus newline. Environment must contain VM_ARCHIVE_VERIFIER_CONFIG with exact config bytes, VM_ARCHIVE_VERIFIER_CONFIG_SHA256, and VM_VERIFIER_PACKAGE_SHA256 set to the actual ZIP SHA AFTER building (no impossible self-embedded ZIP hash). Actual numeric-version qualified ARN must be arn:aws:lambda:us-west-1:356764711652:function:harsh-lambda-granular-v3-r10-preserve-<first12packageSHA>:<version>. Alias/$LATEST/wrongmemory/region refuse.

Config exact keys: schema_version1, archive{bucket,key,bytes,sha256,etag,version_id:null}, index{bucket,key,bytes,sha256}, proof_prefix=<fixedpreservationBASE>/jobs/<UUID>, optional restore_manifest_ref{bucket,key,bytes<=65536,sha256}. All keys stay under the fixed qualification-preservation prefix; no input, reserve, arbitrary bucket or query locator. Event exact fields: schema_version1,job_id,config_sha256. Serialized event/config and small receipt/index/manifest bounds64KiB. No parameter enables arbitrary workload execution.

## Fresh remote proof

1. Full-GET the bounded small index and verify exact length/SHA/canonical index; optionally full-GET the bounded restoration manifest.
2. Fresh HEAD expected archive size/ETag/metadata identity. If HEAD returns an S3 VersionId, pin it on the GET and require the returned version to match; no version is invented when absent. The historical config version_id:null does not claim the original PUT returned a version.
3. Require free local /tmp >= exact archive bytes+160MiB before starting the large GET. Stream one fresh full GetObject with IfMatch and version when observed, automatic SDK attempts1,1MiB buffers,<=2GiB own spool. Exact HTTP200/requestID/RetryAttempts0/length/ETag/version, EOF and full compressed SHA required. User metadata SHA/CRC32 are not substitutes for full body hashing.
4. Stream gzip/tar against exactly the three bound index rows: original path/mode/bytes/SHA are bound by the exact index; object members must be regular, unique, named objects/SHA and mode0444, with exact body size/SHA. Exact embedded index bytes required; missing/duplicate/extra/links/path anomalies refuse. This preserves the existing verifier's index/member/mode/hash semantics. Additionally, strict512byte header framing/zero padding/end markers and full gzip drain validate EOF/CRC rather than stopping at an early tar terminator. No filesystem extraction or decoded-body copies.
5. Fresh after-HEAD identity equals before-HEAD. Persist <=64KiB proof to fixed job/proof.json with conditional IfNoneMatch=* before returning success. Return small exact locator/size/SHA/version/ETag/PUTrequestID. Proof contains qualified function request/version/package/config identity, actual Python/boto3/botocore/runtime versions, HEAD/fullGET identities, index ref and decoded counts/checks. It does not publish original filenames/body hashes into a new local JSON.

Distinct success status is REMOTE_IN_REGION_FULL_GET_SHA_AND_TAR_RESTORE_PROOF_NOT_UNLINK. full_get.single_full_get=true and all_bytes_drained=true describe this NEW in-region GET only; neither old failed Mac GET nor failed ranges become successful. Verification timestamps are preservation diagnostics, not query timings. No raw local-cache closure or unlink permission is implied.

On error, sanitize to a bounded code/class and partial byte count/prefixSHA. With a valid configured client, conditionally persist job/failure.json; failure of that publication is explicitly FAILED_OR_AMBIGUOUS_NO_RETRY. No credential/exception message dump, print, automatic GET retry or success after proof-write failure. A hard runtime kill cannot guarantee a failure receipt and remains subject to actual admission/terminal reconciliation. Finally removes only this invocation's privately created temp directory; no request path is extracted/opened/deleted.

## Optional exact failure-byte restoration proof

Remote manifest exact top fields: schema_version1,archive_sha256,archive_bytes,plans[1..3]. Each opaque plan has schema_version1,plan_id,logical_bytes,sha256,ranges[{source_offset,destination_offset,bytes,sha256}],zero_gaps[{offset,bytes}]. Combined segments must partition0..logical_bytes with no gaps/overlap; source ranges remain within the verified compressed object. Each slice SHA and virtual whole SHA are checked using1MiB data/zero buffers, no output copy. Each plan<=original compressed length,totalhashwork<=4.5GB,segments<=256/plan. Proof returns only manifestref/opaque plan IDs/hashes/counts. It does not call failed data a successful old GET. Root's independently reviewed actual mapper and immutable remote manifest must exist before enabling this optional config field.

## Packaging and tests

```sh
python3 -B builder.py --output NEW_CANDIDATE.zip
```

Builder exclusively writes one deterministic ZIP, fixed1980timestamp/mode/name and sorted one-member content; it assembles twice and requires identical bytes. No dependencies installed or network accessed. Runtime-provided boto3/botocore versions are captured in actual proof; this package does not claim to vendor/pin AWS-managed SDK internals. Root must verify actual deployment/runtime and package readback independently.

Nine tiny tests passed with warnings treated as errors on both localPython3.14 (170e27/0.045s) and existingPython3.13.14 (4a8bfa/0.043s). They cover fake-S3 single-GET/proof publication, malformed/extra/duplicate/missing/link/truncated-gzip tar, archive truncation/SHA/ETag/postHEAD refusal, proof-write failure/sanitization, finite virtual prefix/sparse restoration and gap refusal, observed-version forwarding, own temp cleanup and untouched sentinel, deterministic ZIP byte equality and actual import from ZIP, invalid-request rejection before SDK. No real SDK or source/native validator. Tests use tiny synthetic index/archive identities patched only in isolated modules; they are not capacity, realAWS or original-body proofs.

## V2 namespace alignment (source-only)

V1 remains immutable. This separately versioned successor changes only the function-name namespace in handler identity validation, its synthetic fixture and this documentation to the final root-selected `harsh-lambda-granular-v3-r10-preserve-<ZIPsha12>`. No archive/index/restore/proof/budget behavior changes. Deterministic builder bytes are unchanged; its ZIP payload follows the source-byte change naturally. Final9tests passed with -Werror onPython3.13.14 and3.14 in8eb508 (0.039/0.042seconds). No intermediate shorter namespace was frozen in V2. The existing actual optional restoration manifest is root-uploaded separately; this source creates no actual job/configuration or remote proof.
