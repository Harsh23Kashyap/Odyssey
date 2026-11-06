# Typed inert source-only route — prepared, not executed

This route installs already authorized implementation without approving two new Lambda attempts. Real cap activation still requires the unchanged extension's exact owner consent, separately pinned root review and activation documents. No first query, cap9, deployment or spending authorization is created.

## Distinct root decisions

The evidence-only issuer accepts status ROOT_REVIEWED_INERT_CONTROLLER_SOURCE_ONLY with authority_issuance_authorized true, cap_activation_authorized false, query_dispatch_authorized false and owner_consent null. It requires exact issuer/installer SHA pins, derivation ref, tested_source_summary ref and immutable test_files refs. Inputs are the actual combined-stage-v4 derivation and combined-v9-verified-result-v1. It preserves all original authority fields except status, exact patch tables and normalized self-pin. The original authority2b is never overwritten.

issue_inert_source_authority.py defaults to dry-run. --issue is a separate explicit root-reviewed local operation, not run during preparation. It writes only the new evidence authority and a new versioned13-file pinned stage/manifest; it does not install source. Status changes DRAFT_NOT_APPROVED→ROOT_APPROVED_NATIVE_READINESS_EPOCH_AUTHORITY and gate pin insertion are exact. Final pinned code must then receive final tests bound to that exact manifest before any installation.

The installer uses the same typed status with install_authorized true, the exact pinned manifest and installer hash, all13 exact_paths, the six named cap_source_paths, issued_authority ref and final baseline/model/cap test receipts. It does not accept an owner_approved Boolean or --ignoreapproval. Existing consent-required full mode remains available and unchanged in purpose. A source-only root decision has cap_activation_authorized/query_dispatch_authorized false and owner_consent null; this is not a fabricated user receipt.

## Inert checks

Under the existing campaign lock, before any install and after all atomic replacements, require cap root-review.json and activation.json absent, all40 effective caps identical to the original proposal map with Q3-sf2-m10240-n1 cap7, shared readiness231, global15584, campaign config SHA unchanged and every non-reserve ledger's exact bytes/SHA unchanged. Reserve contents, outcomes, counters and metadata are never inspected. Finite13 write destinations exclude all ledgers/reserve paths; no charge can be refunded by this operation. Failure remains a recorded failed action with original source CAS backups preserved.

## Offline preparation after source-only root approval

After reviewed issuance, final pinned tests and exact source installation, use canonical verify-local with the existing reviewed hosted-native evidence/review flags, then canonical freeze-source. The source-only helper does not substitute for those gates or invent a new native qualification.

install_exact_batch.py --offline-rekey-plan requires the typed source-only root decision plus offline_rekey_allowed true, exact installed after bytes, fresh current verify-local/freeze-source gates and the issued current gate authority pin. It reuses the existing read-only exact rekey_plan: preservedf834→fresh controller freeze, changing only source_freeze_sha256, previous_build_manifest_sha256 and controller_transition. All native/toolchain/package/profile fields remain identical. It returns a plan only, with publication/cap activation/query dispatch false. Publishing that plan remains the separately reviewed existing publisher route. No AWS session is needed for these local preparations.

No actual issuance, installation, source freeze, rekey, publication, deployment or query was run while preparing this route.
