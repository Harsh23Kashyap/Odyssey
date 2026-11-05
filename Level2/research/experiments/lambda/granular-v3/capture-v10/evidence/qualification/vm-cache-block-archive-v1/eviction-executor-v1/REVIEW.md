Isolated executor only; no actual VM file has been evicted or dry-run hashed by this preparation. Final root manifest must be pinned via --manifest-sha256, status ROOT_APPROVED_EXACT_VM_CACHE_EVICTION and deletion_authorized true. It must pin canonical freeze/build, both remote proofs, exact retained failure paths, exact remotely covered cache paths and every file stat/SHA. The draft eviction-proposal-v3 is not accepted as authorization.

Required proof adapter semantics are explicit and currently pending actual root proof shape: archive status ALL_35_REMOTE_SOURCE_STREAMS_RECONSTRUCTED_AND_HASHED/full_get_verified/source_count35; metadata status METADATA_CODE_FULL_S3_READBACK_VERIFIED/full_get_verified. Root must review mapping to actual terminal proof fields, not rewrite a failed proof's status. Both full remote identities are SHA/bytes pinned.

Before any unlink: process guard, all files lstat/open-no-follow/fullSHA+stat/hardlink/source-exclusion/protected-path checks, second process guard, then durable STARTED and descriptor/path recheck. Each unlink has durable INTENT and DONE with directory fsync, before/after free bytes. No recursive operation; all directories retained. Failed archives v1/v2 are mandatory retained. Crash can leave INTENT without DONE; never infer deletion success from intention.

Default dry-run retains files and writes bounded receipts. Actual deletion additionally requires outer record_command STARTED receipt plus VM_CACHE_EVICTION_ACTION_ID=<actual currently STARTED recorder action id> (must have started.json statusSTARTED and no terminal.json); root must issue manifest and review executor before execution. No floor guarantee from APFS allocated extents: actualfree after is recorded and48GiB remains mandatory before Lambda.


Actual-schema successor: archive proof uses vm-cache-block-archive-full-s3-reconstruction-v1 / FULL_REMOTE_ARCHIVE_AND_ALL_35_ORIGINAL_STREAMS_VERIFIED, exact full_get SHA/bytes, source_inventory SHA and all35 reconstructed path/bytes/SHA rows. The decoded unique block stream is independently checked against first-seen inventory block order and hashes; its whole SHA then authorizes only matching scratch blobs. Root reviewed source coverage cannot be selfasserted with remote_covered_cache_paths.

Metadata proof is vm-cache-block-metadata-code-full-s3-readback-v1 / METADATA_CODE_FULL_S3_READBACK_VERIFIED / full_get_verified. Descriptor is now metadata-code-retention-v1/package-v2/descriptor-v1.json. Its proof/hash/member table must bind manifest, inventory, decoder and exact remote reconstruction proof. No status relabeling is accepted.

Root dry-run builder command from capture-v10:
python3 -B python/record_command.py --why "Fresh exact VM cache eviction candidate; no deletion" -- python3 -B evidence/qualification/vm-cache-block-archive-v1/eviction-executor-v1/build_manifest_dry_run.py --root . --metadata-proof evidence/qualification/vm-cache-block-archive-v1/metadata-code-retention-v1/package-v2/s3-full-readback-v1.json

Builder prints valid JSON DRAFT_NOT_APPROVED/deletion_authorized=false to recorder stdout. It hashes35 original files,4scratch and2terminated remote-readback files and verifies no liveQEMU/preserver. It never writes approval or deletes files. Root must review output before issuing separately pinned approvedmanifest.

--delete CLI now owns a real run_action and propagates that action directory id; recorded_guard checks matching liveSTARTED/no terminal before unlink. Run the CLI itself through record_command as required. All open file descriptors close after their exactunlink and before free-space receipts; no helddeleteddescriptor space underreport. Floor remains48GiB and is checked only as observed outcome, never presumed from st_blocks.
