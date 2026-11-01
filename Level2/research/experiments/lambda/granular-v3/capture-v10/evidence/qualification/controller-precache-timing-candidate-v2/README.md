# Controller pre-cache timing candidate v2

Status: source-only candidate for independent review. V1 is preserved unchanged.
The current controller source and live calibration state were not modified.

## Candidate provenance and change

`candidate.py` contains the complete `execute_attempt` function extracted with
Python AST source locations from `python/controller.py` at the source hash in
`INVENTORY.md`. The sole semantic edit moves the existing cache call and exact
48 GiB guard into the active timing scope, creates the timer before those guards,
and sets operation to `invoke_including_cache_predispatch_v1`. The exact unified
diff targets `python/controller.py` and is in `EXACT-DIFF.patch`.

The candidate retains the complete post-guard request, admission, budget, durable
DISPATCH, SDK, payload drain, response persistence, settlement, and SDK-error
handling body. The guard threshold and error text are unchanged.

## Test evidence

Run at the capture-v10 root:

```sh
python3 -m unittest discover -s evidence/qualification/controller-precache-timing-candidate-v2 -v
```

Result: 4 tests passed. The harness AST-extracts and executes the actual candidate
`execute_attempt` function, with real `ControllerTimings` and action helpers writing
to temporary directories. Dependencies are explicit seams: remote cache module,
disk usage, request builder, budget assertion, settlement, and a fake SDK client.

Covered outcomes:

- Cache failure records FAILED cache and parent intervals, seals timing, and leaves
  no request, DISPATCH, or SDK call.
- Low free space retains a successful cache interval and FAILED parent interval,
  seals timing, and leaves no request, DISPATCH, or SDK call.
- Success asserts request, budget, durable DISPATCH, one SDK call, and settlement
  in order, alongside controller timing order through payload drain and persistence.
- SDK failure performs one SDK call, leaves the appended DISPATCH pending, writes
  `controller-error.json`, seals timing, and does not retry.

These tests replace cache traversal, budget evaluation, SDK, and settlement with
test doubles. They establish function ordering and local durability plumbing; they
do not qualify the production validator, native parity, actual budget policy,
actual settlement, AWS behavior, or performance. No native/source/body validator,
real cache traversal, reserve inspection, SDK invocation, or query was performed.
No test failures occurred.

## Qualification before any future installation

V2 is not installed and is not authorization to install. Before integration, review
the patch against the current source, complete full-source qualification and freeze
with exact source/config hashes, establish native validator parity, independently
review the candidate and regenerated artifacts, then renew every affected gate.
The live calibration batch remains untouched.
