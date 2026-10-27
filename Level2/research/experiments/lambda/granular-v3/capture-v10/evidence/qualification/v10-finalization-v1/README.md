# V10 final pin preparation recipe

This separate tool prepares reviewable artifacts after the actual worker recovery and auditor reconciliation succeed. It does not assume the final global/shared/session counters. It never calls AWS, writes ACKs or gates, deploys, dispatches a worker or changes active python/config/native sources.

The frozen pending V10 driver is d4d1d97eb048709e91fb4dbb73999bdb8ab080c2542f2b00d618dd86fdc30d0c. The narrow46→47 code/test diffs and identities are retained here. The exact original46 validator b82ad5… also remains in the actual zero-job collector archive.

## Prerequisites

- Existing worker777b21a0-ee55-475d-8f53-07f8cb675e5f has its one fully eligible OUTCOME; no worker rerun.
- Every analysis dispatch has an OUTCOME. Root's nonempty S3-only reconciler may produce original ROOT_RECONCILED_CLOSED_SUCCESS terminal evidence. The pending V10 validator accepts that exact original schema through existing validate_terminal_proofs and validate_nonreserve_session; it does not invent Lambda HTTP fields. Alternatively it accepts the original V2 AUTO_TERMINAL_SESSIONS_AUDITED report plus saved strict session proof.
- Exact two dispatchable readiness cells remain, with38 complete/accepted. All global/shared/local caps remain unchanged. Actual session/global/shared counts are derived, never guessed.
- Empty session proof is the actual0b0453ed23cf5ae1437de029aa076a9223144f12c337337c721ed378f433066b from session-response-recovery-v1/zero-job-9e642acd-v1/proof.json. It explicitly records original START absence and the new441-byte START evidence. Its code/bytes are preserved.
- No live ACK, pending worker/session or existing reserve ledger is allowed. The core count-only budget API is called only after reserve existence guards for the configured related roots.

## Prepare, inspect, apply

Use the pinned offline Python environment from capture-v10. Replace only the worker proof path/SHA with the actual machine-validated recovery output:

```text
python evidence/qualification/v10-finalization-v1/prepare_finalization.py prepare --root . --worker-proof <actual-original-worker-machine-proof.json> --worker-proof-sha <actual-sha256> --output evidence/qualification/v10-finalization-v1/prepared-final
```

Preparation validates the exact pending driver/source/build/qualification, actual settled counters/current-generation CellStates and all machine proofs. It writes a unique separate review directory containing pending-original.py, candidate-driver.py, driver.diff, original/candidate test bytes, test.diff, continuation-review.json and plan.json. It does not edit V10. Missing/pending evidence stops before preparation outputs. The prepared review status is a candidate for root's explicit inspection, not an instruction to dispatch.

Inspect the exact diffs and plan. Only three operational source assignments change: START and the continuation-review path/hash. The pending-counter unit test is adjusted to inject an explicit pending fixture after real counters are pinned; all other tests and guard semantics remain. Preserve the originals. Then root may apply:

```text
python evidence/qualification/v10-finalization-v1/prepare_finalization.py apply --root . --plan evidence/qualification/v10-finalization-v1/prepared-final/plan.json
```

Apply rechecks all prepared ledger/config/source/budget/proof hashes and candidate hashes, rejects any target other than the fixed V10 runner and its fixed pending-test file, and verifies that candidate source differs only by those three assignments. It writes only those two versioned evidence files and an apply receipt. It does not alter source-freeze/build/deploy/canonical/native or campaign gates. An interrupted two-file write can require manual recovery from the preserved originals; there is no blind retry or rollback of a partially written target.

After application, run the complete V10 offline suite, perform a narrow final pin review, and run the actual V10 --preflight. Root must then explicitly launch --apply for the final two cells. This helper never chains those actions.

## Validation

Three local helper tests passed128241442b6c46488f6e6f44bf14b1c9: exact AST assignment replacement, pending actual snapshot stopping before proof/output and preservation of pending source, and refusal to target active source or an out-of-scope plan. These tests do not claim a real finalization has occurred. The complete pending V10 suite47 passed4c8271c877f94fa79e9e7a616d756416. Actual finalization/apply/test/preflight receipts must be recorded separately when their prerequisites are satisfied.
