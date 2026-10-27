# Dedicated sealed reserve control v3

Status: evidence-only candidate, pending independent review and a future explicit final root admission. No actual reserve data has been read or created by this preparation. V1 and V2 remain frozen with their original NO-GO reviews.

This is a dedicated launcher. Never launch it through `record_command.py`, the generic transport wrapper, or an ordinary shell wrapper that records raw stdout, stderr, elapsed time or billing. A future reviewed admission must bind the exact supervisor/helper source bytes, all listed prerequisite gates and action receipts, native source/build/qualification/auditor binding, frozen model, reserve order metadata, existing ledger baselines and the exact existence-aware nonreserve ledger map. `admission.pending.json` fails before production imports or data access. It is not an operational permit.

Four finite operations exist: capture (1..8 original worker attempts per slice), platform (zero worker attempts after all160 cells have measured feasible completion or native confirmed resource infeasibility), reconcile-worker (original typed response/artifact proof only), and reconcile-session (S3-only START/jobs/results/CLOSE/END protocol proof). Capture retains the original160cell,2conditioning,10retained,24attempt policy and global15584 ceiling. It does not resample or retry failed SQL. Every pending attempt blocks new capture. Session recovery may preserve exactly one proof-linked pending worker, then worker recovery can follow separately. It cannot permit unrelated pending records or fabricate an HTTP response. The native result validator checks each job proof; complete and partial evidence remain distinct. Zero-job closure requires a real private sealed dispatch guard.

All detailed operation output, fd1/fd2, DNS/metadata logs, worker proof and recovery protocol objects remain under a newly created sealed control directory. Public outputs contain only statuses, booleans, counts and hashes. Process-scoped privacy preserves original newly owned action/access/session-terminal records privately and publishes hash-linked clock-free records. Original native access provenance is preserved by calling the native event generator; timestamps are omitted publicly rather than replaced with zero. Private original bytes flush+fsync before a public hash link. Existing/nonreserve history is untouched. The actual admission callback/writer integration test checks that returned terminal-row SHA matches the persisted redacted row. INTEGRITY_ONLY access never unseals or consumes the reserve.

The original native worker/controller source, binary, gates and Invoke retry policy are unchanged. The staged metadata adapter uses the configured profile for metadata only. Session protocol recovery uses configured profile/account STS guard and finite S3 transport retries; it has no Lambda client. Source/gate/admission pins and protected nonreserve ledgers are rechecked after each successful operation. Owned ACKs retire on all exits, including failure after write/fsync; an unowned or modified ACK is preserved and stops work.

Synthetic verification uses isolated temporary trees only. The22-test suite covers native CellState completion over all160cells, zero-dispatch platform invocation, original-worker-only recovery and execution guard, related joint-pending ordering, strict complete/partial/zero-job native protocol validation, invalid dispatch/guard/HTTP206/range/truncated-body/END identity, body closure, exact nonreserve coverage and pending refusal, cached-module origins and sys.path restoration, ACK durability failure cleanup, source mutation rejection, and actual native budget/action/access/terminal privacy. Joint-pending orchestration isolates the protocol seam; the separate protocol tests execute the real native validator and admission writer. Gate/CLI fixtures are synthetic and do not establish cloud admission or actual platform completeness.

Final full-suite receipt: `969af2bbb81b4399904c081b9530c6ee` (22 tests PASS). Earlier failed fixture iterations remain in the action ledger. No native requalification is claimed.

Future direct interface, only after root reviews and creates a fresh concrete admission:

```text
<exact pinned Python environment> sealed_capture.py --root <capture-root> --admission <reviewed-manifest> --admission-sha <actual-sha>
<exact pinned Python environment> sealed_capture.py --root <capture-root> --admission <reviewed-manifest> --admission-sha <actual-sha> --apply
```

The first form validates only admission/source pins. Root must independently audit complete scientific prerequisites and current baselines before approving the second. No actual final admission or reserve capture has been made in this package.

The final feasibility correction uses native cell_terminal_states without fabricated successes: platform and capture terminal/noop guards require160 known terminal cells, count feasible and confirmed infeasible separately, and reject unknown or pending cells. An actual CellState158feasible+2OOMcap fixture passes;158feasible+2checksum-cap fixture fails. Previous V2 frozen bytes remain at the separate sealed-reserve-capture-v2 package and its history/pre-terminal-feasibility-fix directory.

V3 terminal capture returns a count/hash PASS without creating an ACK, calling the ordinary CLI or entering any SDK adapter when all160cells have known terminal feasibility. An exhausted UNKNOWN capture fails before ACK/SDK. The synthetic test checks both behaviors against the actual native CellState outcomes.
