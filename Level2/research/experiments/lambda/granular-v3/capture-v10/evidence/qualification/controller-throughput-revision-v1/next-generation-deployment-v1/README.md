# Next generation deployment and readiness review recipe

Status: prepared, not executed. This directory contains no AWS action receipt. No AWS call, deployment, function invocation, readiness dispatch, source edit, or ledger edit was made while preparing this recipe.

## Fixed and unresolved identities

The successful full verification action is `b3264c16947f49a09174c98fa5a527b6`; the source freeze file SHA256 is `8e9c080bdedb0feed15c9400cd94d2e94f19cda382f839e90c15acccd2489f4f` (freeze action `3de57bd4ab104949be9d359f16ee32ed`). The identical-worker build succeeded: manifest SHA256 `223b10ea12568c382b55c5ee08c471abd0ba25364c66916b037688c1d6cf90f8`, worker ZIP SHA256 `8c5f42192fa57cb3315b9f027ca2a239bd6ae3eaf01c09c0f9ad3b2a2f6a20ea`, telemetry layer SHA256 `613d82e995075e5712363269d3f56a577908a34fa0ee6edb7a8dbbe7faa29db7`. The generation prefix is derived from those hashes by `deployment_generation.resolve_generation()`; the script refuses any mismatch. `prepare_next_generation_v1.py` independently resolves those identities from the active manifest and package bytes, checks the reused worker input closure against the prior frozen manifest, and writes the immutable plan. It refuses to prepare a plan unless strict worker reuse, the source freeze, local qualification, ordinary launch gates, and the original stop request and prior f3 resume acknowledgement remain intact. The next-generation readiness-stop review follows deployment.

The existing `evidence/control/stop-resumed.json` is bound to the prior f3 generation. Preserve its bytes and the prior review. The new stop-resume acknowledgement is a later root-reviewed step after deployment and readiness-history review; it must bind to the new generation index and new readiness-history review before any new readiness dispatch. Its contents must set `operation=RESUME_AFTER_REVIEW`, preserve `stop_request_sha256=05952a787ddab1725009b7151061d1daa1e18d3c41f631e8cf1cd362d333cb33`, include the new generation's source/build/worker/layer identities plus deployment-index, history-review, and current local qualification SHAs, set `cell_caps_changed=false` and `main_campaign_admitted=false`, and cite the new root review rationale. Do not overwrite the prior f3 acknowledgement until its exact bytes have been copied to history and the new one is independently reviewed. The canonical original stop request remains SHA256 `05952a787ddab1725009b7151061d1daa1e18d3c41f631e8cf1cd362d333cb33`. The new acknowledgement must retain that stop-request hash, assert the approved 6/4/4 named-cell caps and unchanged default caps, and keep `main_campaign_admitted` false.

## Required order

Run the commands below from the repository root `Level2/research/experiments/lambda/granular-v3/capture-v10`. The current outer workspace directory is its parent.

1. The reviewed build is complete. Require the action receipt to be successful and the active manifest SHA to equal the plan-bound build SHA. Do not rerun the build unless the source/build gate is intentionally refreshed.
2. Complete the remaining local gates and x86 local qualification for the exact new freeze/build/package identities. No deploy step is permitted unless `launch_preconditions()` passes and `evidence/qualification/telemetry-allocation-x86.json` is a passing, current, in-scope receipt.
3. Prepare the identity plan without AWS:

   ```sh
   python evidence/qualification/controller-throughput-revision-v1/next-generation-deployment-v1/prepare_next_generation_v1.py
   ```

   This only writes `next-generation-plan.json` and a source-bound preparation receipt. Review both before any deployment.
