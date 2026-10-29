# Exact durable-response recovery executor v3

STAGED, not executed. V2 and its original apply-r1 evidence are preserved. No ListVersionsByFunction exists in v3. Resume reads the exact numeric Version from durable create-response and checks full expected function ARN/name/config/package and intent description before any live exact-version GetFunctionConfiguration. Fresh creation saves its response before the same exact-version wait. Missing/ambiguous response refuses forever for that intent; it cannot infer version1 or recreate. Active/Successful live config and all expected source/build/intent tags are mandatory. No Invoke, PublishLayer or policy change.

Only the exact old v2/apply-r1 is accepted outside the new v3 package. Its original1769 intent/create-response, approval, both-names-fresh record and existing archive receipts are SHA-pinned before AWS. Original files are never replaced. New metadata and second-function intent/response are exclusive creates. Re-upload/fullGET prerequisites remain unchanged and all old proofs remain retained. Strict same spec/approval pins continue to prevent nonce/name changes.

A completed saved metadata row is compared to newly validated live metadata while excluding ONLY configuration.ResponseMetadata (new request IDs/HTTP headers); the prior full raw row is returned unchanged. This keeps idempotent resume possible without rewriting historical raw request metadata. All actual function/config/tags fields still compare exactly.

Five isolated tests pass: exact version singlecreate/resume with changing SDK RequestIds; missing/ambiguous/wrong response; live tags mismatch; lostack without response no recreate; fulltwofunction SDK1 workflow+resume without ListVersions. Full workflow archive/issuer are mocked; v2 actual import/fullGET/issuer seam evidence remains separately scoped. No actual metadata qualification or AWS claimed.

Root offline preflight command:

```
PYTHONDONTWRITEBYTECODE=1 python3 evidence/qualification/output-role-deploy-executor-v3/deploy.py --approval evidence/qualification/output-role-deploy-executor-v2/root-approval-r1.json
```

Only after independent review and current calibration settled, root can separately add `--apply --output evidence/qualification/output-role-deploy-executor-v2/apply-r1` to recover original intents. This document is not that operational admission.
