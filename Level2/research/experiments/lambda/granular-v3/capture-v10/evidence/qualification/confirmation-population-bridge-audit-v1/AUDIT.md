# Confirmation population bridge audit

READ_ONLY_SOURCE_AUDIT_NOT_APPROVAL. No observations, timings, reserve tree or confirmation data inspected; no SDK, tests, builds or managed edits.

Approved PLAN.md sections12.4–12.5 require grouped/nested discovery fitting, training-only preprocessing, separate dimension holdouts, deterministic handler choice and a separate query predictor; confirmation cannot change fitted choices. Installed runtime/core.py144–171 implements tuning/outer comparison/choice;174–205 implements dimension holdouts with auxiliary filtering/insufficient support. Existing code is not a fitted or validated actual campaign result.

## Implemented but real execution remains prerequisite

- campaign.py996–998 routes model-inputs4/model-freeze4/model-report4/model-replay4/model-refit4 through operations_hook.execute.
- operations_hook.py6,19–27 requires ordinary gates/source, qualified-T input for freeze and exposes coefficient refit. pipeline.py89–108 validates main/T parent identity and freezes discovery.
- controller.py2280–2285 prepares/persists frozen prediction before DISPATCH; controller_bridge.py5–9 uses schema4 pipeline.
- model_production_adapter/cli.py10–15 issue-sidecar4 already supports confirmation and requires frozen --model; native_issuer.py18,52 and excluded.py11–17 support original confirmation outcome/exclusion evidence.
- pipeline.py122–124 provides evaluation authority and evaluate-once;132 replays original report. refit.py5 reproduces discovery only.
- External model-input-admission-issuer-candidate-v2/issue_admission.py25–26 and model-input-binding-generator-candidate-v2/prepare_binding.py implement discovery/auxiliary input preparation. Their actual gate-backed full-population runs remain unproved, not absent code. Existing strict T/main parent, original remote job/result bodies and every charged attempt must be supplied/verified.

## Concrete absent installed route

population.py37 and population_assembler.py23 permit discovery|auxiliary only. pipeline.py124 requires a confirmation_current STAGED_MODEL_INPUT_CLOSURE_V1 with complete settled ledger, all records including exclusions, sidecars, feasibility and frozen prediction receipts. There is no installed campaign command that creates this aggregate confirmation closure. Existing external discovery admission/binding V2 deliberately blocks confirmation paths; do not broaden it silently.

Search of existing candidate names and source found no dedicated confirmation admission/population issuer. postqualification-phase-driver-v1 does support confirmation capture/auditor transport, not model admission/population assembly. Individual sidecar production and evaluation authority helpers ALREADY exist; do not duplicate them.

## Narrow next candidate APIs

Separate external source-only candidate, no installed closure edits. Consume explicit exact confirmation_current context: frozen model ref, all settled native DISPATCH/OUTCOME/RESOLUTION records and exports, source/config/protocol/mapping/admission/feasibility refs, per-attempt original requests/sidecar issuer inputs/archive/identity refs, and frozen prediction refs. Use real pipeline.validate_production, native/excluded issuer, verify_authority and evaluation_manifest. Replay frozen predictions and prove issued_utc_ns precedes each native dispatch_started_utc_ns. Require every attempt once; no fitting, synthetic-as-native, reserve, unknown confirmation roots or approval creation. A genuine supplied confirmation admission remains an explicit prerequisite until a separate native-gate-backed derivation exists; never relabel discovery ADMITTED or qualification status.

Candidate tests must use synthetic temporary inputs and label native seams. Require invalid-model/prediction timing/attempt gaps/duplicates/wrong-block/reserve/symlink/escape rejection. No actual heldout access is needed for implementation.
