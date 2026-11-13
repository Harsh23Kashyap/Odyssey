# Bounded recovery of read-only auditor polling transport failures

Status: proposal only; frozen source unchanged. Owner delegates routine engineering decisions; no scientific, budget, or reserve exception is proposed.

Evidence: overhead controller sessions16732 and35383 terminated on botocore ConnectionClosedError in SessionClient._get_json while polling a result or END object. Benchmark final responses were already saved. Attempt22206e83 was reconciled without reinvocation; attempt7a162eee is undergoing the same existing exact-response protocol. These are not ambiguous benchmark invokes.

Chosen scope: add a dedicated bounded read-only polling helper called only by _proof_for_assignment for its result and END GETs. Keep _get_json's existing one-call fail-fast contract and tests unchanged. Do not add retries to START/admission, Lambda invoke, object PUT, immutable write readback, credentials, authorization, malformed responses, JSON, length/size, hashes, identity, auditor failures, or benchmark failures.

A polling read may make at most three total GET attempts for recognized botocore connection/stream transport exceptions. Check the existing job deadline before a retry; backoff uses the existing injected clock/sleep and cannot extend that deadline intentionally. An individual existing HTTP call still has its configured timeout. Exhaustion raises the original typed error. Successful 404 retains its current meaning, and full response parsing/integrity checks remain mandatory. Never treat a transport error as absence. Preserve typed local transport diagnostics without credentials or reserve object identities; evaluate sealed-mode diagnostic handling before implementation.

Alternatives: repeated controller restarts preserve safety but consume process conditioning and large startup time; SDK-global retries expand scope into admission/write ambiguity and are rejected. A polling-only helper is the smallest change matching the observed fault.

Validation: scripted transient errors then valid result, exact attempt bound, deadline/backoff exhaustion, non-retryable auth/404/malformed/identity failures, streaming-body transport failure, body closure, unchanged immutable PUT/START/invoke behavior and original null-response suite. Run complete applicable controller qualification before any frozen source activation. Independent review must assess retry scope, deadline, reserve confidentiality and whether normal engineering authorization suffices. No deployment or query dispatch until all normal source/freeze/build/admission gates pass.

Admission remains separate from candidate tests. Preserve all prior charges, global15584, overhead2291, every per-cell cap, Q18 reviewed-unavailable dispositions, and the reserve denial. Future scientific failures still require their own review. No new source deployed or benchmark retried by this proposal.
