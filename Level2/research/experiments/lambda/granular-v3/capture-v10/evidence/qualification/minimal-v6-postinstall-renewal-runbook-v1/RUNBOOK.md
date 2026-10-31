# Minimal V6 post-install qualification and renewal

Source-only instructions; no qualification, gate, SDK, query, lock, or source installation was performed to create this packet. Root is the executor. Preserve the actual install transaction, proof descriptor and review; do not reuse projected proof as an installed postfreeze proof.

## Interpreter and ordinary route

Run from capture-v10. The following shell function pins the already used dependency environment. These commands use the ordinary campaign path; V6 contains no optional capsule/authority route.

```sh
campaign() {
  PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 uv run --offline \
    --python /opt/homebrew/opt/python@3.14/bin/python3.14 \
    --with numpy==2.4.4 --with boto3==1.43.103 \
    --with 'botocore[crt]==1.43.103' -- python -B python/campaign.py "$@"
}
campaign prepare
campaign references
campaign verify-local
campaign freeze-source
campaign build --reuse-identical-worker
```

Run sequentially, examining each genuine terminal before proceeding. Prepare/references are normal source-bound renewals, not ledger resets. Full verify-local must succeed for the installed bytes (Python, Rust and recorder/local proofs); preserve any failure. Freeze-source requires current verified source identity. Explicit build reuse must freshly establish identical native worker inputs and existing ZIP/helper/layer artifact equality; a refusal is a blocker, not permission to relabel or rebuild silently. Record actual new source/build refs, not anticipated hashes. Maintain the existing 51,539,607,552-byte minimum-free guard. Do not repeat an already current successful qualification merely to regenerate a receipt.

## Required canonical renewal successor: existing v2 is not directly executable

The existing calibration-epoch-canonical-renewal-v2/prepare_plan.py pins prior canonical dc4f/1601 evidence, installed c99 contract/58 managed subjects and the old two installation actions. Its prepare_epoch_renewal.py and issue_epoch_qualification.py also retain dc4/1601 lineage. Actual pre-install canonical is 90f8e7b1b1561cc70328054d12ed8b21a6fc9fcdab35926b46cea62647f1dfbf (1607 rows). Minimal V6 has64 managed subjects. Therefore do not run v2 unchanged and do not edit its frozen bytes.

A narrow separately reviewed successor must bind actual V6 install terminal, actual64 contract/review/pointer, complete effective source delta, current90 ancestry, actual new freeze/build, current source-module hashes and unchanged readiness evidence. Preserve all prior evidence and original qualification authorities. Reuse renewal_contract.py semantics and the existing native postfreeze proof producer; do not replace genuine map/artifact checks with status booleans. The old promotion-rebind-recipe-v1/promotion_rebind_recipe.py is itself a historically pinned validator, not an automatically valid producer for V6.

Once that successor exists, its existing interface is:

```sh
python -B REVIEWED_SUCCESSOR/prepare_plan.py --output-directory evidence/qualification/calibration-canonical-contexts/UNIQUE
python -B REVIEWED_SUCCESSOR/prepare_epoch_renewal.py --plan ACTUAL_PLAN --plan-sha256 ACTUAL_PLAN_SHA --verify-stage
# Root records the genuine native postfreeze compatibility proof with actual current refs.
python -B REVIEWED_SUCCESSOR/prepare_epoch_renewal.py --plan ACTUAL_PLAN --plan-sha256 ACTUAL_PLAN_SHA --verify-postfreeze ACTUAL_RECEIPT ACTUAL_PROOF ACTUAL_QUALIFICATION
python -B REVIEWED_SUCCESSOR/prepare_epoch_renewal.py --plan ACTUAL_PLAN --plan-sha256 ACTUAL_PLAN_SHA --prepare-candidate ACTUAL_PROOF UNIQUE_CANDIDATE
python -B REVIEWED_SUCCESSOR/issue_epoch_qualification.py --candidate UNIQUE_CANDIDATE --inspect
python -B REVIEWED_SUCCESSOR/issue_epoch_qualification.py --candidate UNIQUE_CANDIDATE --validate-disposable
python -B REVIEWED_SUCCESSOR/issue_epoch_qualification.py --candidate UNIQUE_CANDIDATE --issue ACTUAL_ROOT_REVIEW ACTUAL_ROOT_REVIEW_SHA ACTUAL_ACTION_DIRECTORY
```

These are interface templates, not claims that a V6 successor or future receipts already exist. Exact producer invocation remains a concrete outstanding prerequisite; the stale recipe must not be advertised as ready. Canonical qualification here concerns telemetry/source compatibility, distinct from the later campaign qualification gate requiring measurement blocks.

## Input and forecast renewal

After actual canonical renewal, reuse calibration-epoch-input-renewal-v5. Its preparer checks current source/build/canonical/runtime separately and genuine original32 full-GET proofs totaling6,932,308,562 bytes. It does not download again or claim fresh remote input reads.

