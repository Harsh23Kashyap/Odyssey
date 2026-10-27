# Read-only diagnosis: durable jobs, missing auditor HTTP response

Session: `ae812e30-e50a-489e-a9c7-8c71a257f80f`.
V6 run: `808153f9-0650-4cde-80f1-e3a6516e1321`.
Status: diagnosis only; no AWS calls, query reruns, ACKs, source/gate mutations or terminal appends by this review.

## Observed evidence

The readiness child failed at controller.run_block final closure → close_auditor_after_partial_outcome → SessionClient.close → _close_and_terminalize → _wait_end, with `SESSION_END_WITHOUT_LAMBDA_RESPONSE`.

The analysis ledger has the already charged session DISPATCH and no terminal at inspection. Registry and job budget agree on exactly two assignments:

| Job | Worker attempt | Manifest SHA-256 |
|---|---|---|
| 0 | adace5ad-5727-4ffc-81ef-85443f0fe1e9 | ec8859e14efb0243375d56c0f7356365abd57ed87a0d9d618269dfaf1006eb50 |
| 1 | b8731b38-cc9b-4662-9518-9b2c3f368d0c | 319b4092a3b548b059fd49bb7cd7ebafb7ee69f96980fcebaa5d88971ac3dcaf |

Root independently verified both workers have durable fully eligible outcomes; this review does not reinterpret the failed CLI as a failed query. Do not invoke either worker again.

## Exact failure meaning and uncertainty

`_close_and_terminalize` writes/read-verifies immutable CLOSE.json, then calls `_wait_end` before terminal admission. The raised error occurs only after `_wait_end` obtained END and passed its schema/session/runtime/code/status/count/error-code checks, joined the HTTP invocation thread, and found no `self._invoke_result['response']`. Thus positive END evidence existed during closure; durable query/job evidence and missing invocation transport response are distinct.

`_invoke_once` updates response only after reading its Payload. Any exception in Invoke or payload drain stores only its type name in ephemeral `_invoke_result['error']`; this thread field is not persisted by that path. Therefore disk receipts do not establish the precise transport exception subtype, nor whether missing response arose in Invoke versus payload drain. Preserve uncertainty; do not invent HTTP200, ExecutedVersion or a specific ReadTimeoutError.

The unsuccessful action and original traceback remain historical evidence. Existing default job-status file contained no rows for this session at inspection; registry+budget+per-query artifacts and independent remote protocol validation are the applicable recovery inputs.

## Safe existing recovery path

Use the already pinned tool:

`evidence/qualification/stop-resume-current-auditor-v9/readiness-sweep-v1/reconcile_terminal_sessions.py`

1. Run its default **offline preflight**. It enumerates the exact pending nonreserve analysis session set; requires no pending workers, matching job registry/budget with contiguous job numbers, no reserve sessions, and available controller/shared locks. It binds current analysis/registry/budget hashes and auditor binding SHA.
2. Root creates an immutable review with schema_version1, status ROOT_REVIEWED_AUDITOR_SESSION_RECONCILIATION, exact session_ids and analysis_ledger_sha256/job_registry_sha256/job_budget_sha256/binding_sha256 from that actual preflight, main_campaign_admitted false. Do not reuse an older reviewed set/hash.
3. Root may run the same tool `--apply --review <actual-reviewed-path>` through its approved authentication/DNS environment. It performs bounded S3 fullGETs only, never Invoke. It locks the campaign and rechecks exact source ledgers before networking and again before any terminal append.
4. It validates START, each job wrapper/result and END against the frozen auditor source/runtime/code, actual assignments and local worker request/outcome/trace receipt. Successful closed counts, contiguous job numbers, correct ANALYSIS mode, full object SHA/length and matched request/result identities must all pass. Available disk must exceed its2GiB guard; object cap4MiB, overall8GiB. If any proof is missing/invalid, it stops without terminalizing the set.
5. It writes separate `ROOT_RECONCILED_CLOSED_SUCCESS` terminal evidence with zero worker/auditor invocations and local reconciliation time, then calls existing admission._record_terminal(...OUTCOME,COMPLETED...). This schema explicitly records source manifests, fullGET objects, job refs and ledger-prefix binding. It does not assert the missing Lambda HTTP response.
6. Validate the new session terminal with the recovered-session proof path, preserve the prior CLI failure, recheck all worker/session counts, retire any owned ACK and prepare a fresh bounded continuation baseline. Do not run auto-terminal validators that demand SessionClient lambda_status_code200 against this distinct root-reconciled schema.

No new CLOSE write is required by this tool: the controller already attempted it. The tool validates closed protocol objects; it does not resubmit jobs, reexecute queries, or erase old attempts. Any unresolved S3/protocol evidence remains a stop requiring investigation.

## Interface recipes (not executed here)

```text
python evidence/qualification/stop-resume-current-auditor-v9/readiness-sweep-v1/reconcile_terminal_sessions.py
python evidence/qualification/stop-resume-current-auditor-v9/readiness-sweep-v1/reconcile_terminal_sessions.py --apply --review <fresh-root-review.json>
```

Use the project's pinned offline Python environment and authorized live AWS session only for the second command. The review must be based on current actual preflight output.
