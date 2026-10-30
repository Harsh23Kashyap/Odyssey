Read-only AWS phase ownership reconciliation — staged, not executed

The default CLI imports no SDK, reads no authority files and prints pending status. Only root's explicit --capture-readonly route creates named-profile clients. No actual AWS call has been performed by the author. The module contains no AWS write/deletion API, S3 access, reserve-data access, EC2 API or GitHub API.

Read scope and authority

- boto3 Session is fixed to profileedinburgh-shyam/regionus-west-1. Standard STS identity must equal account356764711652 before the Lambda client is created. SDKtotal_max_attempts=1,connect5s/read15s; these are socket/retry bounds, not a hard wall deadline.
- ListFunctions pages are necessary to discover names; nonmatching function rows are discarded before collection/persistence or any per-function read. The first prefix has a boundary (exact harsh-lambda-granular-v3 or harsh-lambda-granular-v3-...), excluding v30 lookalikes. The second is harsh-lambda-v3-output-. No foreign function details/names are persisted.
- Read methods only: STS GetCallerIdentity; Lambda ListFunctions,GetFunctionConfiguration,ListVersionsByFunction,ListAliases,ListTags. No GetFunction/Code.Location or GetLayerVersion download URL is requested. Layer consumers are derived only from matching-function configs/allowed published-version responses.
- Manually bounded pagination uses MaxItems50,up to200pages,500matching functions,1000versions/aliases each. Repeated markers/duplicate page items/missing markers and item/page bounds produce typed incomplete results, never COMPLETE or absence authority. Published version and alias ARN identities are checked against the exact name/account/region. Missing published-version shape is not guessed.
- Permission-denied tags/versions/aliases are retained as typed gaps; known numeric saved versions are still checked using exact GetFunctionConfiguration qualifier. List denial never proves saved names absent. Historical prefix matches remain unresolved, not ownership-approved.

Persisted allowlist

The report includes function name/ARN/version,code SHA/size,memory,runtime,architecture,timeout,ephemeral size,layers,state/update status/revision,package type,handler and role ARN. Aliases retain name/version/weighted version IDs only. Tags are limited to campaign/source_freeze/build_manifest/worker_role/deployment_intent with format filtering. Environment, descriptions, arbitrary tag fields, CodeLocation,presigned URLs, error Message/raw body/headers are omitted. Safe failures retain class/code/status/request ID and internal guard code; the outer CLI suppresses raw SDK exception context so ordinary command logs do not expose its Message.

Seven saved subjects come from final-closure-ownership-v1/metadata-r1/cleanup-ownership.pending.json, exactSHAc1ae554ed0cadd831341b63d34708f7801c141cba7338dfbcaccf0413f120cb7. Two exact saved deployment indexes provide six main/output allowlisted configuration expectations (115868ff... and eafda36f...). These authorities and the executed source are rechecked before the final observation is saved. Saved auditor memory/runtime/source-tag completeness is explicitly unavailable unless separately supplied later; code/qualified ARN/version and applicable tag expectations still compare. Configuration or tag matches never become cleanup authorization.

Output is an OBSERVED_SNAPSHOT_NOT_CLEANUP_AUTHORITY. All cleanup_authorized flags remain false, and all-account layer-consumer completeness is explicitly NOT established because nonmatching functions are neither queried nor persisted. A fresh final ownership/consumer check after archive closure and exact root review remain required. If version enumeration is denied, do not infer no extra versions or use this tool to justify whole-function deletion.

Commands for root after independent source review

Default, no authority reads/SDK:

```sh
python3 -B evidence/qualification/aws-ownership-reconciliation-v1/capture.py
```

Explicit future root read-only capture, fresh direct-child output; use the pinned campaign Python environment containing boto3/botocore1.43.103:

```sh
uv run --offline --python /opt/homebrew/opt/python@3.14/bin/python3.14 \
  --with numpy==2.4.4 --with boto3==1.43.103 --with 'botocore[crt]==1.43.103' \
  -- python evidence/qualification/aws-ownership-reconciliation-v1/capture.py \
  --root . --capture-readonly \
  --output evidence/qualification/aws-ownership-reconciliation-v1/observed-r1
```

The output must not exist, including a dangling symlink. Partial/failure directories remain; select a fresh versioned directory for any later root-reviewed capture. The tool does not alter the saved seven-subject manifest or final cleanup package. Standard record_command may wrap this future root action; none was launched by preparation.

Synthetic tests and scope

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest discover \
  -s evidence/qualification/aws-ownership-reconciliation-v1 -p 'test_*.py' -v
```

Nine tests PASS in engineering actione0d084c2c2c44845b7fd50291d0b1674: account mismatch stops before Lambda,exactprofile/region/SDK1;function/version/alias pagination;denied visibility;truncation/marker repetition;strict filtering including v30;saved code/config comparison;secret-field/error suppression;default no reads and fresh-output guards. Only synthetic SDK/client responses were used. These tests are not live permission, actual AWS response-shape or resource-existence proof.

Non-Lambda context

nonlambda-context.json links only the existing root-checked EC2 permission dry-run receipt and canonical journal entries recording removal/absence verification of the temporary delivery secret. It contains no encoded authorization error or secret value. No EC2/secret enumeration is proposed or performed. These narrow historical receipts do not establish a complete current non-Lambda resource inventory.
