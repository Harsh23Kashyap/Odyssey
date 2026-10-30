Exact saved-response recovery candidate

This separate executor is staged for the original f3c7b052-a658-4c60-9a31-5c7aca28761b calibration response. It never retries a worker invocation. It calls the unchanged native resolve_attempt FINAL_INVOKE_RESPONSE path and retains original saved controller timing. The original 7346ad8c CLOSED19 auditor must first have an actual native COMPLETED terminal with its established 40-object/19-job fullGET proof. Missing proof refuses before SDK creation.

From capture-v10, after that actual evidence exists:

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -B evidence/qualification/calibration32-final-response-recovery-v2/recover.py --prepare-terminal ACTUAL_ROOT_RELATIVE_TERMINAL_EVIDENCE --terminal-sha ACTUAL_SHA --output evidence/qualification/calibration32-final-response-recovery-v2/plan.pending.json
```

Preparation writes PENDING_ROOT_REVIEW, never approves itself. Root must inspect the exact source, original terminal proof and returned ledger snapshot, preserve the pending document, and create a distinct reviewed document with status ROOT_REVIEWED_EXACT_FINAL_RESPONSE_RECOVERY. Every other field remains identical.

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -B evidence/qualification/calibration32-final-response-recovery-v2/recover.py --review evidence/qualification/calibration32-final-response-recovery-v2/plan.reviewed.json --review-sha ACTUAL_REVIEW_SHA
PYTHONDONTWRITEBYTECODE=1 python3 -B evidence/qualification/calibration32-final-response-recovery-v2/recover.py --review evidence/qualification/calibration32-final-response-recovery-v2/plan.reviewed.json --review-sha ACTUAL_REVIEW_SHA --apply --output /ABSOLUTE/CAPTURE/evidence/qualification/calibration32-final-response-recovery-v2/apply-r1
```

Apply may charge/invoke at most one new qualified auditor session, after the actual charged native DISPATCH. SDK Invoke retry count must be one. All worker ARNs, the original auditor session ID, repeated invocations and uncharged sessions refuse. No automatic retry, budget refund, ACK, gate publication or source installation occurs. The campaign lock spans recovery; shared-budget locks cover snapshots and admission without enclosing native calls that reacquire them. The existing reviewed transport context retains cap9 owner provenance, bounded complete-object transport retries and control publication checks. AWS pre-dispatch disk floor stays48GiB.

If native OUTCOME becomes durable but auditor close fails, the original exception and close-error evidence remain; terminal.json reports durable outcome and forbids repeating this executor. A charged auditor that fails before Invoke also requires separate reconciliation. No cleanup deletes these artifacts.

Offline tests:
```sh
PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest discover -s evidence/qualification/calibration32-final-response-recovery-v2 -p 'test_*.py' -v
```
Ten focused tests cover the exact Invoke guard, worker/old-session/uncharged/duplicate/SDK-retry refusal, ambiguous error no retry, root-review refusal and no-import pending default. Real pinned runtime/helper imports were separately exercised without SDK calls. These tests do not establish successful native settlement, AWS behavior or actual original-session reconciliation. Independent source review and root actual offline preparation/preflight remain required.

V2 also invokes the established validate_nonreserve_session on the original19 proof, validates the exact owner-resolution row, binds/rechecks the reviewed receipt SHA and limits both raw-ledger append deltas to the one permitted native terminal/new-session pair. Native terminal retry refusal is tested using real controller.resolve_attempt with SDK trapped; this does not simulate an entire live close failure.

The inherited nonreserve validator hardcodes readiness in exactly two scope literals. V2 preserves its pinned source and executes a separate function with only those literals changed to calibration/block ledger; source occurrence guards enforce the narrow adaptation. The initial direct-call preparation failed closed and wrote no pending plan. Prior reviewed bytes remain under history/pre-calibration-validator.
