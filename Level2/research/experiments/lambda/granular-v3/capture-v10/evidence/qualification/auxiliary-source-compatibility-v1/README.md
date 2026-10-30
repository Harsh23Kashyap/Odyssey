# Exact auxiliary source renewal successor

STAGED ONLY. No source promotion, receipt issuance, build, cloud call or campaign gate was performed by this package. Preserve every previous v15 receipt and the failed measurement32 packages.

The minimal installation has seven Python subjects, not six: the six auxiliary-v4 files (with worker_roles replaced by the reviewed437e source) plus archive_auditor_session.py. campaign.py has one additional explicit native-input policy change. Exact bytes are inventoried in source-subjects.json. The staged compatibility validator retains its hard worker/query equality and source-delta checks, adds the four new role Python paths, and allows exactly the canonical output catalog with SHA a80844...; arbitrary config paths and changed catalog bytes still fail.

The catalog is kept in the complete source closure and source delta. It is excluded only from the compiler-input comparison. Project Rust embeds config/workloads.json, dataset/campaign/SQL and telemetry contract files; it does not reference output-fixture-catalog.json. catalog-native-input-analysis.json records111 searched project/build files and17 include macro lines, with zero catalog name references. This is finite source inspection, not a claim about arbitrary dynamic filesystem access. Every pre-existing native input, toolchain, command, profile, launcher and package identity must still pass the normal strict reuse checks. No generic ignore/config exemption is introduced.

## Exact executor sequence after root review

1. Wait until both worker and auditor controllers have settled. Preserve every charged attempt and the excluded unknown RESOLUTION. Confirm no active controller or resume ACK under campaign/shared budget locks. Snapshot active seven targets, sidecar, freeze/build, qualification and prior generation index before promotion. Do not run source promotion while a measurement wrapper is live.
2. Verify source-subjects.json and all candidate hashes against the root-reviewed package manifest. Install all seven subjects atomically under an independently reviewed installation action, then copy the exact real catalog a80844... to config/output-fixture-catalog.json. Do not copy this package's candidates by an ad hoc shell loop. W manifest goes to evidence/qualification/output-only-deployment-v2/output-role.json; T goes to evidence/qualification/auxiliary-controller-integration-v1/auxiliary-t-role.json. These must be independently issued exact real artifacts, not the synthetic test envelopes. Preserve all source/reference/witness evidence.
3. Prepare a role-inventory JSON with exactly W and T entries, each {path,sha256}. This issuer validates exact role paths, alias/canonical catalog pins and the actual strict W/T loaders (12 W cells,112 T cells); main identity is derived from the pinned original deployed generation, not accepted from the W manifest itself.
4. Run the issuer only after the exact seven sources/catalog/roles are installed, with a fresh output under this directory. It checks the exact old receipt b8b428..., full original/current source delta, complete native input equality, settled ledgers, and exactly the original40 accepted readiness IDs. It refuses a resume ACK or existing reserve ledger before any reserve read. It only writes fresh compatibility/sidecar candidates, never active files.

```
PYTHONDONTWRITEBYTECODE=1 python3 -B evidence/qualification/auxiliary-source-compatibility-v1/prepare_compatibility.py --root "$PWD" --role-inventory <root-reviewed-role-inventory.json> --output "$PWD/evidence/qualification/auxiliary-source-compatibility-v1/prepared-r1"
```

5. Independently review the prepared receipt and sidecar. Use the existing acyclic binding validator:

```
python3 -B evidence/qualification/in-region-archive-auditor-v1/controller-stage/promotion-rebind-recipe-v1/promotion_rebind_recipe.py --validate-binding <prepared-receipt.json> <prepared-sidecar.json>
```

The immutable receipt precedes its sidecar. Both omit current freeze/build/generation pins. They preserve original runtime source/build/package and accepted readiness evidence. The source-map derivation excludes the sidecar itself; the external postfreeze proof binds its eventual bytes. Role provenance is separate from compatibility identity and does not claim new runtime qualification.

