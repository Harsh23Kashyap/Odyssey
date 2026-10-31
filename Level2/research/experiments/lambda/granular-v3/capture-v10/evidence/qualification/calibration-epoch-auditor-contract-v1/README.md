# Finite auditor source-compatibility successor

This package contains staged replacements for three Python modules: archive_auditor_session.py, controller.py and calibration_epoch_admission.py. No active files, gates, AWS resources or original compatibility receipts were changed by its implementation. archive.py is an unchanged reference copy; the existing archive source_paths function already delegates the finite epoch dependencies to the admission module.

The old receipt remains byte-for-byte intact. Its controller_only_changed_paths remains the original declared legacy set. The new explicit epoch_root validator route requires a separately reviewed exact source contract and returns effective_controller_only_changed_paths plus calibration_epoch_source_contract separately. Without epoch_root, the legacy finite whitelist and exact old delta checks still apply.

The exact contract covers the current hashes of the seven required managed Python modules plus every legacy declared controller/test path. It also binds the original receipt's canonical digest and original declared delta, and the existing static epoch policy. Every one of the policy's 21,118 historical references must appear unchanged in the actual frozen source map. Unknown added paths and any native input difference are rejected. A changed running archive-auditor validator cannot claim another validator's managed source-map hash.

Two fixed Python metadata files are intentionally separate:

- python/calibration_epoch_auditor_contract.json: the candidate generated from actual current/staged source bytes. It does not embed its own review hash or a future source-freeze/build hash.
- python/calibration_epoch_auditor_review.json: points to the actual separate bounded review. That review must bind the canonical active contract path, bytes and SHA-256. A placeholder or absent review cannot pass.

Both metadata files are included by the ordinary Python source scan. The exact pointed review artifact is added by the successor admission source_paths function, hash-checked, and classified as a controller-only dependency alongside the original finite historical set. It is not treated as a compiled input. This permits an acyclic source closure: source contract → managed source/policy identities; review → contract; pointer → review; source freeze → all of those actual bytes. No metadata points back to the future freeze or build.

Root can prepare and review a concrete source-contract candidate using:

```sh
python3 -B evidence/qualification/calibration-epoch-auditor-contract-v1/prepare_contract.py --root .
python3 -B evidence/qualification/calibration-epoch-auditor-contract-v1/prepare_contract.py --root . --write --output evidence/qualification/calibration-epoch-auditor-contract-v1/source-contract.candidate.json
```

Only after the actual independent review is available can the pointer candidate be prepared:

```sh
python3 -B evidence/qualification/calibration-epoch-auditor-contract-v1/prepare_contract.py --root . --review <actual relative review path> --write --output evidence/qualification/calibration-epoch-auditor-contract-v1/review-pointer.candidate.json
```

The review's required status is BOUNDED_GO_FOR_CALIBRATION_EPOCH_AUDITOR_SOURCE_COMPATIBILITY_NOT_CLOUD_ADMISSION and its source_contract_ref must bind the candidate's exact bytes at the canonical active path. The preparation tool never creates that review or installs metadata.

With that same actual review, add --compatibility-plan to prepare a planned full sorted effective delta, compact-JSON-plus-newline delta SHA, three staged source-subject references and the exact contract/pointer/review references. This plan is explicitly not a frozen or admitted compatibility result. Canonical renewal must consume the separate effective delta and source-contract fields; it must not claim that the old receipt approved them.

Validation commands:

```sh
python3 -B evidence/qualification/calibration-epoch-auditor-contract-v1/test_contract.py
PYTHONPATH=evidence/qualification/calibration-epoch-auditor-contract-v1:python python3 -B -m unittest discover -s tests -p test_archive_auditor_session.py
python3 -B evidence/qualification/calibration-epoch-auditor-contract-v1/preflight_actual.py
```

Observed validation: four new focused tests and 19 existing auditor-session tests passed. The read-only projected actual-byte preflight passed with 24,413 equal native inputs, original 18-path legacy delta, projected 21,143-path effective delta and all 21,118 historical references. It also rejected an unreviewed added Python path. That preflight uses an explicitly labeled review fixture only inside an isolated temporary root; it is not an actual source review or admission. Root must perform the real review, installation, source freeze and compatibility validation against actual newly frozen sources.
