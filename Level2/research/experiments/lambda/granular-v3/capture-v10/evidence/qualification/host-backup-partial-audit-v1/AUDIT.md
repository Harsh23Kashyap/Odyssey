# Main host compiler gzip backup partial failure audit

Read-only metadata/proof audit. Captured 2026-11-01 UTC. No SDK, lease, source compiler body, deletion, or recovery action was used.

## Observed transaction state

- Native action `38ca657f7112491593afa7d4948e2d67` has terminal status `FAILED`, `AttributeError: 'NoneType' object has no attribute 'get'`, and null exit_code. Its recorded outputs field is absent (not evidence of no outputs); recorded inputs are the gzip tool and exact outer plan refs below. Do not treat this action as success. Its terminal error may mask the underlying transport error.
- Transaction has 928 `DONE` and 928 `SPOOL_REMOVED` receipts, contiguous zero-based indices 0–927. Each pair's proof identities match its corresponding source-plan row (path, original byte count/SHA); encoded byte count/SHA match the receipt encoding fields; the spool-removed hash matches the verified encoded SHA. 0 mismatches across 928.
- Next item is `928.STARTED.json` (not 929), with no 928 `DONE` or `SPOOL_REMOVED`. No `929.STARTED.json` and no transaction `TERMINAL.json` exist. `FAILED.json` records `PRESERVE_FAILED_KEEP_CURRENT_SPOOL_AND_ALL_ORIGINALS_NO_RETRY`, error type `AttributeError`.
- Retained `928.gz`: 443,974 bytes; SHA256 `795232a014004646f41009a0a678371b7c364b080bfbb8aeb52069d90fbe905f`. This is only a local metadata/hash observation; without a matching DONE proof it is not accepted as a complete or remotely verified object.
- Frozen source plan declares 1,643 rows. This bounded audit did not inspect originals. The failure record is preserve-only and has no original-delete authority; no claim of archive completion or source deletion is made.

## Native input joins

Outer plan `evidence/qualification/compiler-cache-gzip-s3-preservation-candidate-v3/actual-outer-plan.json` binds source plan `evidence/qualification/compiler-cache-s3-actual-plan-v2/plan.json` and tool `.../gzip_cache.py` by exact size/SHA refs. Current measured size/SHA matched all three refs. The failed native terminal's two recorded inputs matched tool and outer-plan SHA refs. Outer plan explicitly says `not_preservation_or_reclaim_authority: true`; source plan says `ACTUAL_READ_ONLY_COMPILER_CACHE_S3_PRESERVATION_PLAN_NOT_UPLOAD_OR_RECLAIM_APPROVAL` and `not_reclaim_authority: true`.

## Safe continuation requirements

Treat object 928 as unresolved and its spool as retained diagnostic data. Do not retry/resume based on this audit or infer PUT/GET success from the spool. Preserve the failed action, all existing receipts, and source files unchanged. Before any future attempt, require a fresh independent review of the actual transport failure and a newly authorized execution decision under the applicable root/native-action gates; bind exact current inputs and ensure the operation cannot overwrite prior evidence or originals. A new action/transaction namespace should be used if authorized; never rewrite this failed transaction's evidence. Reconcile all 1,643 source identities and explicit remote proofs before any separate reclaim decision. This report itself grants no approval.
