# Combined measurement and fault context v2

Evidence-only successor; pending independent/root review. This package combines the reviewed `measurement-fault-context-v1` plumbing with the reviewed `fault-case-protocol-v1` candidate. The source packages remain unchanged. No live baseline, ACK, invocation, gate, AWS request, or active-source change is created by this package.

The combined context retains calibration (48 cells, 2 conditioning plus 3 retained, cap 8), overhead (320 cells with the same treatment policy), and faults (16 cells, one worker attempt per slice, at most 2 new analysis sessions). Global ceiling 15,584 and analysis ceiling 1,536 remain fixed. The source-conditioned fault policy is the exact eight-case map pinned in `fault-source-protocol.json`; it is checked against independent auditor evidence after strict full-GET validation. Partial trace cases keep byte verification separate from trace completeness and never become benchmark samples.

Both builders publish only pending files inside this package. The measurement builder keeps the reviewed gate and counter snapshot checks. The fault builder fills only the fixed source-derived error map, then uses the same pending snapshot checks. Neither approves a baseline. The supervisors require a separately reviewed baseline, exact source pins and current predecessor gates before operational imports or actions. Reserve paths are checked for existence/symlink only; an existing path stops before reading. No reserve rows or outcomes are imported into counts.

## Offline tests

Run from the campaign root:

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s evidence/qualification/measurement-fault-context-v2 -p 'test*.py' -v
```

This replays the 45 reviewed measurement-context tests, six source-conditioned protocol tests, and two v2 combined-package origin/CLI integration tests (53 tests total). The tests use synthetic temporary roots and mocks; they do not read live ledgers or access AWS.

## Pending baseline and supervisor commands

After all required predecessor gates are current and this v2 package has independent review, prepare calibration metadata:

```sh
python evidence/qualification/measurement-fault-context-v2/prepare_measurement_baseline.py --root ROOT --block calibration --output evidence/qualification/measurement-fault-context-v2/calibration-r1.pending.json
```

Root reviews the exact pending bytes, counters, pins and remaining attempt/session budgets, then creates a separate reviewed baseline in this same package. Read-only preflight and any separately reviewed apply use that reviewed file and its exact SHA:

```sh
python evidence/qualification/measurement-fault-context-v2/measurement_supervisor.py --root ROOT --baseline evidence/qualification/measurement-fault-context-v2/calibration-r1.reviewed.json --baseline-sha SHA
```

Use `--apply` only after the preflight result is reviewed. Each apply remains bounded to eight attempts including conditioning. Repeat the same builder/supervisor sequence for overhead after the ordinary calibration and platform-calibration gates are current.

For faults, prepare the source-conditioned pending policy and current snapshot:

```sh
python evidence/qualification/measurement-fault-context-v2/prepare_fault_baseline.py --root ROOT --output evidence/qualification/measurement-fault-context-v2/fault-r1.pending.json
```

The root-reviewed baseline must retain the exact eight-case map. Then preflight with:

```sh
python evidence/qualification/measurement-fault-context-v2/fault_supervisor.py --root ROOT --baseline evidence/qualification/measurement-fault-context-v2/fault-r1.reviewed.json --baseline-sha SHA
```

Only a separately reviewed preflight can precede an explicit apply. One apply invokes at most one unattempted fault cell; ambiguity, missing proof, unknown errors, or ledger/session changes stop the slice. Neither the fault protocol nor this package creates or advances a campaign gate. After all phases, use only ordinary campaign gate commands and only when their native prerequisites pass.