4. After a separate root decision that all gates pass, inspect the deploy script and exact generated plan, then deploy only that generation:

   ```sh
   python evidence/qualification/controller-throughput-revision-v1/next-generation-deployment-v1/deploy_next_generation_from_s3_v1.py --apply
   ```

   The script uses the reviewed `archive-q9-v2b-success.py` helper (SHA256 `8efa3d88f4e608eeb7e8b147ffc9e7ffda11778e5eece713baf6b0f7ff4ba578`). For each worker and telemetry-layer object, use conditional put with explicit SHA256 and byte length, then full GET and verify the complete downloaded object SHA256 and length. Record S3 key, version ID when returned, ETag, remote byte length, and full-GET verification result. Pass the pinned object version to Lambda when available. Do not accept ETag as a content hash. Do not use the caller IAM ARN as a Lambda execution-role name; use only the reviewed execution role from `config/campaign.json` through `function_config()`.
5. Create only absent, generation-derived function names. If any target function or generation directory already exists, stop for reconciliation. Verify the published layer and every published function with fresh GETs; write the immutable generation index; assert `invoked: false` and do not claim runtime requalification.
6. Run the normal deploy controller/gate for the exact plan identity after refreshing local launch gates:

   ```sh
   python evidence/qualification/controller-throughput-revision-v1/next-generation-deployment-v1/refresh_next_generation_deploy_gate.py
   ```

   It loads the generation index and reconciles all configured function versions and layer against the current package and source/build identity. Never substitute the previous f3/eaa expected hashes or names.
7. Before any readiness dispatch, create a new immutable readiness-history review for the entire current ledger prefix:

   ```sh
   python evidence/qualification/controller-throughput-revision-v1/next-generation-deployment-v1/review_next_generation_readiness_history.py
   ```

   This recipe preserves the prior f3 review, verifies the ledger is unchanged since plan preparation, and requires the exact new deployment index. Pair every dispatch with exactly one terminal OUTCOME or RESOLUTION, preserve the exact prefix bytes, and calculate charges from the hash-pinned `budget_policy.approved_cell_caps()` implementation and its canonical approval plus amendment sources; the generated plan records those source hashes. The applied named-cell caps are Q3/SF2 = 6, Q6/SF2 = 4, and Q1/SF5 = 4; all other readiness cells retain the configured default cap of 2. The e760 dispatch is `Q6-sf5-m10240-n2`; it is charged once, leaving one of that cell’s two default-cap attempts. Do not refund or reset any attempt.
8. Root reviews the new history review and writes a new stop-resume acknowledgement bound to the exact new generation index and history-review SHA. Preserve the original stop request and the prior f3 acknowledgement. Only after this explicit review may the bounded readiness continuation be considered. The main campaign remains unadmitted.

## Identity and safety rules

- Function names come only from `deployment_generation.resolve_generation()` using the active verified freeze, build manifest, worker ZIP, and layer ZIP.
- Worker reuse is admitted only when the build manifest records `build_mode=REUSED_IDENTICAL_FROZEN_WORKER_BINARIES`, explicit `reuse_identical_worker_requested`, a verified prior-manifest hash, and exact equality of worker-input path sets and per-file SHA256/byte lengths. Python and tests may differ; a change in any Rust, Cargo, config, SQL, vendor, toolchain, or other worker input blocks reuse.
- S3 destination, account, region, profile, and reviewed helper hash must match the existing approved configuration. The caller identity check is account-level only; do not hardcode the IAM user ARN or mistake it for the Lambda execution role.
- A successful upload is not deployment. A deployment index is not readiness qualification. A readiness-history review is not approval to admit the main campaign.
- Never inspect, decode, export, upload, or dispatch the sealed reserve.

## Provenance

The previous S3 deployment recipe is `evidence/qualification/platform-group-allocation-v1/deployment/deploy_f3_eaa_generation_from_s3_v1.py`; its generation-specific constants, f3 qualification hash, f3 allocation-review receipt, and IAM ARN assertion must not be copied forward. The normal deploy-gate recipe is `refresh_f3_eaa_deploy_gate_after_deploy.py`; its f3/eaa constants must likewise be replaced with the generated plan identity. The prior readiness reviewer hard-codes 8 attempts and 16 JSONL records; the next review must count and bind the actual current prefix dynamically, including e760, rather than reuse those counts.
