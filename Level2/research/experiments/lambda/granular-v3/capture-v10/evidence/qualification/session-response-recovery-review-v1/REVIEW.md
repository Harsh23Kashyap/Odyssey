# Missing auditor Invoke response: independent recovery review

Session: `ae812e30-e50a-489e-a9c7-8c71a257f80f`. V6 run: `808153f9-0650-4cde-80f1-e3a6516e1321`. Read-only local inspection only; no AWS calls, terminal append, ACK, active-source/gate changes or reserve reads.

## What the local evidence establishes

The analysis ledger contains one charged DISPATCH for this session and no terminal row at inspection. Registry and budget both contain exact jobs 0 and 1:

| Job | Worker attempt | Cell | Local worker outcome |
|---|---|---|---|
| 0 | adace5ad-5727-4ffc-81ef-85443f0fe1e9 | Q1-sf1-m10240-n2 | OUTCOME, benchmark_eligible=true |
| 1 | b8731b38-cc9b-4662-9518-9b2c3f368d0c | Q18-sf10-m10240-n2 | OUTCOME, benchmark_eligible=true |

The client `_wait_end` validates the END schema/source/counts, then joins its Invoke thread. If `_invoke_result.response` is missing, it raises `SESSION_END_WITHOUT_LAMBDA_RESPONSE`. `_invoke_once` records only an exception type on an ambiguous Invoke error and never retries. This failure does not erase the worker outcomes or prove the auditor never ran. It also does not establish HTTP 200, ExecutedVersion, absence of FunctionError, response-body bytes or an invocation transport duration.

## Existing allowed recovery path

The pinned `reconcile_terminal_sessions.py` is already designed to reconcile charged, nonterminal sessions from immutable S3 evidence without another Lambda invocation:

1. Prepare and root-review a plan bound to current analysis/query/job registry/budget/binding identities. Require no pending workers and no competing controller; lock campaign and preserve source ledgers.
2. Full-GET START, each job and result, END. Verify whole-object lengths/hashes, exact source/package/runtime binding, contiguous charged jobs, manifest/request/cell/input identities, existing worker OUTCOMEs and local trace-auditor receipts, ANALYSIS mode and non-reserve scope, verified results, complete trace/identity audits and matching END counts/audit request IDs.
3. Recheck the complete plan after GET. Only if every check succeeds, write immutable terminal evidence with `status=ROOT_RECONCILED_CLOSED_SUCCESS`, `terminal_status=COMPLETED`, actual local `observed_utc_ns`, explicit local-time boundary, zero worker/auditor invocations, full-GET proof objects, query refs and pre-append ledger hash.
4. Call the existing terminal-admission `_record_terminal(session_id, 'OUTCOME', 'COMPLETED', evidence_path)` exactly once. The dispatch stays charged; no refund or new worker query is authorized.

Thus **OUTCOME / COMPLETED** is legitimate when it means **independently reconciled closed successful session from durable protocol evidence**, not “we recovered an HTTP success response.” Preserve an explicit invocation-response availability field/description as unavailable in any separate recovery report. Do not fabricate client-style `lambda_status_code=200`, `lambda_executed_version`, payload hash or HTTP success.

The old failed action and V6 stopped terminal remain immutable. The recovered terminal is a new evidence-backed state transition; it does not rewrite those failures. Resume only remaining readiness cells after independent proof review and exact new baseline.

## Validator compatibility

The V6 `validate_nonreserve_session` accepts the recovered protocol-evidence shape and verifies source/job/result/ledger/full-GET scope. Its query ledger is specifically readiness, appropriate for these two jobs. The auto-terminal validator in `audit_auto_terminal_sessions.py` expects client-authored HTTP success fields and cannot validate this recovered evidence unchanged. Use the reconciled-evidence path rather than adding fake fields to satisfy the wrong schema.

The existing generic reconciler lacks the supplemental START auditor-source/audit-request checks previously identified during stress review; the independent V6 scope validator provides those checks after reconciliation. Before considering the batch accepted for continuation, require that strict scope proof and exact query-set coverage, rather than only an END object.

## If durable evidence is insufficient

Missing/mismatched/partial jobs, failed result, inconsistent END, wrong source/request identity, mutable/torn ledger or transport-only evidence must remain unresolved and stop further invocation. Do not classify COMPLETED merely because END exists; do not classify FAILED_DEFINITE or proven nonexecution merely because HTTP response is lost. The admission API permits other terminal categories only with the corresponding definite evidence. No worker requery or auditor reinvocation is needed or authorized by this review.

## Provenance

`source-identities.json` records the exact local source and ledger hashes read for this decision. Ledger hashes are inspection snapshots and may later change by a legitimate reviewed terminal append. This document itself does not assert that remote START/jobs/results/END have been fetched or validated; root performs that separate S3-only action.
