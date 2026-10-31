# Exact combined auditor source-contract candidate

Not installed, not independently reviewed and not a gate or cloud admission. Root must review the candidate and verify actual native inputs after the final real runtime-binding/review bytes exist.

Base: calibration-epoch-runtime-bridge-v1 inventory 665e38fe4b0db3c7f565f38a3e4a12fa98a093faf98d35ddccdacde86d3430f1. Overlay candidate/python/archive_auditor_session.py and calibration_epoch_admission.py from this packet onto that base. The source-contract.candidate.json records hashes of this exact layered tree, existing active legacy managed files, and all 37 exact additional source files: 57 managed paths today. Later actual python/calibration_epoch_runtime_binding.json is a separately enumerated single permitted addition, requires an actual hash and reviewed updated contract; it is not generated here.

Original legacy compatibility receipt and original declared delta remain unchanged. Exact original source-contract bytes (5c4a...) and original separate review bytes (45d9...) remain under history/, included as finite source-closure references and checked against current frozen source hashes. The review pointer must later point to a genuine separate review of the new candidate contract; the old review is not claimed to approve it.

The auditor accepts only the explicit legacy set plus a literal 37-path extension and optional exact runtime-binding metadata path. It separately accounts for static historical dependencies, current review dependency, explicit original contract/review dependencies, and runtime reference-map dependencies. Unknown source paths and canonical native inputs cannot be added to the controller-only set through the contract.

Dependency order avoids cycles: fixed validator/helper code -> exact managed hash contract -> separate real review of contract -> pointer to review -> ordinary source freeze/build. Runtime binding refers only to already existing past runtime snapshots and its own separate review subject. No contract embeds a future freeze/build identity.

Local tests use isolated synthetic review metadata only and prove protocol behavior rather than production approval. Run: python3 -B -m unittest discover -s evidence/qualification/calibration-epoch-final-auditor-contract-v1 -p 'test_*.py' -v

Read-only actual native-map preflight: python3 -B evidence/qualification/calibration-epoch-final-auditor-contract-v1/preflight.py

The preflight derives hashes from actual candidate/legacy files, constructs the proposed finite source delta, and invokes the ordinary requires_worker_rebuild classifier using the proposed admission helper. It requires exactly 24,413 current native inputs and exact proposed equality. Its report explicitly excludes still-unissued runtime-binding/review bytes, so another full proof is required after actual final metadata exists.

Actual read-only preflight completed with exit 0: 24,413 native inputs exactly equal, map SHA b92e7c9bee6ea21f49c7cd9806b805b139d36b1aad1e2ee4ee3e3a9625bce256. Present candidate delta is 44 paths relative to active 4e; projected effective legacy delta is 21,181 paths. This projection retains existing review metadata and does not include future real review/runtime-binding metadata. Four local tests pass. The two model pin JSON overlays renew every existing key against the complete final composed source tree, including active archive/platform bytes; no self entries are added.
