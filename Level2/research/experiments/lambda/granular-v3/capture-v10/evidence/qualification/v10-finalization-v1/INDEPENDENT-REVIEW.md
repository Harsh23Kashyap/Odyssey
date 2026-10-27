# Independent review: V10 46-to-47 test delta

**Disposition:** The narrow source delta is acceptable for the pending evidence package. No operational admission follows; V10 remains pending actual worker recovery, full-GET audit, and root-frozen counters/pins.

## Reviewed delta

The runner changed from the previously reviewed SHA-256 `b82ad5c0410d446e2ffdd16a1f7e427914e8029fee2abade93e6f7d49c101204` to `d4d1d97eb048709e91fb4dbb73999bdb8ab080c2542f2b00d618dd86fdc30d0c`. The source diff adds one optional `ROOT_RECONCILED_CLOSED_SUCCESS` worker-proof branch to `validate_worker_recovery_audit`.

That branch requires exactly one actual analysis DISPATCH and OUTCOME for the session, loads and validates the original terminal evidence and all saved full-GET bytes with `validate_terminal_proofs`, and requires the supplied report to equal the original terminal evidence exactly. It derives the recovered query IDs from actual job refs, requires the fixed recovery attempt among them, validates each actual readiness dispatch/outcome as eligible, applies strict `validate_nonreserve_session`, and checks charged job-registry rows against the full-GET job manifests. The branch does not synthesize or append an OUTCOME.

The added test uses an existing root-reconciled terminal proof and its saved object bytes, validates the optional branch without fabricating an HTTP response, and rejects a changed source-manifest identity. The diff adds one test method; the existing synthetic-status negative tests remain.

## Verification

- Independently reran the pinned offline V10 suite: **47 tests passed**.
- Revalidated the previously saved zero-job proof against the current validator. The original proof SHA-256 remains `0b0453ed23cf5ae1437de029aa076a9223144f12c337337c721ed378f433066b`; the three saved objects total 916 bytes and pass current strict validation.
- Confirmed the proof's exported validator source still hashes to the recorded prior source SHA-256 `b82ad5c0410d446e2ffdd16a1f7e427914e8029fee2abade93e6f7d49c101204`. The optional worker-proof branch does not alter the zero-job validation path.

## Remaining pending state

`continuation-review.pending.json` still has null counters and pending proof pins. The operational baseline remains withheld until the recovered worker outcome/audit and actual settled counts are available. `candidate-identities.pending.json` still records the prior runner SHA and 46-test count; refresh that evidence when freezing the 47-test candidate.

## Hashes

| Artifact | SHA-256 |
| --- | --- |
| Current V10 runner | `d4d1d97eb048709e91fb4dbb73999bdb8ab080c2542f2b00d618dd86fdc30d0c` |
| Added test source | `bdad6a52cad23e31c9c3cdbae7d60f72f306a90080059b636174a8b0f35a15c3` |
| Runner 46-to-47 diff | `fda2c5a0fffb142be8f97398c6047445f3a01eeac91aa2041e6b1cbca0aac67e` |
| Test 46-to-47 diff | `febca6d06f66fc098bd663f829c8b4bcbe388f3e411c92744766d5de366a2276` |
| Existing zero-job proof | `0b0453ed23cf5ae1437de029aa076a9223144f12c337337c721ed378f433066b` |
