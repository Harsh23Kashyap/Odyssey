# Local x86 qualification issuer, source only

This isolated issuer targets `evidence/qualification/telemetry-allocation-x86.json`. It does not issue a receipt while the candidate is pending. Cloud admission and main campaign admission remain explicitly false.

## Two phase flow

1. After the current candidate validator reports `READY_FOR_INDEPENDENT_REVIEW_NOT_ISSUED`, run `--prepare-review NEW_DIR`. This reruns the real validator against the supplied candidate, requires all eight local categories, checks source/build/package/layer identity, and writes only a validation result and a `PENDING_ROOT_REVIEW` template in a new issuer namespace directory.
2. A root reviewer independently checks those exact bytes, fills the review template with `status=APPROVED` and a nonempty reviewer identity, and pins the candidate, result, validator, issuer source, source freeze, build manifest, package, layer, and old canonical receipt hashes. Only then may the root run `--issue RESULT REVIEW REVIEW_SHA256 NEW_ACTION_DIR` through `python/record_command.py`.

The issue path reacquires the campaign lock, reruns the candidate validator, rechecks every reviewed hash, requires the reviewed validation result to equal the fresh result, builds the receipt from the validated identity and direct evidence references, and validates the proposed receipt in a disposable root with the existing production contract validators. It then preserves the exact stale canonical bytes under `evidence/qualification/history/`, atomically replaces the fixed canonical path, and reruns both production guards on the real capture root. Validator rejection restores the exact old bytes and writes a rollback receipt. No AWS or Lambda call is made.

The issuer does not run `--prepare-review` or `--issue` merely because a local candidate exists. The current candidate remains partial until archive_identity is complete and independently reviewed. A pending candidate is refused before any canonical or history write.

## Commands

Show CLI options without issuing anything:

    python3 -B evidence/qualification/repaired-instrument-linux-admission-v1/local-qualification-issuer-v1/issuer.py --help

After all eight categories validate, prepare a review package with a new directory and final candidate path:

    python3 -B python/record_command.py --why 'Prepare hash-bound independent review for validated local x86 qualification; no canonical write.' -- python3 -B evidence/qualification/repaired-instrument-linux-admission-v1/local-qualification-issuer-v1/issuer.py --candidate <final-candidate-input.json> --prepare-review evidence/qualification/repaired-instrument-linux-admission-v1/local-qualification-issuer-v1/review-run-001

After independent approval, the only canonical write command is:

    python3 -B python/record_command.py --why 'Issue independently reviewed local x86 qualification receipt; no deployment or campaign admission.' -- python3 -B evidence/qualification/repaired-instrument-linux-admission-v1/local-qualification-issuer-v1/issuer.py --candidate <final-candidate-input.json> --issue evidence/qualification/repaired-instrument-linux-admission-v1/local-qualification-issuer-v1/review-run-001/candidate-validation-result.json evidence/qualification/repaired-instrument-linux-admission-v1/local-qualification-issuer-v1/review-run-001/approved-review.json <approved-review-sha256> evidence/qualification/repaired-instrument-linux-admission-v1/local-qualification-issuer-v1/issuance-run-001

Do not edit the issuer after root review is prepared. A source change requires a new review template and independent approval. The local qualification receipt does not admit or deploy the main campaign.

## Current partial-candidate refusal and source review

The actual candidate-input-partial-v2.json was passed to --prepare-review under recorded action 0119fe2e43e14e648a8ff90a8549f367. The issuer returned REFUSED with CANDIDATE_NOT_REVIEW_READY:PENDING_EVIDENCE_OR_VALIDATION (exit 2). The requested actual-pending-check-v1 directory was not created. No --issue invocation occurred and the canonical receipt was not written.

The source review confirms the issuer reruns the candidate validator, requires all eight category results, pins the current source/build/package/layer and executable hashes, verifies every candidate evidence reference, checks the fixed allocation contract and scope, and runs the production telemetry contract guards both in a disposable root before replacement and on the capture root after replacement. The issue path requires a hash-bound approved review while holding the same nonblocking campaign lock used by campaign.py; the post-replacement guard has a rollback path that restores exact prior canonical bytes. Tests exercise precheck refusal, successful history preservation, and post-replacement rollback using temporary roots and mocked validation dependencies. They do not issue or qualify the real capture root.

Source review digest pins and test action are recorded in source-review-v1.json. The approved review template binds the issuer source SHA as well as the validator SHA, so a code change invalidates approval. The review is not an independent root approval and does not issue qualification.

