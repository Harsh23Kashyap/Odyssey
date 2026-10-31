# Calibration historical platform scope candidate

This is executable staged code, not an admission packet. No production source,
ledger, gate, deployment or permission is changed.

`build_platform_scope(root, records, current_attempt_ids, joins,
telemetry_integrity, current_environment_status, native_scope)` separates three
sets: every charged dispatch, the 201 original proof-backed scientific attempts
in 37 completed cells, and the fresh runtime's attempts. The exact historical
205-dispatch prefix, every referenced proof's bytes, original owner policy and
canonical unknown resolution are checked. Current joins and telemetry must cover
all dispatches exactly once before the current subset reaches the native
`platform_completeness_scope` calculation.

The caller must first run the independent full epoch binding validator, derive
current IDs from the actual native deployment cohort, and pass the pinned native
platform function and environment records for that current cohort. This adapter
cannot establish current deployment identity, environment scope authenticity,
fresh qualification, live budget, source closure or invocation admission. It
must not be used alone as a gate. Original proof references are read and bound,
not a replacement for the full original replay chain run by the epoch loader.

The original owner-accepted transport ambiguity remains `REQUEST_ID_UNKNOWN`.
It has no invented request ID, REPORT, runtimeDone, success or definite
nonexecution. Its charge is retained and it never becomes a scientific sample.
`all_recorded_platform_complete` therefore remains false. The new separately
named current-runtime result can be true only for a nonempty current cohort
passing the existing native requirements. Other historical excluded attempts
remain listed and are not waived by the owner ambiguity exception.

Native integration must preserve these distinct fields and must not map the
current-runtime result back onto the old all-recorded claim. Main block admission
still requires the independently reviewed epoch, every current failure guard,
all charged attempt limits, and source/build/deployment/qualification gates.

Validation: nine tests cover actual original prefix/201 proof references,
current REPORT and runtimeDone failures, unknown misclassification, exact evidence
coverage, pending invocation and unclassified suffix rejection. Actual historical
reference validation does not dispatch or contact AWS.
