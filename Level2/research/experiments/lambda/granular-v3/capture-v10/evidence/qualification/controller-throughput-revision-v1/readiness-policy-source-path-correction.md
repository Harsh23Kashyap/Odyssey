# Readiness approval source path correction

The cap policy snapshot has moved from an evidence receipt path to a Python source path so the controller-only revision preserves the existing worker-input set required by strict identical-worker reuse.

- Canonical owner-approved receipt remains `evidence/receipts/approvals/readiness-cell-cap-amendment-2026-10-26.json`, SHA-256 `6c79d5c811f3c0e4350b773f67e23cdb3a2b42e14f66ee81e923f91a8f7a88bf`.
- Staged source copy is `proposed/python/readiness_cell_cap_amendment.json`, byte-identical to that canonical receipt and with the same SHA-256.
- Staged `budget_policy.py` reads `python/readiness_cell_cap_amendment.json`; its expected hash constant remains the canonical receipt SHA.
- Staged `archive.source_paths` explicitly validates and includes the Python policy copy. It does not add the evidence receipt itself to the source list.
- The existing `campaign.requires_worker_rebuild` rule is unchanged. The new Python path is excluded from worker-rebuild inputs by the existing Python-source rule; the evidence path would be worker input if added, and the regression test confirms it is not source-listed.

Staged paths and hashes at review:

- `proposed/python/budget_policy.py`: `0b7a789120623e6b3b7673ed4a7bb0a4a2d8374af898df6d591261957bcd0e54`
- `proposed/python/archive.py`: `9aba9ab42299ff3bcdf19af7ee779e461caba8fc9666fc9a6bbe43234394a02f`
- `proposed/tests/test_cell_cap_amendment.py`: `ddcb67410912d5785f9bc260eb881b2cd612173283fc55624a7a0b0d4209f26b`
- `proposed/python/readiness_cell_cap_amendment.json`: `6c79d5c811f3c0e4350b773f67e23cdb3a2b42e14f66ee81e923f91a8f7a88bf`

Validation: the focused cap-amendment suite passed all 17 tests against the staged policy/archive and model-source-pin campaign modules. The tests compare the staged policy bytes to the canonical receipt, verify inclusion of only the Python copy in the source list, verify the unchanged classification rule for both paths, exercise source-freeze capture, and reject subsequent mutation. No active source, freeze, build, campaign ledger, or deployed worker was changed by this correction.
