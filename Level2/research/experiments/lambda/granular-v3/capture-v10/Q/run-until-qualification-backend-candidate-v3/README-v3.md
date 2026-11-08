# Isolated controller source candidate v3

Status: `ISOLATED_SOURCE_CANDIDATE_NOT_INSTALLED_NOT_GATE_EVIDENCE`.

This candidate is based on the frozen `python/campaign.py` source and archived object, both 110,982 bytes with SHA-256 `3e65a33fa6f0d8795ae8c1909d1ae5764afbf10bd3c1061edb3b671f59a9ba7a`. It preserves the reviewed cumulative alias correction from v2 and adds a narrow explicit index for selected public Q artifacts in closure. See `campaign.diff`.

The close command requires `evidence/qualification/supplemental-archive-index-v1.json`, with schema `SUPPLEMENTAL_PUBLIC_Q_ARTIFACT_INDEX_V1`. Its exact sorted rows name only regular files below `Q/` with byte count and SHA-256. Paths with traversal, glob syntax, symlink components, directories, sealed-reserve component, duplicates, missing bytes, changed bytes, excessive entry count, or over 64 MiB total are rejected. The index is bounded to 1 MiB. Empty artifact lists are permitted for explicit fixtures; the production close index still needs reviewed coverage rows before a real close.

The fixed evidence/qualification directory captures the index bytes in the archive. The close command additionally includes only the exact Q files listed by the index. It binds the index SHA as a close action input and output and verifies that the emitted manifest contains the index and every declared artifact at the expected size/hash; it checks the selector and rows again after archive verification to detect changes during close. Existing evidence directory/action/source inclusion, remote-cache completeness, gates, pending-attempt checks, and integrity-only sealed-reserve gate behavior are retained. No automatic Q-wide traversal or reserve access was added.

The production regression tests are designed to stage into `tests/`:

- `production-tests/test_qualification_stress_alias.py` → `tests/test_qualification_stress_alias.py`
- `production-tests/test_supplemental_archive_index.py` → `tests/test_supplemental_archive_index.py`

Validation action `74764c5a5744401b85ff229dcda71dff` passed 15 staged tests using a temporary CAP-shaped tree and the immutable 3e65 baseline object. It exercised alias historical/current/invalid routing, complete qualification refs, direct platform dispatch identity, exact Q allowlist inclusion, unlisted-Q omission, missing/changed/traversal/glob/symlink/directory/duplicate rejection, close action input/output binding, and unchanged gate/reserve-skip/remote closure AST. The run used no live gates, external calls, worker dispatch, or reserve files. The exact test hashes and candidate hash are in `production-tests/validation.json`.

This is not installed or qualified. The separate platform-calibration index issue remains a blocker for future qualification. A reviewed source transition must stage these exact files, freeze the combined bytes and regenerate affected source-bound gates before use. v1/v2 candidates remain preserved.
