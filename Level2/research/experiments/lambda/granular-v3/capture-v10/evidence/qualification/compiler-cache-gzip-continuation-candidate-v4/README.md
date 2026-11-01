# Bounded two-failure MAIN continuation V3

FROZEN_SOURCE_ONLY_NOT_APPROVAL. No actual SDK, operational lease, plan preparation, original compiler body hash, deletion, query retry or installed change. V1 and failed transactions remain immutable. Root and independent reviewer must approve source, then root separately prepares/reviews exact current outer and executes. No source GO is asserted by this packet.

## Exact history

Pins original38ca failure via V1 source c206647... and ed318fa068e946a18b868c20b83ba723 terminal faa4d8a1d654c495794720f378c107d3e658228bb5fa541e0e1ebb6569e07837. Actual STARTED/terminal/schema/status/error/argv/input/time/root-review/INTENT/FAILED joins required. Both failures stay FAILED and neither's absent recorded outputs is represented as membership.

1049 historical entries:928 original38ca proofs copied unchanged through ed318 CARRY, plus121 ed318 fresh completions928..1048. Each binds original per-file refs, original failed-action origin and historical timing attribution; fresh_transfer_performed=false in NEW action. Full prefix vectors and encoded/original remote/EOF/CRC records checked, not counts alone. New current action outputs own CARRY records only. Prior root reviews and exact old outer remain pinned; no past approval is reused as new permission.

Incomplete1049 STARTED has no DONE; retained12,503,174B spool06fc38968fc3403419b6a78011d3180fbefbbcfd1d1e44f349b63b69a6d007d9 is pinned and never reused/deleted. Original443,974B spool795232... also stays unchanged. Audit d789f87066ed70c912a40433fc1139370998d1205f77e8af66f751a786940743 is evidence only, not permission. Neither unknown PUT execution nor its stage is inferred from incomplete state.

## Bounded host transport

Remaining594 objects1049..1642 get NEW spools. Genuine lock/full1643 original-body/source/protected135/noACK/compiler+batchedlsof validation BEFORE SDK remains. Per-file source/body/protected/quiet and pinned gzip codec345795/basef208 remain. No monkeypatch of codec or source validator. Each spool<=257MiB,1MiB buffers,160MiB reserve; old spools count naturally against actual free space.

SDK automatic retries disabled by pinned clients. Explicit deliberate recovery caps3PUT+3GET TOTAL/object, not3x3; GET counter never resets across PUT; shared global max3564 S3 object operations. These are HOST-preservation calls only, no Lambda/attempt/cap/budget change. STS account check is separately journalled and not an object operation; credential-provider internals are native SDK behavior, not fabricated per-object requests. No Lambda or Delete API.

Every explicit PUT/GET has durable STARTED before the call and outcome with actual known request ID/status/retry metadata, error class, elapsed and GET bytes-returned/partial-byte availability/close status. No exception text/tokens/auth parameters recorded. Successful GET metadata comes from actual observed response, not a fabricated literal. Failed partial response retains its actual header request ID where available even if transport exception has no response. An unobserved value remainsNone/availabilityfalse. SDK-retry observation nonzero aborts. PUT operation SUCCEEDED means the exact handled conditional request branch completed (HTTP200 OR explicit412);412 is not written-object success and requires full GET.

Transient allowlist: known connection/timeout/stream/protocol exception classes, HTTP429/500/502/503/504, and specifically observed premature encoded EOF/length from a partial GET.403/other nontransient SDK errors,409, unknown exceptions, decoder RuntimeError, corruption, overrun/trailing/CRC/hash/header violations abort AFTER failed outcome is durable.404 only proves object absent at that GET, never prior PUT nonexecution; another bounded conditionalPUT may follow. No silent retry, no reuse of partial bytes. Each GET restarts from zero and closes its body. No sleep/backoff policy or guaranteed eventual success is claimed.

After ambiguous transient PUT, a fresh complete GET may yield PUT_UNKNOWN_OBJECT_FULL_GET_VERIFIED: PUTrequest_id=None, error class retained in PUT outcome, GET's actual request ID owns integrity evidence. This proves bytes at GET time, NOT execution of prior PUT. ConditionalIfNoneMatch prevents overwrite; known200/412 proofs keep explicit branch. These semantics align root's official-source note4ca1d6da...; no S3 write success is invented.

## Completion and reclaim

New terminal requires exact1643 vector:1049 historical+594 bounded fresh, operation count<=3564, post source/protected/history/oldspool checks. Full remote integrity is encoded+original SHA/length/EOF/CRC from unchanged pinned decoder through explicit Observer adapter. Each raw response Body is wrapped for observation, not bypassed. Original files stay until separate actual proof review and root reclaim review.

