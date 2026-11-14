# Native-test reuse integration route draft

Status: design only. No production Python/test file is edited by this candidate. The current `verify-local --reuse-identical-native-tests` route must not select the old `0bae2434…` evidence for this repair.

## Proposed governed route

1. Keep the existing `native_test_evidence_reuse.verify` legacy path byte-for-byte for all ordinary callers. Add one explicit branch for this exact auditor polling repair that calls a new, normal source module such as `python/current_native_parent_reuse.py`.
2. Have that module validate the immutable Q proof bundle `native-parent-refresh-v2/manifest.json` and its exact members, parent action `349fd275a3764179a0e30133a9b5712b`, bound freeze/build snapshots, the five current native artifact hashes, all four successful Cargo step transcripts, and the exact six current source deltas. Do not import or execute the Q-only builder as the production verifier.
3. Let the existing `campaign.verify_local` flow remain in place: it runs Python unittest discovery fresh, then calls the strict reuse verifier, then performs current schema/reference checks. The resulting status must clearly say native tests were reused from the successful parent and were not rerun in this action.
4. Add focused source tests for exact dispatch, invalid/partial source delta failing closed before reuse, exact bundle member coverage, symlink parent rejection, native mismatch rejection, and preservation of the legacy `0bae…` branch. Any tests/helpers added must themselves be exact, reviewed source changes.

## Exact scope constraints

The current audited runtime source delta is exactly these six paths, each hash-pinned in `manifest.json`:

- `python/archive_auditor_session.py`
- `tests/test_archive_auditor_session.py`
- `python/current_generation_archive_auditor_policy.json` (only `auditor_session_client.sha256` changed)
- `python/current_generation_archive_auditor.py` (only the two corresponding hash constants changed)
- `python/campaign.py` (only `CURRENT_AUDITOR_POLICY_SHA256` changed)
- `python/allocation_runtime_continuity.py` (only the exact three archived-view paths were appended; the old tuple entries and parent closure equality guard remain intact)

A production verifier plus its dispatcher/tests would be additional, separately reviewed rows; they are not in the v2 manifest. Build a new proof/manifest only after those source drafts are finalized and their exact source identity is known. Keep the compatibility rule case-specific. Do not add these paths to a general controller allowlist.

## Gate boundary

The v2 proof establishes reuse evidence for the parent native tests and unchanged native artifact bytes. It does not certify the new Python source as frozen, create a current freeze/build pair, qualify an AWS deployment, admit a campaign, or authorize a query. Those remain separate governed steps. In particular, a later replacement of canonical freeze/build files must not rewrite this proof: the immutable snapshots in the bundle are the parent pair used for this reuse decision.

## Verified v2 proof

- Manifest SHA-256: `7cb3862bcef1bff6023ca0d45b4597b2b277e5bc5a315c33fc33694eafc2eee0`
- Bundle: 21 members, 25,170,581 bytes; exact tree and hashes verified.
- Parent native tests: 490 passing test-result records across four successful Cargo steps, freshly executed in parent action `349fd…`, reused here only as evidence.
- Parent source archive audit: 46,027 content-addressed rows / 1,598,375,322 bytes.
- Current source audit: 46,027 rows / 1,598,386,407 bytes.
- Current native artifact files: all five present and matched to the pinned build manifest.
