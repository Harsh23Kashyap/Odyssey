# Current local-readiness candidate v2

The issuer creates only a noncanonical candidate for source
`10416f686b563c0949c298c57192d2b06e84308b6a083ed5cd2dffbe34b3a3b4` and build
`3dc2c2eebc693d8958c3e39d3572b540a74448ea7b3f1533efbf53da6fa5287d`. It binds
the current Q3/Q9 archive audit, protocol run003 audit and raw archive, full
local verification, root source/package reviews, and AL2023 pressure run012.
It preserves run012's local-only classification, the TLS request-line
`BrokenPipeError` diagnostic with its unknown socket cause, and the
`ARCHIVED_THIS_BATCH_ONLY` platform-event scope (`global_capture_complete` is
false). It makes no AWS, RSS, global-capture, full-64-MiB, or main-campaign claim.

Candidate issuance command, already used to prepare the reviewable candidate:

```sh
python3 evidence/qualification/platform-group-allocation-v1/checksum-requalification-v1/local-readiness-v2/prepare_local_readiness_candidate_v2.py \
  --freeze-sha256 10416f686b563c0949c298c57192d2b06e84308b6a083ed5cd2dffbe34b3a3b4 \
  --manifest-sha256 3dc2c2eebc693d8958c3e39d3572b540a74448ea7b3f1533efbf53da6fa5287d \
  --canonical-sha256 2b2261bb94cb8476c89b5c1a1f9f8b2cdaa0adac77c8fa25b5154845bbd1c1e9
```

Final candidate SHA-256: `dc5cf4c3ed2111243dfc4a04197146836c8f8280198c9958eb3cb9e7e9d6d225`.
The earlier noncanonical `local-readiness-candidate-v2.json` (`a57cdda...`) is
preserved as a superseded draft. `local-readiness-candidate-v2-final.json`
(`e855...`) is also preserved; candidate v3 includes every copied pressure-run
output reference in the top-level evidence list and marks the old
platform-fixture evidence historical.
The active canonical remains at SHA-256
`2b2261bb94cb8476c89b5c1a1f9f8b2cdaa0adac77c8fa25b5154845bbd1c1e9`.

## Promotion command prepared for root review

Do not run until root has reviewed the exact candidate, this promoter script,
all bound evidence, and the still-current canonical precondition. The promoter
preserves canonical bytes in hash history, atomically replaces the receipt only
after the explicit review flag, validates through the live campaign gate, and
restores the exact original bytes if that gate rejects the replacement.

```sh
python3 evidence/qualification/platform-group-allocation-v1/checksum-requalification-v1/local-readiness-v2/promote_local_readiness_v2.py \
  --candidate-sha256 dc5cf4c3ed2111243dfc4a04197146836c8f8280198c9958eb3cb9e7e9d6d225 \
  --canonical-sha256 2b2261bb94cb8476c89b5c1a1f9f8b2cdaa0adac77c8fa25b5154845bbd1c1e9 \
  --root-review
```

Read-only promoter preflight for the same candidate and canonical hashes:

```sh
python3 evidence/qualification/platform-group-allocation-v1/checksum-requalification-v1/local-readiness-v2/promote_local_readiness_v2.py \
  --candidate-sha256 dc5cf4c3ed2111243dfc4a04197146836c8f8280198c9958eb3cb9e7e9d6d225 \
  --canonical-sha256 2b2261bb94cb8476c89b5c1a1f9f8b2cdaa0adac77c8fa25b5154845bbd1c1e9 \
  --preflight-only
```

Candidate issuance is noncanonical. Main campaign admission remains false.
