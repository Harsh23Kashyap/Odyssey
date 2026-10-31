# Epoch canonical controller-context renewal

This is a staged successor to the V15-r2 ancestry-preserving preparer and issuer. It does not install source, mint a compatibility approval, perform AWS work or imply runtime qualification. Root alone executes actual issuance after reviewing the exact plan, proof, disposable validation and candidate.

## Fixed historical boundary

The canonical precondition is SHA-256 `6225f3dd3f9066a927682b08216e500b807de5c880a4aeb44b3004e2d88b769d`: 1,595 evidence rows and 40 accepted readiness IDs. The successor preserves the previous canonical issuance, root review, rebind, prior context and every original evidence row. It adds five immutable post-freeze input snapshots and one actual post-freeze proof. It cannot qualify a new binary or claim that the helper allocation failure is fixed.

The old archive auditor receipt and sidecar remain byte-identical. Their `controller_only_changed_paths` remains the legacy declared set. The new epoch source-contract validator exposes `effective_controller_only_changed_paths` and separate `calibration_epoch_source_contract` identities. This preparer binds the effective set and explicit new root review; it does not relabel the old approval.

## Exact root-reviewed plan

Pass a separately created JSON plan and its actual SHA-256 to every preparer command. The tool never creates or approves this plan.

Required fields:

| Field | Exact contract |
| --- | --- |
| `schema_version`, `status` | `1`, `ROOT_REVIEWED_EPOCH_CANONICAL_RENEWAL_PLAN` |
| `source_files` | Every installed subject as `{active_path,candidate_path,candidate_bytes,candidate_sha256}`. |
| `exact_subject_paths` | Exact unique active-path set, including the ten required epoch/contract subjects; optional extra reviewed Python/tests subjects must be explicitly listed. |
| `installation_actions` | Actual successful native ActionReceipt references `{path,bytes,sha256}`; no literal fabricated terminal. |
| `active_module_sha256` | Exact module-name to SHA map including campaign, controller, archive_auditor_session, archive, deployment_generation, platform_logs, calibration_epoch_admission and calibration_epoch_platform. |
| `tool_refs` | Exact `{path,bytes,sha256}` references for this package's `prepare_epoch_renewal.py`, `issue_epoch_qualification.py`, `renewal_contract.py`. |
| `expected_effective_delta_count` | Actual complete source-map delta count returned by the reviewed compatibility contract. |
| `expected_effective_delta_sha256` | SHA-256 of `(json.dumps(sorted_unique_delta, sort_keys=True, separators=(',',':')) + '\n').encode()`. |
| `source_contract_references` | Exact `contract_ref`, `review_pointer_ref`, `review_ref` objects returned by actual compatibility validation. |

The ten required subjects are archive/campaign/controller/platform_logs/archive_auditor_session, the epoch admission/platform modules, and the three JSON epoch binding/auditor contract/auditor review pointers. They are all under `python/`. No config/vendor/Cargo/native source exemption is introduced by this plan.

No future source-freeze, build-manifest or generation hash belongs in this source plan. Those identities are computed and snapshotted by the normal post-freeze proof. Plan references bind current installation and review artifacts, not a self-referential future generation.

## Root-owned order

Use capture-v10 as the working directory, the project's pinned Python environment and `python/record_command.py` for actual operations. The following are interfaces, not commands already executed.

1. Settle all attempts and auditor sessions. Keep campaign/control locks, source and gate history, original failed attempts and all charge/cap/unknown-resolution evidence. Do not inspect reserve contents.
2. Review and install the exact finite auditor source contract and its separate root review pointer. The candidate builder must recompute actual source deltas and unchanged native inputs. Populate the exact plan from actual installed subjects/actions and compatibility metadata; independently review and hash it.
3. Run normal `campaign.py verify-local`, `freeze-source`, and `build --reuse-identical-worker`. If additional source changes occur, renew affected checks. Neither this package nor an old successful gate substitutes for those checks.
4. Verify the exact installed source stage:

```text
python -B evidence/qualification/calibration-epoch-canonical-renewal-v1/prepare_epoch_renewal.py \
  --plan <reviewed-plan.json> --plan-sha256 <actual-plan-sha256> --verify-stage
```

5. Produce a new local proof using the existing bridge verifier, with the expanded exact subject map and active-module origin/hash checks:

```text
python -B evidence/qualification/calibration-epoch-canonical-renewal-v1/prepare_epoch_renewal.py \
  --plan <reviewed-plan.json> --plan-sha256 <actual-plan-sha256> \
  --verify-postfreeze <unchanged-compatibility-receipt.json> <new-proof.json> \
  evidence/qualification/telemetry-allocation-x86.json
```

6. Prepare a noncanonical candidate, preserving all ancestry and original rows:

```text
python -B evidence/qualification/calibration-epoch-canonical-renewal-v1/prepare_epoch_renewal.py \
  --plan <reviewed-plan.json> --plan-sha256 <actual-plan-sha256> \
  --prepare-candidate <new-proof.json> <new-candidate.json>
```

7. Inspect the actual candidate and run the real production allocation validators in a temporary root:

```text
python -B evidence/qualification/calibration-epoch-canonical-renewal-v1/issue_epoch_qualification.py \
  --candidate <new-candidate.json> --inspect
python -B evidence/qualification/calibration-epoch-canonical-renewal-v1/issue_epoch_qualification.py \
  --candidate <new-candidate.json> --validate-disposable
python -B evidence/qualification/calibration-epoch-canonical-renewal-v1/issue_epoch_qualification.py \
  --candidate <new-candidate.json> --write-review-template <pending-review.json>
```

The issuer obtains the exact plan reference from candidate preparation. It checks the plan, helper/preparer/issuer bytes, actual installed subjects, source-contract refs, old evidence prefix, readiness ledger and proof/snapshot/live identity joins. A review template is pending, not approval.

8. Root independently approves the actual candidate and exact review document, then explicitly issues:

```text
python -B evidence/qualification/calibration-epoch-canonical-renewal-v1/issue_epoch_qualification.py \
  --candidate <new-candidate.json> --issue <approved-review.json> \
  <actual-review-sha256> <fresh-issuance-directory>
```

Issuance acquires the native campaign lock, checks the current precondition again, saves immutable old canonical bytes, atomically replaces canonical, runs actual production allocation validation and restores the exact prior bytes on rejection. It issues no cloud or scientific capture gate. Root must inspect actual completion/rollback receipts.

9. Re-admit affected normal deploy/readiness/stress/platform/operator/input gates from their actual validators, retaining old runtime evidence under the exact original generation. Do not rerun budget-exhausted cells. Fresh calibration generation creation/equivalence/epoch issuance and current locked dispatch admission remain separate normal operations.

## Tests and limits

Seven tests passed under action `5b696535c708415696943a5d243f8698`. They read the actual 6225 canonical ancestry, check exact subject/tool and effective-versus-legacy delta contracts, reject changed proof bytes and pending/changed reviews, and exercise real temporary-filesystem rollback after an explicitly synthetic production-validator rejection. They do not claim that a new actual post-freeze candidate, canonical issuance or cloud operation has passed. The actual post-freeze and production disposable validation remain root execution steps.

No old source tool or qualification file is modified by this package. The model's separate 37-subject manifest is not used.
