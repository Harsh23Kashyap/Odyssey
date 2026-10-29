# Exact original calibration auditor session reconciliation

STAGED ONLY. No AWS, Lambda invocation, analysis terminal append or worker resolution has been performed by this package author.

Target original session `2f2e9de9-9d58-4b16-97eb-7a575bc85241` has exactly three already accepted Q3/SF1/M3072/N1 jobs. The separate fourth worker `9a538fe3-9ff1-4a94-9c04-08c21a48120c` remains pending with ConnectionClosedError and no saved HTTP metadata/response. Its exact request/error and every three-job outcome/request/trace-receipt/artifact-index are bound. No absent log/object is treated as execution or nonexecution proof. Original worker ledgers are never changed.

Root already fetched actual END: `EXPIRED_INSUFFICIENT_JOB_HEADROOM`, next_job_number3, jobs_succeeded3, jobs_failed0. V1 CLOSED-only stage is preserved and must not be applied to this expired END. V2 requires this exact END byte hash and reason. It retains every original job/result/request/trace/native validator check, modifying only END acceptance and truthful terminal fields. It would append native analysis OUTCOME with terminal_status PARTIAL, evidence session_end_status exactly EXPIRED_INSUFFICIENT_JOB_HEADROOM, session_end_closed false, and job_integrity_status ALL_THREE_ORIGINAL_JOBS_VERIFIED_COMPLETE. It never writes CLOSE or labels session COMPLETED. Original three success worker outcomes remain unchanged.

## Root execution sequence

Run from capture-v10 in the pinned offline Python environment, no concurrent controller. `prepare_scope_plan.py` already created scope-plan.pending.json using local-only scope and lock checks; this is NOT the full source qualification preflight and grants no operational admission.

1. Independently inspect source/diff/identities, tests and settled-job-inputs.json.
2. Run `python -B evidence/qualification/calibration-pending-session-reconcile-v2/reconcile_terminal_sessions.py` to perform original archive.verify_sources plus complete binding checks and current offline plan. Preserve stdout in a normal action receipt.
3. Root creates a fresh review with status ROOT_REVIEWED_AUDITOR_SESSION_RECONCILIATION, schema_version1 and main_campaign_admitted false, binding every plan field, especially observed_end_sha256/status, settled_job_inputs_sha256, calibration ledger SHA, all original analysis/job/binding hashes and exact pending worker request/error. This review must come from root; package does not self-approve.
4. Only root then runs the same source with `--apply --review <fresh-review-path>`. It takes the existing campaign lock, revalidates exact plan, performs finite S3 GETs of original START, all three jobs/results and exact END, validates native audit results and local receipts, rechecks source ledgers, writes exclusive terminal evidence and calls existing admission._record_terminal for this same session as OUTCOME/PARTIAL.
5. Audit the one new analysis terminal and unchanged worker ledger/charges. Pending worker remains unresolved; do not start a new worker.

Maximum fetched JSON object4MiB; whole-operation8GiB; local free guard2GiB; original three-job session only. These are evidence-only caps, not query allocations. All package files are separate; active source/gates/ACK remain untouched. Tests cover exact local scope/unchanged worker ledger, changed request/error/outcome/archive/END, extra pending worker, crossed job, newly appearing HTTP response, exact expired reason/counts, and AST preservation of the original fullGET validator except declared terminal semantics. No actual remote result parsing has yet occurred in this package.

See transport-ambiguity-assessment.json for the requested non-mutating duration-only resolution assessment. See future-worker-artifact-recovery.json for the exact native positive final-object path; it is guidance, not a proof and not executed. Do not include authorization tokens or credential values in any receipt.
