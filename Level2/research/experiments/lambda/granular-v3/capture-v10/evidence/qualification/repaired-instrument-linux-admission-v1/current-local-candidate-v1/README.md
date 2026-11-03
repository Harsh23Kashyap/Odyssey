# Current local candidate validator

This namespace is a source-only route, not an issuer and not a gate update.
It deliberately never emits `PASS` or writes the canonical receipt.
The only success-shaped output is `READY_FOR_INDEPENDENT_REVIEW_NOT_ISSUED`; final
receipt application remains a separately reviewed operation through the
official campaign validator.

## Input schema

The input JSON has `schema: current-local-candidate-input-v1`, `identity` pins
for the SHA-256 of the current freeze, build manifest, worker package, and
telemetry layer, and `categories`. Each of the eight local categories has
`reports`, a list of `{path, sha256, bytes}` bindings. The validator hashes
the files itself and checks required report semantics. The Q6 category also
requires a `q6-current-build-identity-map-v1` report. Archive identity
requires a closure JSON whose members are also locally hash-bound; each
`raw_archive` member must have FULL_OBJECT / full GET proof and a restoration
key. The validator reports all missing/mismatched categories as PENDING.

The expected category IDs are the eight local requirements in
`requirements.json`, excluding `cloud_admission`. Cloud readiness,
deployment, and main dispatch are separate gates.

This schema is intentionally not inferred from the existing collector's
presence/hash inventory. That inventory is provenance input only. No input may
claim category completion solely by setting a status or boolean.

## Run

After all actual outputs and archive proofs are present, use the recorded
source-only command form:

```sh
python3 -B python/record_command.py --why 'Validate reviewed current local evidence candidate; no canonical write.' --   python3 -B evidence/qualification/repaired-instrument-linux-admission-v1/current-local-candidate-v1/validate_candidate.py   evidence/qualification/repaired-instrument-linux-admission-v1/current-local-candidate-v1/candidate-input.json
```

A PENDING result is expected until all actual evidence exists. Do not use test
fixtures as a qualification candidate. The validator never evaluates or alters
the cloud-admission requirement.


## Actual control bindings

The fresh_controls category includes four run_bindings in addition to its
report rows. Each binds a report path, runner receipt, preparation receipt,
host guard receipt, private QCOW file, and QMP path file. The validator checks
the four successful VM records, distinct host guard PIDs, QMP sockets, and
private disk file identities, plus actual worker/helper PID and start-tick
pairs. Namespace PIDs may be reused between separate guest runs; PID
inequality alone does not establish VM freshness.

The Q6 category consumes the q6-current-build-identity-map-v1 report and
independently checks its three current/build/fixture binary rows and local
archive, receipt, and FULL_OBJECT proof. Archive identity requires a closure
JSON whose members hash-bind all evidence reports and current
freeze/build/package/layer artifacts. Each raw_archive member must bind a
separate proof file containing the matching key, byte count, SHA-256, and
FULL_OBJECT full-GET verification, with a restoration key.


## Typed fault evidence

The `failure_teardown` category requires one corrected TRACE_CAP output and one COLLECTOR_SINK_FAILURE output, plus per-run runner, matrix, fixture-source, and independent assessor action bindings. The validator checks the exact current fixture hash, expected typed fault, intentionally incomplete trace/index, settled incomplete receipt, retained workspace audit, complete worker/helper teardown, and `PASSED_DIAGNOSTIC_ONLY` assessor result. A failed prefix-retirement attempt is not eligible. The copied `candidate-input-partial-v2.json` binds the two corrected terminal runs and leaves only `archive_identity` pending; it remains a partial candidate, never a qualification result.
