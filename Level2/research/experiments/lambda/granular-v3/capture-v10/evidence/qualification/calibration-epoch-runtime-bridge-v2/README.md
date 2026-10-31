# Original runtime review-pointer carryover

A separately staged successor; no active source, original57-path contract, binding, review, gate or cloud resource is changed. The complete candidate tree composes bridge-v1 with final-auditor overlays, then changes only calibration_epoch_runtime.py and calibration_epoch_admission.py.

original_runtime_review_refs derives the original canonical controller-only review from the original runtime source freeze's archived review-pointer JSON. It verifies exact original review identity against the source-freeze artifact, verifies the original reviewed contract via its archived bytes and review source_contract_ref, and refuses native/build-tool namespaces. source_refs includes that exact canonical review as well as immutable snapshots; the admission classifier allows only those derived original review paths in addition to its existing precise namespaces. Future review-pointer changes therefore preserve the old native input map.

Three tests pass. They use actual pinned4e freeze/pointer/review/contract metadata; an isolated filesystem future pointer reproduces24,414 inputs without carryover and24,413 with the fix using the native worker-input classifier. The declaration set in this classification test is injected from checked actual metadata; this is not a real future binding or post-promotion full source proof. An unrelated actual Rust-map hash change is rejected, and an independently altered worker-byte fixture is rejected by RuntimeContext.verify_current. No actual Rust/worker/source files are changed. The isolated relocated review bytes are the original actual review, not an approval of a new contract.

    python3 -B -m unittest discover -s evidence/qualification/calibration-epoch-runtime-bridge-v2 -p 'test_*.py' -v

Independent bounded review and full actual final source/native proof are still required. The original57-path contract does not approve these new runtime/admission hashes. A distinct58-path successor must be prepared only after the real binding and reviews exist. See calibration-runtime-binding-proposal-v1/NEXT-STEPS.md for the root sequence; no future successful proof is supplied here.
