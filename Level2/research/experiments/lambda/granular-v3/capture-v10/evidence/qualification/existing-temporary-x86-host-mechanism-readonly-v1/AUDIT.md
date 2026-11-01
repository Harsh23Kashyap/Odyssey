# Existing temporary x86 host route: historical proof and present gaps

Read-only, 2026-11-01. No SDK, lock, provision, SSH, secret/key contents, body/archive read or source/gate operation. No new coding. The fresh ranged action has failed and its conditional reclaimer must not run: a required SUCCEEDED recovery receipt does not exist.

## Concrete Edinburgh-account receipt found

`evidence/qualification/host-permission-dryrun-v1.json` records2026-10-20T18:31:38.756603Z:

| Field | Existing recorded value |
|---|---|
| Profile/account/region | edinburgh-shyam /356764711652 (IAM userharsh) /us-west-1 |
| Proposed image | ami-01dbf3752d494c32a, recorded Ubuntu24.04amd64 choice |
| Proposed instance | t3.small,count1 |
| Proposed tag | Name=harsh-granular-r10-qualification-only |
| Shutdown behavior | instance-initiated-shutdown-behavior=terminate |
| Actual operation | RunInstances **--dry-run**, return254, UnauthorizedOperation: no identity policy allows ec2:RunInstances |
| Resources created | false |
| Actual instance ID/address | NONE recorded by this attempt |
| Keypair/SSH private-key path | NOT configured/recorded in this attempt; no usable path recovered |
| Instance profile/SSM channel/security group | NOT configured/recorded in this attempt |
| Cleanup state | No instance created by this attempt; not a complete current non-Lambda inventory |

The receipt's encoded authorization diagnostic is not reproduced. This is concrete historical launch denial, stronger than merely denied Describe. It is not a fresh permission check today; current permission state remains unverified under this read-only assignment. No successful same-account launch or ready SSH/instance-profile channel was located in the bounded project qualification/build sources examined.

## Existing qualification route and honest historical state

Canonical journal preview `journal-compaction-preview-actual-v2/preview.md` lines3236–3280 records the user's prior approval for a temporary x86 qualification host, discovery/AMI/quota/pricing denials, then explicit dry-run action1045a84e15044e0a95d0bfd3d69a65e1 denied RunInstances. No EC2 resource or IAM change resulted. The actual native-x86 fallback was a private GitHub ubuntu24.04 workflow receiving a short-lived read link, not an EC2 instance. Workflow publication failed due to missing workflow scope; no runner job/result existed at that historical checkpoint. Temporary delivery secret removal fcaee1eb62f446eb8d7fffe95d77c7d7 and metadata-only absence verification5f9dae82ff3f46eea66d397b48793b65 were recorded. No secret value or private key was read here.

Existing source workflow `.github/workflows/edinburgh-granular-v3-x86-qualification.yml` is20minute ubuntu24.04, contents:read, downloads a specifically pinned old qualification bundle via a repository-secret read link, verifies SHA and exports qualification results. It is NOT a ready arbitrary VM-archive/in-region verifier. Current publication/runner capability was not checked and runner region is not proven us-west-1. Do not repurpose an expired URL or silently substitute that old bundle's identity.

Build artifacts under `evidence/build/qualification-host-v1/` include bundle-receipt.json, selected-files.sha256.json, s3-upload.json and canonical-s3-upload.json. They prove retained/uploaded qualification bundles, not an EC2 launch or remote VM archive verification. qualification-host-v2/build_qualification_host_bundle_v2.py similarly builds an execution subset. Existing Linux x86 memory-probe/no-NIC/QEMU/AL2023 fixtures are local qualification contexts, not AWS instance receipts.

`aws-ownership-reconciliation-v1/nonlambda-context.json` expressly says complete_current_nonlambda_inventory=false and points only to the failed EC2 dry-run plus temporary-secret absence. It cannot establish current termination of every unrelated host.

## Different-account historical access is not reusable authority

`.implementation/lambda-full-v1/Level2/research/experiments/aws/AWS-01-REAL-MODEL-VALIDATION.md` section12 reports Admin access in account921135845455 (userharsh-kashyap), including a pre-existing instance and a probe keypair immediately deleted; it expressly says no EC2 instances launched. This is a different account from the Edinburgh bucket/account356764711652. It supplies no specific reusable instance ID, keypair private-key path or instance profile for the present task, and grants no cross-account bucket access. Do not treat its Admin note as current Edinburgh permissions.

## Minimal truthful next decision

There is an existing **approval/history and bundle-delivery pattern**, but no currently evidenced working EC2 execution mechanism that can be invoked as-is. Before any root launch, the smallest genuine prerequisite is a fresh exact authorized RunInstances dry-run or evidence of an existing approved live host, plus explicit image/account/region/tag, bounded instance/lifetime/storage, owned cleanup, and a working S3GetObject/profile or narrowly scoped read-delivery channel. SSH requires an actual owned keypair and matching private-key PATH; none is supplied by this audit. SSM needs actual instance-profile/channel proof; none is supplied here. No guessed instance/key/role should be manufactured.

An in-region job could then full-GET the existing immutable archive, compute its full SHA/length and run the existing pinned streaming index decoder, uploading only small proof/action/output identities for independent review. A successful remote job would be new genuine evidence and must retain the failedMacGET/range history; it is not supplied by this audit. No launch recipe or new approval is invented. Existing in-region archive-auditor machinery may be another separately reviewed control-plane route, but its trace/session manifest and tar-index-decode capabilities must be checked before treating it as an arbitrary archive job.

Bounded source searches found no RunInstances/create-keypair/instance-profile launcher in current capture-v10 qualification/build scripts. Unrelated home/SSH files were not scanned, so “not recovered” is not a universal absence assertion. This audit stops without provisioning, credential prompts or new framework.

## Source/receipt pins

| Source/receipt | Bytes | SHA-256 |
|---|---:|---|
| `Level2/research/experiments/lambda/granular-v3/capture-v10/evidence/qualification/host-permission-dryrun-v1.json` | 1886 | `71dc3661c30c95d479df1e56f96d1a63a053a447e46695676207fb45db58b288` |
| `Level2/research/experiments/lambda/granular-v3/capture-v10/evidence/qualification/aws-ownership-reconciliation-v1/nonlambda-context.json` | 651 | `0d286b5093f029971783d155d9ee9d6d11f025fea304c86547a71e09ddb79493` |
| `Level2/research/experiments/lambda/granular-v3/capture-v10/evidence/qualification/journal-compaction-preview-actual-v2/preview.md` | 1192301 | `26d8034ca62758a0e85386f0693b4b6dd3c07756a5c84825538cc7071aefe26f` |
| `.github/workflows/edinburgh-granular-v3-x86-qualification.yml` | 9160 | `0cfbaf4f82497036895ed872cfd883125baac1e172a7582e83f0282d14993fc7` |
| `.implementation/lambda-full-v1/Level2/research/experiments/aws/AWS-01-REAL-MODEL-VALIDATION.md` | 37400 | `aa807dc98524d46c9a8c783284f494ee46ba70b304a7773492217330345b07fb` |
