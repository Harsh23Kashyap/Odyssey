# Independent source review: original model-proof recovery V2

Status: **bounded source GO for separately reviewed exact plan/root approval; native real-SDK recovery remains UNRUN.** Read-only review. No SDK, campaign lock, heldout/reserve read, actual recovery, or frozen producer edit.

## Integrity and test evidence

The candidate inventory ref requested by the review has SHA256 `d052475d2d8f203088443a46ee24ef2920f2f75e62e63f984a66a5750c04a691`. All four declared files (README.md, recover.py, test-source-dependencies.json, test_recover.py) matched inventoried sizes and SHA256. The two adapter dependencies in test-source-dependencies.json also match current issuer.py/automatic.py sizes and hashes. Native root action `fa17079daacf411194df43e40994b676` is SUCCEEDED, exit 0; its logged command ran 11 tests under `python3 -B -Werror`, all passed. The action explicitly describes a synthetic resolver integration, no SDK or actual recovery.

## V2 delta review

`revised_inventory()` maps requested identities by bucket/key/version, rejects duplicate/missing/foreign proofs, and requires each proof status, byte count, SHA, role, attempt ID, and local ref to agree with the selected request. It re-reads each promoted local ref against its declared size/hash. It only replaces `local_ref` on selected rows; unselected JSON row values are retained. It requires the proof key set, selected recovery key set, and replaced inventory key set to be identical before emitting an updated inventory. On success, the transaction writes `UPDATED_ORIGINAL_INVENTORY.json`, provenance tying old inventory/recovery/new inventory refs, and terminal metadata pointing to that updated inventory. Existing terminal resolver inputs are not silently mutated; the next binding must use the new exact inventory ref.

Compatibility is source-tested against the unchanged `confirmation-admission-issuer-candidate-v2/automatic.py` `Objects` resolver: the fixture uses the updated inventory, resolves the selected object, and reads the recovered body. A fixture also checks an unselected missing row stays unchanged. Current dependency source hashes match their test pins.

The original source checks remain: exact version/bucket/key/SHA/length, campaign prefix and role/attempt constraints, bounded inventory/bytes/free-space, single streamed GET with no retry, full body hash verification, fsynced exclusive staging and no-overwrite promotion, and preservation of prior inventory/source files. The V2 change addresses the V1 gap where recovered bodies had no updated inventory ref for resolver consumption.

## Limits

This review and the 11 passing tests do not establish a real plan/root approval, remote availability, production filesystem behavior, full capture closure, or actual SDK/native action success. The confirmation resolver integration is synthetic (fixture bytes and fake S3); the real SDK/native recovery branch remains unrun. The new inventory does not itself authorize confirmation admission, analysis, query execution, or reclaim. No real execution is authorized by this report.
