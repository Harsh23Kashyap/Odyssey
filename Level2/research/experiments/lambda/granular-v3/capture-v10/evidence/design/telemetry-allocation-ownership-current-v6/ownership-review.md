# Current finite telemetry ownership review

**Status:** read-only source review recorded; not runtime qualification, admission, combined 64 MiB proof, or a physical RSS limit.

This review is bound to source freeze `1f9c308dd76e21cac6206e57ce91d3a978158faa35f459c6c9ea84c127a7948f` and build manifest `aa591fec9af9082f813bf0d35f499d15d5a060e872332d36c1ee28cc3fc8cdf3`. The v5 finite review covered 26 files: 25 are byte-identical to the current freeze, while `crates/granular-trace/src/lib.rs` changed from `20bcf78f…` to `2c010040…` and was inspected for this version. All nine files in the referenced v4 DataFusion metric review are byte-identical to the current freeze. The exact per-file mapping and prior review JSON hashes are in `ownership-review.json`.

## Changed metadata path

The compact `MetadataKey` representation preserves live key validity and text ordering on inspection: live keys must be UTF-8 and no longer than 512 bytes; keys up to 64 bytes are inline; longer keys retain validated bytes in the fixed recorder arena. `Eq`, `Ord`, and `Borrow<str>` all compare the same string view. Historical deserialization continues to retain keys longer than 512 bytes through the compatibility `Owned(String)` representation, and serialization still emits ordered JSON object keys.

`metadata_ref` enters the worker allocation scope. It formats into a fixed stack buffer, counts serialized JSON bytes before retaining them, writes the bounded payload to the recorder arena, and uses an allocation-free byte comparison for an exact duplicate. A semantically equal but differently serialized replacement can enter the `serde_json::to_value` fallback inside the allocation scope. Changed replacements cumulatively reserve control bytes; arena allocations are monotonic, so replaced key/value blocks remain consumed until arena drop. This is conservative for resource use and can fail capture before the final live map alone would exhaust its budget.

Long keys now create an `Arc` around their arena block. The retained value also uses `Arc::new`. Both operations are within the method's allocation scope, but `Arc::new` has no fallible `try_new` path here. The arena has typed exhaustion handling; this review did not force or establish the runtime behavior of a scoped global-heap denial at an Arc allocation. The control ledger's conservative overhead is a policy charge, not an exact allocator or RSS measurement.

The legacy `event(name, Value)` API receives a caller-owned `Value` before its internal `metadata_ref` scope starts. Its call-site construction is therefore outside that scope unless the caller separately scopes it. No production callsite of this legacy wrapper was found in the inspected worker source; direct `TraceContext::event` calls are distinct fixed-record events. Generic `Serialize` implementations may also allocate internally, within the active scope only when called through the worker allocator.

## Scope limits

This is a finite ownership review of the prior reviewed file set, its hash delta, and the changed metadata implementation. It is not a global allocation-site audit. Lambda runtime event deserialization and response transport, native and dependency allocations outside the reviewed ownership mechanisms, and physical RSS are not proven to fit the 64 MiB policy. A pressure result of `BACKPRESSURE_TIMEOUT` is a protocol/pressure outcome, not evidence of allocator denial or heap exhaustion. Runtime qualification remains pending.