```sh
python -B evidence/qualification/calibration-epoch-input-renewal-v5/prepare_pins.py --output evidence/qualification/calibration-input-contexts/UNIQUE/pins.json
python -B evidence/qualification/calibration-epoch-input-renewal-v5/renew.py --pins ACTUAL_PINS --pins-sha256 ACTUAL_SHA
# Only after the required exact root review:
python -B evidence/qualification/calibration-epoch-input-renewal-v5/renew.py --pins ACTUAL_PINS --pins-sha256 ACTUAL_SHA --apply-inputs --review ACTUAL_REVIEW
campaign forecast
```

Use the pinned interpreter environment above for all Python tool commands (replace only the final script/argv). Do not use normal inputs/input-heads merely to renew source metadata: those commands perform real remote fullGET/HEAD. Forecast uses genuine current-price currentness evidence; failure remains blocking. Do not use old calibration-epoch-gate-renewal-v1 which pins4e/227/dc4.

## Runtime equivalence and deployment readback

Current calibration runtime remains4e8948.../227b0c...; generic noncalibration runtime remains8e9c08.../223b10.... Keep these identities distinct from the new controller freeze/build. calibration_epoch_runtime.RuntimeContext.verify_current performs fresh original/current worker-input map and ZIP/layer equality using immutable reference mappings. resolve_controller_generation(... purpose='calibration') must select that retained calibration runtime. No new runtime binding, epoch, historical205 checkpoint or charge reset is needed simply because controller source changed.

```sh
campaign deploy --deployment-purpose calibration
```

Prerequisites are actual current build/forecast/inputs/input-heads, telemetry allocation/canonical compatibility and ordinary owner/config/preinvoke catalog checks. controller.deploy's bridge branch loads the existing index, reads the exact qualified configurations/layer and ownership tags, returns the retained index plus current controller_generation_bridge, and creates no function/layer/index. The actual deploy terminal must contain that index output and current bridge. If native resolution instead reaches a creation branch, stop and diagnose rather than creating a replacement. Do not copy an old deploy success gate.

## Zero-work readiness/stress, platform and operator mapping

Use reviewed zero-dispatch-renewal-v4 with fresh post-deploy pins, not ordinary readiness/stress capture. It preserves native run_block callbacks but makes execute_attempt and auditor-session-start fatal before any append; zero query/auditor deltas are mandatory. It uses the retained calibration generation and actual deploy output. Existing reserve protection must refuse any protected ledger presence without reading its contents.

```sh
python -B evidence/qualification/calibration-epoch-zero-dispatch-renewal-v4/renew_zero.py --prepare-pins
# Root exclusively saves the exact JSON output under calibration-zero-renewal-subjects-v4 and obtains its exact review.
python -B evidence/qualification/calibration-epoch-zero-dispatch-renewal-v4/renew_zero.py --block readiness --pins ACTUAL_PINS --pins-sha ACTUAL_SHA
python -B evidence/qualification/calibration-epoch-zero-dispatch-renewal-v4/renew_zero.py --block readiness --pins ACTUAL_PINS --pins-sha ACTUAL_SHA --apply --review ACTUAL_REVIEW
python -B evidence/qualification/calibration-epoch-zero-dispatch-renewal-v4/renew_zero.py --block stress --pins ACTUAL_PINS --pins-sha ACTUAL_SHA --apply --review ACTUAL_REVIEW
campaign platform --block readiness
campaign platform --block stress
campaign operator-mapping
```

Reprepare/review pins if native validation reports stale context; never change pinned files in place. Platform commands may perform bounded remote readbacks and are root-only, separately recorded, without worker query permission or an invented ACK. Keep all40 readiness attempts and stress14 complete+2 cap-exhausted records. CAPTURE_COMPLETE is operational stopping, not a claim every cell is scientifically complete. Do not reset attempts or rerun exhausted cells.

## Resume measurement only under the already reviewed transaction

Root must assess the actual settled credential-failure resolution and auditor closure before any measurement. Preserve original stop and all charges. Use a freshly bound reviewed bounded-calibration subject/runner/root review compatible with installed source and actual renewed gates; do not reuse a stale C21 subject or directly create an ACK. The runner invokes ordinary campaign.main calibration --limit N under the genuine native lock, with normal full source/admission/per-attempt guards, exact stop/ACK cleanup and all cell/shared/global/auditor caps unchanged. No --frozen-operation flag exists in this minimal route.

After calibration operational completion, real calibration export/platform evidence and ordinary overhead/fault capture/platform gates remain necessary for campaign qualification. Overhead/fault need their separately reviewed exact-command stop/resume transaction. Future auxiliary/discovery/model schema4 commands use the strict frontdoor/runbook contract. This runbook authorizes none of those dispatches and makes no overall completion/ETA claim.

## Evidence anchors and scope

Audited installed native code: campaign.py dispatch/launch_preconditions/build; controller.py deploy retained bridge; calibration_epoch_runtime.py verify_current. Tools: canonical-renewal-v2 prepare_plan/prepare_epoch_renewal/issuer (documented stale constraints), input-renewal-v5 prepare_pins/renew, zero-dispatch-renewal-v4 split_context/prepare_pins/fresh_deploy_required/main. Minimal V6 inventory c63b21932a0371077b425561175b864691e5205ad87d6cdf85f68da67e2a512a; independent source review aa12e24765e259f073a0b86c080fc7beac1da981e7194b6bdb7f7c3d782efd33. No actual future canonical/qualification/projection/SDK success is asserted.
