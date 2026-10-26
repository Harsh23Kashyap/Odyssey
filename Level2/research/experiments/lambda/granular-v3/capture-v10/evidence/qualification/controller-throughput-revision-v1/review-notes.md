# Readiness cell cap amendment: prepared patch review

**Prepared only.** The patch is not applied to `python/`, `tests/`, config, or source-freeze bytes. No readiness dispatch, cloud request, or deployment was issued for this work.

## Consent record

The exact owner response was recorded as `evidence/receipts/approvals/readiness-cell-cap-amendment-2026-10-26.json` (SHA-256 `6c79d5c811f3c0e4350b773f67e23cdb3a2b42e14f66ee81e923f91a8f7a88bf`). The record quotes: **“Approve up to 2 extra attempts for each of these 3 cells”**, with source call `call_6cef5bff896c4a8f89feb1b2b313510d`, response index 0, date 2026-10-26. Recording action `4525a4de0b4445b7b06425af338c5ac8` succeeded and captured the config, prior approval, and readiness-ledger input hashes.

The validated amendment is limited to these lifetime caps:

| Cell | Charged before approval | Prior cap | Added | New cap |
|---|---:|---:|---:|---:|
| Q3 sf2, 10,240 MB, n1 | 4 | 4 (from existing Q3 approval) | 2 | 6 |
| Q6 sf2, 10,240 MB, n1 | 2 | 2 | 2 | 4 |
| Q1 sf5, 10,240 MB, n1 | 2 | 2 | 2 | 4 |

The 15,584 global ceiling and 181 shared-readiness ceiling stay fixed. Every prior dispatch remains charged. At receipt creation the ledger had 17 rows, with the above three cells at 4/2/2 completed attempts. The in-flight Q6 sf5/m10240/n2 attempt `e760a375-3e48-40f7-9dc1-39721a7613e4` is a different cell and was left untouched.

## Patch and source closure

`controller-throughput-amendment-v1.patch` (SHA-256 `3c446dd9163aefad6007e7967230c8f18018fd1a639d5e182f92549915990b0c`) changes only:

- `python/budget_policy.py`: keeps the existing Q3 approval/hash, validates the second receipt’s exact quote, call reference, three cell identities, old/new caps, fixed ceilings and no-refund flags, then returns `{Q3: 6, Q6: 4, Q1: 4}`. Without the second receipt, legacy Q3-only behavior remains. A present but malformed/tampered receipt fails closed.
- `python/archive.py`: adds the exact hash-pinned consent JSON to R10 `source_paths`, so the next source freeze captures its bytes. The current freeze is not changed by this preparation.
- `tests/test_cell_cap_amendment.py`: adds coverage for the three-cell map, unchanged limits, prior dispatch charges, tampering, wrong cells, changed ceilings, and source-freeze inclusion.

The current source freeze still matches the existing Python/test source hashes. `config/campaign.json`, SQL, Rust, vendor sources, and the current freeze are not part of this patch.

The existing Q3-only assertions in `test_exact_approval_enables_only_target_cell_at_four` and `test_campaign_configuration_attaches_only_validated_override` intentionally exercise the original Q3 receipt by itself; they remain valid for legacy-only input. A new configuration test asserts the three-cell map when both approvals are present. No other Q3 cap-map assertions were found in tests.

## Test evidence

`run_proposed_cell_cap_tests.py` applies the unified diff to a temporary copy of the current frozen files, verifies the resulting files exactly match the proposed tree, then runs the focused unittest module against that temporary tree. Final action `5b0a3838f7f2483ea7bc606104b9fb9c` succeeded: **17 tests passed**, patch applies cleanly, proposed outputs match, and frozen Python stayed unchanged. The test log is retained under that action. Earlier draft test attempts are preserved as action receipts; the successful final run includes all corrections.

Apply only after the pending Q6 sf5 attempt settles and root reviews this patch. Then refresh source identity/freeze and normal gates before any dispatch that depends on the updated caps.
