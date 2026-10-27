# Controller-context qualification renewal V12

**Issued checkpoint:** local canonical `47bdd9fda9adc15eef1ad3aa88e24603edc1f37d99cea976b21016016801041d` was issued after root review and both production validators, preserving prior canonical `05d510...` in history. Source freeze `84787cca...`, build `ed5a9284...` and corrected sidecar `a1d39c41...` are verified. The instructions below describe the preserved preparation sequence; they are not a request to repeat issuance. No fresh runtime qualification, main-campaign admission or AWS invocation was claimed.

This is an evidence-only renewal recipe for the completed local rotation source copy. It does not modify the canonical qualification, active sidecar, source freeze, build manifest, campaign ledgers, deployment, or AWS state. It does not read reserve data.

## Bound baseline

The current canonical qualification is `05d51069f0fc79113a3f14bdc41b7115af14ea1cbb4ad2dfbb50728c1ffbfe51` with 1,571 evidence rows and an already-issued V11 controller-context rebind. The V11 compatibility receipt is `eef2a087cac68c7f39a42c78c668653655b87ada333eae6403562e40742791b8`; the V11 bridge proof is `00d2ff7370e3d737b3d6d695cb58bf217e622ff862922dac6c12f9d3ff5eafe2`. V12 preserves all of those rows and the full prior rebind object/proof in the next candidate's previous-context chain.

The reviewed local promotion copies exactly five files. Its new compatibility delta is only `tests/test_session_rotation.py`; the Python client/controller paths were already part of the V11 controller-only delta. Promotion final audit `promotion-final-audit-v1.json` confirms the five copied hashes and that freeze, build, canonical qualification, sidecar, source pins, and ledgers stayed at their pre-copy hashes. The prior failed promotion command remains preserved with its failure reason.

The compatibility candidate preparer derives accepted readiness IDs from the readiness ledger and the pinned previous generation index. It observed 25 eligible IDs, preserving all 18 V11 IDs. It checks source-map parity for worker inputs, requires the exact V11 delta plus the new test path, and validates the receipt/sidecar acyclic binding. A first candidate is preserved under `compatibility-v12/`; review found that its `previous_worker_identity` omitted the previous freeze/build pins. It was never installed. The corrected successor under `compatibility-v12-r2/` restores both pins and validates using the exact `previous_worker_identity` and `current_worker_identity` objects stored in the sidecar:

- Receipt: `compatibility-v12-r2/compatibility-receipt.json`, SHA-256 `5789cf96281a7db1afb99f1cb23088350d0b92b8fb464ffb4d1575ff5b504fdf`.
- Sidecar candidate: `compatibility-v12-r2/archive_auditor_binding.json.candidate`, SHA-256 `a1d39c4182afa05316fa997b8c0feab20b5672ba1d46a3567cd2e1d332f5d637`.
- Preparation manifest: `compatibility-v12-r2/preparation-manifest.json`.
- Regression: `test_compatibility_candidate.py` passes the exact candidate sidecar identities to the production `validate_worker_compatibility` function and asserts the old-generation source/build pins are present.

Focused regression command:

```sh
python3 evidence/qualification/partial-audit-continuation-v1/qualification-issuer-v12/test_compatibility_candidate.py
```

The active sidecar still points at V11. Root must review the two candidate hashes before copying the candidate sidecar into the active path. After that, run the normal repository `verify-local`, `freeze-source`, and strict build gates. Require source freeze/build consistency and byte-identical worker package, bootstrap, helper, telemetry layer, and launcher against the previous generation. Do not deploy or run readiness/query work as part of this renewal.

## Bridge proof and candidate preparation

`prepare_renewal.py` invokes the existing V11 `promotion_rebind_recipe.py` bridge verifier while replacing only its stage-byte map with the exact V12 promotion-plan inputs. It still runs V11 baseline source-pin checks and the actual controller generation resolver. It requires the new compatibility receipt, frozen sidecar, current freeze/build, previous generation index, and the readiness cohort to agree. The proof is an external evidence artifact and makes no AWS calls.

After the gates pass, use a fresh proof path and candidate path:

```sh
python3 evidence/qualification/partial-audit-continuation-v1/qualification-issuer-v12/prepare_renewal.py --verify-stage
python3 evidence/qualification/partial-audit-continuation-v1/qualification-issuer-v12/prepare_renewal.py --verify-postfreeze evidence/qualification/partial-audit-continuation-v1/qualification-issuer-v12/compatibility-v12-r2/compatibility-receipt.json evidence/qualification/in-region-archive-auditor-v1/controller-stage/root-promotion-v12/postfreeze-bridge-proof.json evidence/qualification/telemetry-allocation-x86.json
python3 evidence/qualification/partial-audit-continuation-v1/qualification-issuer-v12/prepare_renewal.py --prepare-candidate evidence/qualification/in-region-archive-auditor-v1/controller-stage/root-promotion-v12/postfreeze-bridge-proof.json evidence/qualification/partial-audit-continuation-v1/qualification-issuer-v12/canonical-qualification-candidate-v1.json
```

