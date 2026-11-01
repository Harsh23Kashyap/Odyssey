# Independent source review: original model-proof recovery candidate

Status: **bounded source GO for a separately reviewed exact plan/root approval; actual execution remains UNRUN.** Read-only review only. No SDK call, heldout/reserve read, lock acquisition, recovery run, or producer-file change occurred.

## Reviewed source and evidence

Candidate inventory `model-original-proof-recovery-candidate-v1/inventory.json` hashes/sizes for README.md, recover.py, source-identities.json, test-receipt.json, and test_recover.py all matched the current files. The inventory is explicitly `FROZEN_SOURCE_ONLY_NOT_APPROVAL`. The test receipt records nine synthetic tests passed, zero SDK calls, no actual heldout reads, and native branch untested. Read README, complete recover.py, complete test_recover.py, source-identities.json, test receipt, plus `python/actions.py` `campaign_lock`/`run_action` implementation.

## Source findings

- Plan/config/source refs use exact field sets, bounded bytes, SHA256 re-read, stable stat identity around read, fixed campaign/account/region/profile, and exact required source-ref paths. Inventory and typed recovery rows bind bucket/key/version/SHA/length/role/attempt/reason. Duplicate/conflicting inventory identities, duplicate selections, and source hash drift refuse.
- Remote key is constrained to configured bucket and campaign artifact-prefix with a slash boundary; reserve/sealed locators, malformed versions, unsupported roles, wrong identity, oversize objects, and path traversal/symlinks are rejected. Original local path is checked for safe scope; it is not overwritten.
- Capacity is bounded at 4,096 items, 64 MiB/object, 256 MiB total, and a >=160 MiB reserve, with preflight free-space check and per-chunk headroom check. Reads stream in <=1 MiB chunks. GET uses ExpectedBucketOwner, exact VersionId when non-null, and checks HTTP 200, RequestId, RetryAttempts=0, ContentLength, returned version, final length and SHA.
- Staging is exclusive-create; file and directory fsyncs are used. Promotion uses same-filesystem exclusive hardlink, verifies promoted content, removes only the staging link, and writes durable receipts. Existing target refuses. Errors retain partial data and FAILED receipt without retry/resume. No JSON reconstruction or remote mutation/deletion is present.
- Actual CLI binds plan and distinct root-review JSON; review must exactly bind status, plan ref, and tool ref. SDK import/client construction occurs only after execute+review check; STS account is checked; SDK max attempts is one. `campaign_lock` is nonblocking and wraps the action callback; `run_action` records actual argv and hashes/snapshots supplied inputs.

## Limits and gate

This is a **source review only**, not proof that a real recovery plan, root approval, native action, SDK GET, or actual original proof exists or passes. The synthetic tests use tiny fixture objects/fake S3 and do not exercise the real SDK/native branch, production filesystem capacity, full source-body/native admission, or hostile concurrent-process behavior. Inventory requires the selected original identity already be represented by a reviewed inventory row; missing inventory authority is not inferred. Execute only if a separately prepared plan and exact independent root review are genuinely reviewed and bound; preserve the candidate's own prerequisite for campaign lock/native action. Do not treat this report as approval or execution authorization.
