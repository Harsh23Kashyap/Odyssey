# Overhead/fault V5 pre-execution audit

Read-only source and ordinary ledger inspection. No validator, SDK, native lock, gate check, subject preparation or approval was executed. Stress application is still running according to parent; all fifteen prerequisites must become genuinely current before preparing an operational subject.

## Existing CLI

From capture-v10, using a fresh exclusive output INSIDE the frozen runner directory:

```sh
python3 -B evidence/qualification/overhead-fault-bounded-resume-candidate-v5/runner.py prepare --root "$PWD" --block overhead --limit 20 --output evidence/qualification/overhead-fault-bounded-resume-candidate-v5/ACTUAL_NEW_SUBJECT.json
```

`20` is an example bounded choice, not approval. Accepted typed limits are 1..50. Use `--block faults` for a separately prepared faults batch. Preparation takes the genuine campaign lock and reserve count-only guard, checks clean prior transactions and full native preflight, and creates canonical JSON exclusively (runner.py128–132,162–166). No SDK session_clients are reached by its AST prefix. Output-directory identity is part of the frozen runner: do not move the runner or write subject elsewhere.

Root must independently review exact newly prepared bytes and issue a distinct JSON with status ROOT_APPROVED_EXACT_GENERIC_OVERHEAD_FAULT_BATCH, subject_sha256 of canonical encoded subject, exact command, block and integer max_new_attempts. Then:

```sh
python3 -B evidence/qualification/overhead-fault-bounded-resume-candidate-v5/runner.py execute --root "$PWD" --subject ABSOLUTE_NEW_SUBJECT --review ABSOLUTE_DISTINCT_ROOT_REVIEW
```

Execution repeats every context hash and compares full native state/budget/ledger/gates before intent and ACK, then invokes campaign.main exactly once under the borrowed genuine lock (runner.py133–151). These commands are procedure only, not execution authority.

## Current accounting and constraints

- overhead: exists=False, bytes=0, rows=0
- faults: exists=False, bytes=0, rows=0

The inspected ordinary ledgers contain no records: zero charged attempts, zero pending DISPATCHes, and no recorded fatal/ambiguous outcomes IN THESE TWO LEDGERS. This does not certify global or auditor settlement or future preflight. Config defines overhead320 cells/cap8/conditioning2/retained3 (maximum2560 charged calls; minimum1600 absent failures/process resets); faults16 cells/cap1/conditioning0/retained1 (maximum16). These are cell ceilings, not available shared/global budgets. Current shared remaining budget must come from fresh native preflight, not arithmetic here. CellState consumes all DISPATCHes, refuses pending calls, and never replenishes cap on failure (controller.py169–227).

Required fifteen native gates (runner.py13): verify-local, freeze-source, build, references, forecast, inputs, input-heads, deploy, readiness, stress, platform-readiness, platform-stress, operator-mapping, calibration, platform-calibration. Current source03ce/controller e97 and canonical797/build e313 static pins remain required. Generic runtime must be8e/223b, never calibration4e/227b (runner.py153–160). No repin is needed merely because these current gates renew; prepare only once all pass. Later gate or budget changes invalidate the prepared state.

Original STOP must exactly match pinned source context. ACK must be absent; all prior calibration namespaces through V5 and overhead/fault V1–V4 must have terminal.json (runner.py49–58). Transactions actually use overhead-fault-bounded-batch-v4 despite source packet V5: preserve that intentional existing namespace. SIGKILL leaves unfinished intent/ACK for recovery; do not rerun. Changed ACK is archived but retained, original STOP must remain byte-identical, and new dispatch IDs cannot exceed reviewed bound (runner.py60–95). Native prefix runs source/generation/cohort/pending/fatal/recorder checks up to BEFORE session_clients; native pauses are converted into review-required refusal (runner.py104–115). Ordinary campaign execution subsequently retains cache, resource, SDK readback and audit checks.

## What can be done now

No independent local implementation or source successor is needed. Prepare exact distinct root review templates as documentation only if useful, choose bounded block/limit, and wait for genuine stress/platform-stress plus all other fifteen gates. Do not pre-create actual subject or approval. Root should retain the actual source review of runner V5 and genuine invocation receipts. After each batch assess terminal/ACK/STOP, ledger settlement and cell caps before another fresh subject; faults cap1 leaves no automatic retry allowance. This audit makes no gate/admission or failure-free completion claim.