Reclaim validates genuine new SUCCEEDED native action/STARTED/argv/inputs/time/output joins, every historical origin/ref and each new operation STARTED/outcome path/output/count/global serial ID. Unknown PUT IDs cannot be fabricated. Successful final GET must have exact observed bytes, response ID, HTTP200/retries0 and body close completion. All operations before success remain included; repeated PUT allowed only after404. All1643 fresh local body/source/liveness checks precede deletion; per-file durableSTARTED/quiet/immediateidentity/unlink/fsync/DONE retained. Partial reclaim manual only; oldspools preserved. No floor restoration promise.

## Future root CLI

After independent source review only:

python3 -B evidence/qualification/compiler-cache-gzip-continuation-candidate-v4/continue_cache.py --prepare-plan evidence/qualification/compiler-cache-gzip-continuation-candidate-v4/<NEW_OUTER>.json

Prepare binds metadata/source refs, not full original body validation or SDK. Inspect --plan-ref '<ACTUAL_REF_JSON>' also rehashes old spools/history, no SDK. Preserve root review EXACT fields status ROOT_APPROVED_EXACT_MAIN_TWO_FAILURE_BOUNDED_PRESERVE,outer_plan_sha256(SHA canonical compact sortedJSON LF),tool_ref. Then same --plan-ref plus --review-ref '<NEW_ROOT_PRESERVE_REVIEW_REF>' --preserve --transaction-relative evidence/qualification/compiler-cache-gzip-bounded-continuation-transactions/<NEW_ID>.

Separate reclaim review fields status ROOT_APPROVED_EXACT_MAIN_TWO_FAILURE_BOUNDED_RECLAIM,tool_ref,outer_plan_sha256,plan_ref,preserve_review_ref,preservation_terminal_ref,preservation_action_terminal_ref. Reclaim CLI uses --reclaim --preservation-ref '<ACTUAL_COMPLETE_TERMINAL_REF>' with distinct --review-ref/newtransaction. No actual refs/IDs/approvals are minted here. Existing mutation must settle first.

## Tests

python3 -B -Werror -m unittest discover -s evidence/qualification/compiler-cache-gzip-continuation-candidate-v4 -p 'test_*.py'

16 tiny -Werror tests PASS. Unknown PUT→GET integrity, partialGET→newwholeGET,404→conditionalPUT,3+3 bound/global cap, exhaustedspools/failure journals, fatal403/decoder/integrity refusal, actualGETmetadata, forgedPUTID/ref tamper and all1049 mixed historical origins/tamper covered. Tests use tiny fakeS3 and in-memory historical metadata, no real failedproof/spool/body or native lease. Existing complete-vector native consumer and full actual preserve/reclaim are source-implemented but UNRUN; current tests do not claim actual final1643nativeaction. Development transient-classifier patch initially had a syntax typo; corrected before final test pass, not a relaxed guard. Source read-only dependency import pin check performed separately; no native validator run.

## V3 measured PUT metadata correction

Frozen V2 inventory3d3e359315cebaf5103b86eb0e57736f9ed690e0d65474580a87d5417baaa689 is preserved, not reviewed execution authority. V3 introduces a transparent PutObserver, forwarding the original request and returning the original response unchanged. Every PUT outcome now retains actual response/error HTTP status,requestID availability,RetryAttempts; known200/412 requires OBSERVED RetryAttempts exactly0. Missing known-success retry metadata isNone and fatal, not default0. Nonzero observed retry aborts. Retains legacy conditional semantics/checksum validation. Unknown transport response metadata staysNone; source SDK policy is disabled retries but no missing field is claimed measured. Final reclaim verifies known-PUT observation against actual outcome fields. GET already uses observed response metadata. Transient allowlist/fatal403/decoder RuntimeError/integrity failure tests retained. Added measuredPUT/missingRetry/nonzeroRetry negatives;14tests pass. No original/SDK/lease/actualplan operation.

## V4 narrow GET metadata enforcement

V3 remains frozen with independently reproduced missing-GET-RetryAttempts source finding. V4 adds only symmetric pre-success GET observed HTTP200/RetryAttempts exactly0/nonempty RequestID check, retaining actual missingNone in a FAILED outcome and aborting without another GET. Nonzero observed retry also aborts after durable failed outcome. Both missing/nonzero cases close the body and retain original/spool. Added two tiny regressions. All retry caps/provenance/codec/consumer/guards unchanged; fullnative/cloud unrun.
