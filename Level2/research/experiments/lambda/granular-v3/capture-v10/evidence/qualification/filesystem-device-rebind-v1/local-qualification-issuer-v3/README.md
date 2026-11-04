# Local x86 qualification issuer v3, source only

This sibling issuer targets `evidence/qualification/telemetry-allocation-x86.json` and pins `evidence/qualification/filesystem-device-rebind-v1/current-local-candidate-v3/validate_candidate.py`. The candidate validator result interface and eight readiness categories remain the same as v1. The review schema and approved status are versioned as v3 so a v1 or v2 approval cannot authorize this issuer. The original issuer package is unchanged.

## Flow

1. Once a finalized v3 candidate is available, `--prepare-review` reruns the pinned validator and writes only a result plus a pending v3 review template in a new directory under this issuer namespace. It retains all source/build/package/layer/binary, evidence, memory identity, scope, and category checks.
2. Independent review must approve the exact v3 template as `APPROVED_V3`, binding the result, candidate, validator, issuer source, current source freeze/build/package/layer, binary roles, and canonical precondition.
3. `--issue` reacquires the nonblocking campaign lock, reruns validation, checks the approved hashes and exact fresh result, applies the existing production guards, archives the old canonical bytes, and atomically replaces the fixed receipt. A post-replacement guard rejection restores the exact prior canonical bytes and records rollback.

Main campaign admission remains false and cloud admission remains separate. This namespace has not prepared a real candidate or written the canonical receipt.

## CLI

Show options only:

    python3 -B evidence/qualification/filesystem-device-rebind-v1/local-qualification-issuer-v3/issuer.py --help

The default `--candidate` intentionally remains the old partial candidate and should refuse while pending. For a future reviewed candidate, pass its explicit final path:

    python3 -B python/record_command.py --why 'Prepare v3 local qualification review; no canonical write.' -- python3 -B evidence/qualification/filesystem-device-rebind-v1/local-qualification-issuer-v3/issuer.py --candidate <final-candidate-input.json> --prepare-review evidence/qualification/filesystem-device-rebind-v1/local-qualification-issuer-v3/review-run-001

The only canonical-writing operation remains `--issue`, after independent approval and root review. Do not edit this issuer after a review is prepared; changes require a new review.

## Local source tests

    python3 -B evidence/qualification/filesystem-device-rebind-v1/local-qualification-issuer-v3/test_issuer.py -v

The suite exercises refusal boundaries, review version separation, fixed validator path, temporary-root canonical history/rollback behavior, and CLI help. It does not issue a real qualification.
