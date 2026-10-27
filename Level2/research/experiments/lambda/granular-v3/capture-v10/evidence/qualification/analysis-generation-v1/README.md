# Versioned discovery-only analysis generation V1

Status: pending analysis artifact, **no campaign dataset loaded and no actual campaign model fitted**. Active python/models.py, controller/runtime/config/build and campaign gates remain unchanged. No AWS/ACK/dispatch operation is part of this package. Admission stays PENDING_ROOT_REVIEW and refuses before source/trainer imports or benchmark-data access.

## What is implemented

The source/ tree archives the staged cell-balanced weighted trainer plus exact support/config bytes. source-closure.json pins every source file and the original staged trainer. trainer-root-adapter.diff changes only freeze metadata plumbing: explicit analysis_source_root and deterministic created_utc replace __file__-relative root and wall-clock timestamp. Ridge fitting, node weighting, five-fold/nested alpha searches, operator crossfit, auxiliary exclusions, candidate selection and inference arrays are reused.

analysis_driver.py separately binds capture_root and analysis_source_root; equal roots are refused. The original capture runtime and controller SHA, source-freeze/build, input/sidecar hashes, weighting policy, folds, auxiliary exclusions and candidate selections are recorded in analysis_generation metadata before recomputing the schema3 model hash. Weighted coefficients remain consumable by the unchanged active validator/predictor. Final generation model stays under evidence/analysis-generations/<id>/model/frozen.json; the active canonical model and controller confirmation receipt ledger are never written.

A reviewed admission must name only the seven required source/build/operator/discovery/platform-discovery/auxiliary/platform-auxiliary gates. The first preflight phase verifies config/source/gate/action-terminal identities and gate bindings before opening dataset bytes; a stale gate test asserts no dataset access. It then validates the exact finite capture-file hash map, export cells/provenance sidecars, campaign/build/source identity and mapping. Gate receipt inputs/outputs and platform raw-ledger/order hashes must be explicitly pinned. Unknown/missing/stale identities stop rather than broadening the closure. Any confirmation/reserve path component is refused. No generic campaign offline_replay or archive-manifest traversal is used.

Only discovery and auxiliary records can train. The existing trainer provides cell-level grouping, qualification/parity filtering and feature-availability checks; wrapper checks campaign, export source-ledger and target boundary, plus mapping/build identity. Historical transfer and billing loaders receive the explicit archived capture-contract root, never the analysis source root. Their transitive files must be in the reviewed finite capture map or the offline I/O guard refuses access.

## Closure and replay

Before fitting, run copies only the named analysis closure files (excluding pycache), all explicitly reviewed capture inputs/runtime/contracts, and discovery/auxiliary exports/sidecars into a unique generation. It copies admission, driver and weighting policy too. validate_archived_closure immediately rechecks copied source/capture/data/driver/admission/policy bytes against original admission hashes before the fitter runs. Copy-time tampering is tested.

The generation replayer uses archived capture-runtime/contract bytes and analysis source copies. It checks original admission/source-closure/weight-policy/driver bindings in addition to the generation self-index, so rewriting a source plus its self-index is rejected. It refits the deterministic weighted bundle, compares model bytes, and regenerates analysis-only static prediction catalog bytes with unchanged runtime code. It reports OFFLINE_DISCOVERY_MODEL_REPRODUCED only for that scope. The catalog's record_type is ANALYSIS_ONLY_PREINVOKE_CATALOG and controller_receipt=false; it cannot be mistaken for predictions issued before actual Lambda invocations.

During fit/replay an exact project-file read allowlist and generation write boundary apply. Network sockets/DNS and subprocess/shell entrypoints are denied. Support modules compile directly from pinned source bytes, avoiding mutable pycache. Installed Python/numpy library reads are allowed. This is an in-process reproducibility guard over reviewed trusted code, not an OS sandbox against arbitrary hostile native extensions.

## Tests and honest limits

The inherited ten weighted-component tests remain, including nested pipeline held-cell/tuple auxiliary exclusions, family threshold, uniform-weight equivalence and target-independent predicted summaries. Additional synthetic tests exercise explicit roots; pending-before-import; stale gate before dataset access; protected path/network/process refusal; an actual synthetic A/B/C freeze on15 cells; weighted C compatibility with unchanged active schema3 validate_bundle and receipt; realized-target mutation that leaves frozen predictions unchanged; generation closure copying and deterministic offline model/catalog replay after live input/runtime bytes change; copy-time tamper refusal before any fit; and rewritten source+self-index rejection against original closure.

Seventeen tests passed67bfd0d908ef4efc8247c5a5f80ac71d before final identity-prefix tightening. A final receipt is recorded separately. These are synthetic implementation checks, not discovery accuracy, confirmation accuracy or Lambda evidence. The wrapper roundtrip test uses synthetic gate/admission and _fit seams while executing real trainer fits and runtime predictions; production gate/derivation validation requires future actual admitted inputs and remains unexecuted. Stress diagnostics are suppressed in the synthetic freeze fixture solely to bound that test, not in production wrapper code.

## Admission and future handoff

Root must complete real discovery/auxiliary and their platform/operator prerequisites, export exact derived data plus sidecars, review all transitive capture/contract paths, set actual gate/receipt/input hashes and a fixed generation timestamp, and replace pending admission status with ROOT_REVIEWED_DISCOVERY_ANALYSIS. The explicit wrapper/source/policy hashes must match this version. Default CLI preflight does no fitting; fit requires that same reviewed manifest. No actual fitting is authorized by the supplied pending JSON.

CLI interface:

```text
python analysis_driver.py preflight --capture-root <capture> --admission <reviewed-json> --admission-sha <actual-sha>
python analysis_driver.py fit --capture-root <capture> --admission <reviewed-json> --admission-sha <actual-sha>
python analysis_driver.py replay --capture-root <capture-identity-root> --admission <reviewed-json> --admission-sha <actual-sha>
```

A later canonical model copy and confirmation launch are separately reviewed steps. This package does not promote models, tune from confirmation, inspect reserve, manufacture controller receipts or modify capture admission gates.
