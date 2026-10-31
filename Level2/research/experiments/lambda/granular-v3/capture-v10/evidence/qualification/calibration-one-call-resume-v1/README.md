# One-call calibration resume candidate

Staged source only. No production acknowledgement, future subject, approval, gate, cloud call or source change has been created. This implements the conditional recipe in stop-resume-conditions-v1.json (SHA-256 975844db4fec1496ff420517a90aece329699e65b3407a2d8a2f0f990835a55a); that document explicitly does not authorize resume.

Root must first prepare and independently review a real subject binding this exact runner, the recipe, unchanged original stop bytes, actual admitted epoch generation and manifest, original request/source/build/config/native equivalence and action/index evidence, current ordinary gate files and receipts, exact charged/carried/current state plus native budgets, and exactly `calibration --root ABSOLUTE_ROOT --limit 1`. Subject field names are the literal required set in validate_subject. native_state_sha256 hashes encoded(state), where state is the native_preflight object of charged_attempt_ids, carried_cell_ids, current_attempt_ids and budget. The separate real review must bind the exact subject SHA, max_new_attempts=1 and root_execution_only=true. No example success review is provided.

Future root-only command, after those actual prerequisites and review:

    python3 -B evidence/qualification/calibration-one-call-resume-v1/resume_once.py --root ABSOLUTE_ROOT --subject ACTUAL_REVIEWED_SUBJECT --review ACTUAL_REVIEW

The runner acquires the genuine native campaign lock before any acknowledgement and holds it through cleanup. It lends that same lock exactly once to ordinary campaign.main, preventing a second lock acquisition while keeping other ordinary campaign processes excluded. It does not call execute_attempt directly or modify run_block, current fatal guards, shared caps or auditor limits. All source/local/build/deploy/readiness/stress/platform requirements and the admitted native epoch view are checked against the actual future evidence. The recipe's controller bytes remain pinned, so this version fails if those native guards change.

A durable STARTED intent stores the exact reviewed subject, actual review, stop identity and initial calibration ledger before ACK creation. The acknowledgement's generation/block/limit/epoch fields are documentary because the native stop parser does not enforce them; the wrapper's lock, one ordinary CLI call and ledger checks enforce scope. A call may dispatch zero or one attempt. Normal auditor budgets and locked epoch admission remain native.

On ordinary errors or Python interrupts, finally archives exact observed ACK bytes, removes only the expected unchanged live ACK, fsyncs the control directory, verifies original stop unchanged and query ledger prefix plus at most one new dispatch, and records actual terminal outcome. Changed/missing ACK, changed stop or excess/prefix-changed dispatches fail closed and leave unfinished intent requiring separate recovery. SIGKILL cannot run finally: the next wrapper startup refuses both a leftover acknowledgement and any unfinished one-call intent. This does not alter independent invocations of the unrestricted native CLI; root must not run that CLI manually while a leftover ACK exists. Recovery is deliberately not automatic and this tool never removes the original stop.

The exact frozen zero-dispatch v2 reserve guard is loaded by hash. It rejects existing reserve ledgers using absence/symlink metadata only, denies reserve content opens and rechecks absence at native budget counting. It never supplies fabricated budget counts. No reserve evidence was opened during development.

Seven tests pass: actual native lock contention, durable intent before ACK, one call/dispatch, ordinary CLI exception cleanup, pending ACK/unfinished-intent refusal, ACK/stop/excess-dispatch tamper, actual subprocess SIGKILL and subsequent fail-closed restart, preflight-state failure before writes, plus pinned current native guard-source identity. Tests use isolated temporary roots and synthetic subjects only; they do not authorize future use. `--help` also passes without loading cloud clients.

    python3 -B -m unittest discover -s evidence/qualification/calibration-one-call-resume-v1 -p 'test_*.py' -v
