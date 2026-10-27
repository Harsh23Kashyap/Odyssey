# Discovery model promotion — staged, not installed

This package closes the handoff between the separately reviewed weighted offline analysis generation and the ordinary confirmation controller. It does not change model fitting, candidates A/B/C, nested cross-fitting, cell weights, alpha selection, thresholds or confirmation policy.

The active campaign/model/controller/gates were not edited. No real campaign model was fitted, copied or promoted, and no AWS calls occurred. Only synthetic cells were used in tests. `promotion.pending.json` deliberately fails before driver/data loading.

## Proposed installed interface

- Copy `model_promotion.py` to `python/model_promotion.py` only after review and a qualified source renewal.
- Apply `campaign.diff` to the ordinary campaign source. Its default legacy freeze route remains unchanged; explicit promotion requires both new options and is restricted to `freeze`.
- Invoke the ordinary command `python python/campaign.py freeze --model-promotion-manifest <root-reviewed-manifest> --model-promotion-sha <sha256>`.
- The ordinary campaign lock, prerequisites, durable action receipt and ordinary `mark_gate('freeze')` remain the issuer. There is no direct gate-writing override. An existing current freeze gate causes an explicit promotion request to fail, preventing silent reuse/replacement.

The helper checks the original analysis driver's exact pinned source bytes, reviewed analysis admission and current discovery/auxiliary prerequisites. It binds runtime/controller/config/data/model protocol, both main and auxiliary preinvoke catalogs, raw training ledgers, exports, sidecars/provenance, mapping, source freeze/build, gate records and terminal receipts. Its capture map must exactly equal the original analysis admission map. Source-closure and weight-policy hashes must explicitly match that admission, and the original analysis driver checks archived source/weight/wrapper/capture closure.

The generation must declare discovery/auxiliary only, have no confirmation/reserve access, and match the reviewed generation manifest, original model file SHA and internal model checksum. The unchanged active runtime validates the bundle. No arbitrary candidate or changed target boundary is accepted.

Before copying, the helper invokes the existing trusted `AnalysisGeneration.replay()` under its network-disabled discovery-only boundary. Replay regenerates discovery training/selection and requires exact original model and catalog bytes. Promotion itself does not choose or rewrite coefficients: it copies the exact original model bytes. All gates, identities, protected existence checks and model bytes are rechecked after replay. Existing canonical models are never overwritten. Interrupted/repeated replay remains fail-closed under the original analysis generation contract; this package adds no blind replay recovery.

Confirmation ledgers/predictions and reserve ledgers are checked for existence only across the current and configured related campaign roots. Their contents are never opened. Their presence blocks this initial promotion path. This is intentionally for the first frozen model before confirmation begins.

## Evidence and limits

Six focused tests passed action `3d6784bc7a7743fabf110c8a0ddbc06a`. They fit the reviewed weighted A/B/C pipeline on synthetic cells, use the real production `validate_bundle` and `receipt`, preserve exact model bytes, exercise candidate campaign dispatch, and issue/validate a real ordinary freeze gate in a disposable root. Mutating the canonical bytes invalidates that gate. Tests also reject pending review, stale gates, a rehashed invalid selected candidate, protected evidence existence without reading it, source/weight/plan drift, failed replay and post-replay discovery mutation.

The tests substitute a synthetic trusted analysis-generation object/replay result and synthetic prerequisite receipts. They do not claim a production generation replay or real data/provenance admission has executed. The separately reviewed analysis-generation tests cover that implementation's archive closure, offline replay and tampering semantics. A combined actual generation replay and promotion remains a future admission check once discovery exists. Initial failed test fixture receipt is retained: macOS temporary root aliases needed normalization; no production guard was relaxed.

## Root review and installation dependencies

1. Review helper, campaign delta, pending schema and this coverage limit independently.
2. Prepare an install-ready test path/source closure if the evidence tests are moved into the active suite; their synthetic generator currently reuses the reviewed analysis-generation test helper.
3. Extend the exact controller compatibility allowlist for the new helper/test paths as required; preserve historical source maps and original bytes.
4. Run ordinary local qualification, source freeze, strict identical-native reuse, canonical qualification and affected gate renewal for the installed controller revision. This package does not issue any of them.
5. Finish discovery/auxiliary measurements and platform gates, export the exact training closure, and review the actual analysis-generation admission. Include data and preinvoke catalog pins required here in that original admission map.
6. Fit/freeze/replay discovery only, then review a promotion manifest with actual generation/model/source/data/weight/plan/gate identities. Run the ordinary explicit freeze command once.
7. Inspect its ordinary freeze receipt and immutable model/provenance outputs before confirmation dispatch. Confirmation/reserve remain unopened during promotion.

The root review correction normalizes a relative promotion manifest against --root before returning artifact paths; the positive real-gate test runs from a different working directory using that relative manifest. Direct legacy Namespace freeze calls keep their previous default route when the new option is absent. Original pre-correction helper/candidate bytes are retained under history.