The candidate preparer is limited to a noncanonical candidate and a content-addressed snapshot of the current canonical bytes. It requires the canonical SHA above, the V11 proof hash, the 25-ID set, previous 18 IDs as a subset, unchanged native runtime identities, the current sidecar/freeze/build, and all five immutable proof snapshots. It preserves the 1,571 evidence rows byte-for-byte and adds six rows for the new receipt, sidecar, freeze, build, previous-generation index, and bridge proof. The prior rebind object is retained verbatim under `controller_context_rebind.previous_context_rebind` and in `prior_canonical_context`.

## Issuance boundary

The V11 issuer cannot issue this candidate: it is hard-pinned to the prior canonical SHA, 18 seeds, and V11 freeze/build/proof. A separate V12 issuer and candidate-specific review must bind the final candidate SHA, current precondition SHA, proof/receipt/sidecar/freeze/build hashes, evidence counts, and issuer SHA. Before any canonical write, that issuer must validate every evidence path/hash and preserve all existing rows and the previous rebind chain; it must also run the actual `campaign.require_telemetry_allocation_qualification` validator in a disposable view. Canonical replacement remains a separate root-reviewed operation with an immutable history snapshot and exact rollback if validation fails. No fresh runtime qualification or main-campaign admission is claimed.

No V12 compatibility candidates or post-freeze proof are canonical issuance approval. No deployment, query, AWS call, or reserve access is part of these preparation steps.

## V12 hash-bound issuer template

`issue_local_qualification_v12.py` is a separate, evidence-stage issuer. It is pinned into the candidate by both `review_script_sha256` and `preparation.issuer_sha256`. It validates the candidate against the currently issued canonical receipt, requires all prior evidence rows to remain byte-identical, verifies the six new proof-bound rows, and checks the full V11 rebind ancestry including the previous-context chain and content-addressed canonical history.

After the local gate chain has completed and a V12 candidate exists, the intended review flow is:

```sh
python3 evidence/qualification/partial-audit-continuation-v1/qualification-issuer-v12/issue_local_qualification_v12.py --candidate evidence/qualification/partial-audit-continuation-v1/qualification-issuer-v12/canonical-qualification-candidate-v1.json --inspect
python3 evidence/qualification/partial-audit-continuation-v1/qualification-issuer-v12/issue_local_qualification_v12.py --candidate evidence/qualification/partial-audit-continuation-v1/qualification-issuer-v12/canonical-qualification-candidate-v1.json --validate-disposable
```

`--write-review-template <new-path>` first performs the same validation in an isolated temporary root and then writes a `PENDING_ROOT_REVIEW` receipt bound to the candidate, issuer, current freeze/build/sidecar/compatibility/proof, evidence counts, and disposable validation. A reviewer must explicitly fill the reviewer identity and change status to `APPROVED`; any other field change invalidates the review. The issuer reruns validation and disposable checks before any canonical write. The issue operation is intentionally not run as part of this preparation. On validator failure it restores exact previous canonical bytes from the immutable history snapshot. Issuance remains local qualification only; it makes no AWS call and does not claim fresh runtime qualification or main-campaign admission.

Focused issuer tests:

```sh
python3 evidence/qualification/partial-audit-continuation-v1/qualification-issuer-v12/test_issue_local_qualification_v12.py
```

The issuer template has only been syntax-checked and its three focused safety tests pass. It has not been run against a post-freeze V12 candidate because the root-owned gate chain is still in progress. No review template has been issued and canonical qualification has not been changed by this V12 work.

## Post-freeze candidate validation result

The root-owned freeze/build gates passed with source freeze `84787cca4056e4dccb2a25575f8791582cb96430a7452d2d87bcb47e137bb64d` and build manifest `ed5a9284320e5822aa29f255439d72bf548b30a8d907e4da42df51fa594f09a3`. The candidate generated after the issuer code stabilized is `qualification-candidate-v12-r2.json`, SHA-256 `db9502c140b82a6a0d00bcad8e9c02dda0ed0a5e77c00e837b09539725139ce4`. Issuer inspection verified 1,571 prior evidence rows plus six proof-linked additions, the 25 accepted readiness IDs including the previous 18, current freeze/build/sidecar/proof bindings, and preserved V11 context/history. The disposable validation passed both production allocation validators in an isolated temporary root. Review template `review-template-v12-r2.json` SHA-256 `d1511d230e91e2af08faa6a0b4b11a7ec90bef122451c0d9cb68d30bd42ac473` remains `PENDING_ROOT_REVIEW`; no canonical issuance was performed.