6. After reviewed sidecar installation, use the normal campaign command with the project's pinned environment. Refresh prepare/references as necessary through actual validation; do not rewrite gate JSONs. Then run:

```
python -B python/campaign.py verify-local --root "$PWD"
python -B python/campaign.py freeze-source --root "$PWD"
python -B python/campaign.py build --root "$PWD" --reuse-identical-worker
python -B evidence/qualification/in-region-archive-auditor-v1/controller-stage/promotion-rebind-recipe-v1/promotion_rebind_recipe.py --verify-postfreeze <prepared-receipt.json> <fresh-external-proof.json> evidence/qualification/telemetry-allocation-x86.json
python -B evidence/qualification/in-region-archive-auditor-v1/controller-stage/promotion-rebind-recipe-v1/promotion_rebind_recipe.py --prepare-qualification-rebind evidence/qualification/telemetry-allocation-x86.json <external-proof.json> <fresh-noncanonical-qualification-candidate.json>
```

Root must review the external proof and separately issue canonical qualification. No main redeployment follows from this controller-only renewal. Keep fresh_runtime_qualification_claimed=false. If existing proof tooling has a fixed delta allowlist, derive a reviewed successor rather than bypassing it.

7. Only after calibration/overhead/faults and each platform gate plus operator mapping pass may ordinary qualification bind the actual T envelope:

```
python -B python/campaign.py qualification --root "$PWD" --auxiliary-role-manifest evidence/qualification/auxiliary-controller-integration-v1/auxiliary-t-role.json
```

This command performs normal qualify_capture first; adding T never bypasses its gates. Auxiliary dispatch requires successful exact qualification-receipt binding. Existing32 wrappers pin old campaign/controller/source contexts, so they must be renewed explicitly before any further capture against the new closure. The approved one-cell cap9 and unknown exclusion must survive that wrapper renewal; this package does not edit raw campaign budgets or grant any extra attempts.

## Required verification

```
PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest discover -s evidence/qualification/auxiliary-source-compatibility-v1 -p 'test_*.py' -v
PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest discover -s evidence/qualification/auxiliary-controller-renewal-v4 -p 'test_*.py' -v
PYTHONPATH=evidence/qualification/auxiliary-source-compatibility-v1/candidate:python PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest discover -s tests -p 'test_archive_auditor_session.py'
```

Actual reviewer runs: six policy tests, eight auxiliary-v4 tests and19 original auditor-session tests passed. The new tests check exact catalog exemption, changed/missing catalog refusal, other config/native changes, package identity changes, self-cycle refusal and T→W alias mismatch. The actual full preparer was additionally executed in a disposable rootview with all actual source bytes, original frozen archives and real W/T proposal artifacts; no SDK imports or source/role validator mocks. This is still not active installation or canonical issuance. The original failed broad readiness selection and the corrected exact deployed-generation filter are retained in history/pre-readiness-generation-filter-fix/failure-receipt.json. Full ordinary verify-local is still required after promotion.

Full preparer fixture (copies issuer inside disposable rootview, full source/role validators, no SDK imports):

```
PYTHONDONTWRITEBYTECODE=1 python3 -B evidence/qualification/auxiliary-source-compatibility-v1/verify_preparer_fixture.py
```

It also rejects changed, missing and symlinked catalog bytes and an added unrelated config before creating any candidate outputs. Native/source bytes are verified unchanged afterward. The rootview is removed on exit, and only the bounded JSON summary is retained.

Activation timing: retain the current measurement32-v2 closure while AWS is blocked and until calibration, overhead and fault gates settle. This is a staged successor for later activation; installing now would invalidate admitted source-pinned wrappers. Output preparation requires a fresh absolute direct-child directory of this copied issuer, refuses dangling ACK/reserve/output symlinks, and writes exclusive fsynced files.
