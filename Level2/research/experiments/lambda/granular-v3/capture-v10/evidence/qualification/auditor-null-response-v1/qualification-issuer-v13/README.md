# V13 local controller-context renewal tools

Status: evidence-only tools prepared and tested. This package has **not** prepared an actual candidate, performed actual disposable validation, or issued canonical qualification. No AWS operation or reserve-observation access was performed by this package's tests. Root owns every subsequent operation.

The tools are separate from the historical V12 package and pin its actual canonical SHA-256 `47bdd9fda9adc15eef1ad3aa88e24603edc1f37d99cea976b21016016801041d`, 1,577 prior evidence rows, prior bridge proof `53adcc3b817f11f964056a44109a9bf14259dacd62587a9357b0de695bfba2e2`, 25 prior accepted IDs, and exact V13-v2 promotion plan `a3a6c7023253192ec140d8c889af88c3713f13fa3891a75495e1014e1aa09f76`. The renewal requires exactly 26 accepted readiness IDs, all eight positive qualification flags with an empty error list, and retention of every prior accepted ID. It is a local controller-context renewal, not new runtime qualification or main-campaign admission.

## What each operation does

- `prepare_renewal_v13.py --verify-stage` verifies reviewed candidate/promoted bytes, the production stage-pin/diff checks, and that the installed sidecar exactly equals its reviewed receipt-sibling candidate.
- `--verify-postfreeze RECEIPT OUTPUT QUALIFICATION` delegates to the existing production postfreeze bridge verifier after replacing only its reviewed-stage mapping with the V13 candidates. It requires current verify-local/freeze/build gates, actual frozen source and native identity, the installed acyclic sidecar/receipt binding, original deployed generation and current readiness cohort. It snapshots the receipt, sidecar, freeze, build and old-generation index into immutable evidence bytes beside the new proof. It does not call AWS.
- `--prepare-candidate PROOF OUTPUT` verifies actual current metadata/proof/ledger bindings and hard native identities, preserves all 1,577 existing evidence-row objects, snapshots the old canonical bytes under a content-addressed history filename if absent, and appends the five immutable input snapshots plus proof as six new rows. The expected total is 1,583. It preserves the prior issuance/review/context chain and binds exact preparer and issuer source hashes. It writes a noncanonical candidate only.
- `issue_local_qualification_v13.py --candidate C --inspect` rechecks candidate/preparer/issuer hashes, the original canonical precondition, exact ancestry/evidence-row prefix, current source/build/sidecar and compatibility bindings, proof/ledger identities and the 26 accepted IDs.
- `--validate-disposable` copies the minimal required artifacts into an isolated root and runs the actual `campaign.telemetry_resource_contract` and `campaign.require_telemetry_allocation_qualification` validators there.
- `--write-review-template PATH` performs that disposable validation and writes a hash-bound `PENDING_ROOT_REVIEW` template. Root independently reviews the exact hashes/scope and may create an `APPROVED` receipt with an honest reviewer identity.
- `--issue REVIEW REVIEW_SHA256 NEW_ACTION_DIR` is the **only canonical-write operation**. It requires the campaign lock, revalidates every precondition and the exact approved review, preserves exact old bytes in immutable history, atomically installs the candidate with canonical issuance metadata, and runs both production validators on the real root. A rejection restores the exact original bytes and writes a rollback receipt. It never invokes Lambda or reads reserve observations.

Do not edit the preparer or issuer after candidate preparation. Their source hashes are embedded in the candidate. A later edit requires a fresh candidate and review. Do not relabel old runtime evidence or reuse stale verify-local gates.

## Root-owned command sequence

Use the project's pinned Python/NumPy/boto3 environment and command recorder. These are commands to execute after review, not claims they have run:

```text
python prepare_renewal_v13.py --verify-stage
python prepare_renewal_v13.py --verify-postfreeze <actual-v13-receipt> <fresh-postfreeze-proof-v13.json> evidence/qualification/telemetry-allocation-x86.json
python prepare_renewal_v13.py --prepare-candidate <actual-postfreeze-proof-v13.json> <fresh-qualification-candidate-v13.json>
python issue_local_qualification_v13.py --candidate <candidate> --inspect
python issue_local_qualification_v13.py --candidate <candidate> --validate-disposable
python issue_local_qualification_v13.py --candidate <candidate> --write-review-template <fresh-pending-review.json>
# Root reviews exact candidate, proof and disposable result before approving.
python issue_local_qualification_v13.py --candidate <candidate> --issue <approved-review.json> <exact-review-sha256> <fresh-issuance-directory>
```

From the capture root, prefix script names with this package's relative directory. A failed/stale precondition must be corrected with new evidence, never bypassed. Stage-pin/diff-history repairs belong to the separate V13 metadata package; this package does not repair those pins automatically.

## Validation actually performed

Final action `909ebeb699c64d119ad755804559fbcc` passed five tests: pending/hash-bound 26-ID review generation, safe-path rejection, changed/unapproved review rejection, actual V12 ancestry/25-ID/1,577-row inspection, and an isolated synthetic production-validator rejection proving exact canonical rollback/history preservation. The initial action `fbba3f97cbdb4945a86f409a47011080` failed only the synthetic rollback fixture because macOS `/var` resolved through `/private/var`; the fixture root was made canonical with `.resolve()`. The original test is preserved in `originals/`; corrected action `e14cfabbcec84a278597fd9671a96db9` and final action passed.

These tests do not prove that a real V13 candidate passes the production validators. That remains a required root operation once the actual proof exists. `source-manifest.json` records exact tool/test bytes. The five tests write only temporary synthetic canonical files; the active canonical and its history were untouched.
