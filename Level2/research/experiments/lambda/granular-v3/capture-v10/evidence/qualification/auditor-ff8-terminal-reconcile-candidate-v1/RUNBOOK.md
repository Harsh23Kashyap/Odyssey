# Exact ff8 expired-session reconciliation candidate

Source-only adaptation of reviewed calibration-pending-session-reconcile-v2. Original session ff8fa07b-fff4-4d53-b9ba-6d715c7fef7d has two settled, locally verified jobs. Exact observed original END is EXPIRED_INSUFFICIENT_JOB_HEADROOM, succeeded2/failed0/next2; it is not CLOSED or a fresh successful invocation. All original session/query charges remain consumed with no refund.

Only changes are exact session/job/END/input pins, count3→2 labels/checks, and stricter zero-pending-query requirement replacing the older allowance for one ambiguous pending worker. Already-authorized presend resolution is preserved, never regenerated. No worker response/outcome is synthesized. No worker or auditor Lambda invocation is performed.

Root first runs the ordinary offline preflight under its qualified environment:

    python3 -B evidence/qualification/auditor-ff8-terminal-reconcile-candidate-v1/reconcile_terminal_sessions.py

It verifies the actual current frozen auditor source, backend binding, exact two jobs/outcomes/requests/receipts, immutable original END, ledgers and lock availability. This agent did NOT execute actual preflight, acquire actual lock or access AWS.

Root must obtain a new exact review with status ROOT_REVIEWED_AUDITOR_SESSION_RECONCILIATION and all fields checked by _validate_review from the ACTUAL preflight plan; additionally record this tool SHA/inventory identity. No proposed review is approval. Then root alone may execute:

    python3 -B evidence/qualification/auditor-ff8-terminal-reconcile-candidate-v1/reconcile_terminal_sessions.py --apply --review ACTUAL_REVIEW_PATH

Use existing pinned offline uv Python3.14/numpy2.4.4/boto3+botocore1.43.103 environment for both. Apply owns actual campaign lock and rechecks exact plan before and after six original-object S3 fullGETs: START, jobs0/1, results0/1, END. Existing byte caps, body/manifest/native audit-result/localreceipt validators, version/hash proof joins and finalledger checks are unchanged. New END must match actual observed c3cf original bytes. Only after all proof validation does existing analysis admission append OUTCOME/PARTIAL for original session; no new DISPATCH, no refund, no gate or cloud admission. Failure stays failure; do not retry query or reuse old2f2e review.

Six source/temp tests pass, including exact original END and malformedcount/status/source refusal, targetjobs/manifest/pending guards, preserved original bytes and download caps, and AST equality of unaffected validators. They do not substitute for genuine six-object proof. Original v2 template and all historical evidence remain immutable. Current source modules and all ledgers/gates are unchanged.
