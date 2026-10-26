# Controller-only local-readiness carryforward recipe

Prepared as a noncanonical evidence recipe. It has not been executed. The combined controller revision is applied; full local verification and the new source freeze/build are still pending. This recipe requires explicit hashes and action IDs from those future successful gates.

## What it will bind

The issuer preserves the accepted `f3/eaa` canonical receipt at SHA-256 `c8c3a4c3044fe8c630f1af180c25f64dd600fed9db988547df4593bd86143e91`. It starts from its existing clean local-readiness evidence dependencies and verifies every reference before assembling the candidate.

Before writing a candidate it will require:

- current freeze-source, verify-local and build gates, each pinned to the caller-supplied successful action ID;
- the exact reviewed controller-only frozen-path delta, including the policy snapshot at `python/readiness_cell_cap_amendment.json` and the R10 fixture setup in `tests/test_phase_continuation.py`;
- equal prior/current worker-input path sets and identical byte count and SHA-256 for every worker input, using the existing strict `campaign.requires_worker_rebuild` classifier;
- exact prior/current worker package ZIP, bootstrap, helper extension, telemetry layer ZIP and launcher hashes;
- the unchanged 15,584 global limit and approved Q3/Q6/Q1 lifetime caps;
- the ordinary `campaign.require_telemetry_allocation_qualification` guard passing against the new candidate in a disposable filesystem view.

The inherited Q3/Q9, protocol and warm20 proofs retain their actual f3/eaa execution IDs in a clearly labeled runtime-provenance section. The candidate rebinds its top-level source/build fields to the new controller-only freeze and build through the parity proof. It records zero new runtime runs. Warm20 remains diagnostic evidence and does not establish AWS behavior, physical RSS limits, or main-campaign admission.

## Invocation after the new build exists

Use the exact SHA-256 values in `evidence/source/freeze.json` and `evidence/build/manifest.json`, plus the action IDs from the current freeze-source, verify-local and build gates:

```sh
python3 evidence/qualification/platform-group-allocation-v1/helper-small-arena-v1/local-readiness-controller-only-v1/prepare_controller_only_carryforward_v1.py \
  --source-freeze-sha256 <current-freeze-sha256> \
  --build-manifest-sha256 <current-build-manifest-sha256> \
  --canonical-precondition-sha256 c8c3a4c3044fe8c630f1af180c25f64dd600fed9db988547df4593bd86143e91 \
  --freeze-action-id <current-freeze-action-id> \
  --verify-local-action-id <current-verify-local-action-id> \
  --build-action-id <current-build-action-id>
```

It records the preparation as an action and writes only versioned candidate, parity-proof, and immutable-input evidence below this directory. Existing outputs are never overwritten. It has no VM, AWS, invocation, deployment, gate mutation, or canonical-promotion path. A later canonical promotion still requires separate review and authorization.

## Separate promotion recipe

`promote_root_reviewed_candidate_v1.py` is a second, intentionally gated recipe. It will not run from the carryforward issuer's output alone. A separately prepared root review receipt must authorize the exact candidate, current freeze, current build, and preserved c8 canonical precondition. The promoter also recomputes the full frozen-path delta from the old and current freeze snapshots, independently checks exact worker-input parity and the five pinned runtime binary hashes, checks the current freeze/verify/build gates, and calls the ordinary allocation qualification guard after the local candidate bytes are installed. If that guard or a subsequent gate check fails, it restores the prior canonical bytes.

When those later artifacts exist and have been reviewed, the invocation takes both the measured hashes and the new review receipt hashes as arguments:

```sh
python3 evidence/qualification/platform-group-allocation-v1/helper-small-arena-v1/local-readiness-controller-only-v1/promote_root_reviewed_candidate_v1.py \
  --candidate <versioned-candidate-path> \
  --candidate-sha256 <candidate-sha256> \
  --source-freeze-sha256 <current-freeze-sha256> \
  --build-manifest-sha256 <current-build-manifest-sha256> \
  --canonical-precondition-sha256 c8c3a4c3044fe8c630f1af180c25f64dd600fed9db988547df4593bd86143e91 \
  --review-receipt <separate-root-review-receipt-path> \
  --review-receipt-sha256 <review-receipt-sha256>
```

The review receipt must contain status `ROOT_REVIEWED_LOCAL_READINESS_PROMOTION_AUTHORIZED`, set `promotion_authorized` true and `main_campaign_admitted` false, and bind all four supplied hashes. The script preserves the old c8 receipt under a content-addressed history name and writes a separate promotion record. Promotion changes only the local qualification receipt; it does not deploy or dispatch and it does not admit the main campaign. This script has not been executed; no root review receipt currently authorizes promotion.

## Current preparation check

Only Python syntax compilation was run. No runtime or AWS evidence was generated by these recipes, and neither candidate preparation nor canonical promotion has been executed here. The post-revision source freeze/build and an independent root promotion review are prerequisites.
