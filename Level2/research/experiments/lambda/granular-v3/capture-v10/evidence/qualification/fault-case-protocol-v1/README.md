# Source-conditioned fault error protocol

Evidence-only candidate. Existing measurement-fault-context-v1, its pending templates, active controller/native sources and gates remain untouched. No actual fault, campaign ledger, reserve artifact or AWS request was inspected or executed.

The exact error policy comes from pinned `qualification.qualify`, the controller's existing postqualification identity suffix and the native fault injection. It is not fitted to failure observations. The six deterministic policies are:

| Case | Exact expected qualification errors |
|---|---|
| checksum_mismatch | [] |
| input_corruption | [] |
| storage_guard | [] |
| incorrect_reference | [] |
| missing_object | [] |
| reference_hash_mismatch | [PROVENANCE_REFERENCE] |

Failed-query status, incorrect result, archive completeness and trace completeness are separate native qualification flags; they do not themselves append an identity/timer error. The worker preserves original_identities before fault mutation. Only reference_hash_mismatch changes the effective expected reference identity to zeroes, then publishes those effective identities; comparing them with the original controller request produces exactly PROVENANCE_REFERENCE. The other injections preserve identities. Incorrect_reference changes the loaded result oracle after its original hash was verified; it changes correctness without changing the declared reference identity.

Trace_cap and collector_sink_failure require a source-conditioned selector, not a single unconditional list. `trace_reader.IdentityAudit.finish` reports identity consistency independently from `index.complete`. A truncated prefix can contain no Parquet identities or contain consistent ones, yielding identity_complete=true despite trace_complete=false; another prefix may cut an identity group, yielding identity_complete=false. The controller appends TRACE_IDENTITY_COVERAGE_INVALID only when native query_success is true and the independent trace identity audit is not complete. The precise selector is:

| Native query_success | Independent trace identity complete | Exact errors |
|---|---|---|
| false | true | [] |
| false | false | [] |
| true | true | [] |
| true | false | [TRACE_IDENTITY_COVERAGE_INVALID] |

Both selector inputs must be present with boolean types. The identity audit must come from the original downloaded auditor job result, validated by the native result validator and exact original request/source/manifest binding. Original observation.trace_identity_coverage must equal that independent result. Both recorder cases require byte_verification_complete=true, trace_integrity_status=INCOMPLETE and trace_audit.complete=false. NOT_RUN, ERROR, missing/malformed identity evidence or a changed proof stops. Nonrecorder cases require full verified bytes and COMPLETE trace status; the new selector does not exempt their traces.

`fault_case_protocol.py` never reads qualification_errors to choose a policy. It first validates downloaded job/result proof bytes and original source/request binding; then selects the exact policy from case/query/identity facts. It recomputes the original native qualification, adds only the existing controller identity suffix, requires exact equality with the frozen selected policy and saved errors, then calls the existing fault_contract.classify. All existing expected failure predicates, platform/cleanup/original identity checks, reference effective identity handling, benchmark_sample=false and full/partial wire requirements remain. Unexpected helper/provenance/timer/parser/archive errors are not added to an allowlist.

The minimal integration is staged separately under candidate/. The copied fault supervisor moves classification after its existing strict fullGET audit returns, feeds the independently saved job/result documents to the selector and requires the exact static eight-case POLICY in the reviewed baseline. The copied pending baseline builder fills that static policy, never reviewer/status approval. No source or baseline has been installed. Integration requires a new reviewed context generation with these exact protocol/supervisor/builder bytes and renewed package/index pins; copying this patch into the frozen context without renewal is not authorized by this candidate.

Six tests passed77a0211276234c46963bf7c099c123e7. They exercise all eight cases with actual qualification.qualify, controller.validate_fault_outcome and archive_auditor_session.validate_audit_result; both recorder cases across the independent query/identity truth table; unexpected helper error/original identity/predicate mutation; NOT_RUN/missing identity/proof tampering; exact baseline protocol rejection of broadened or error-derived policies; and source ordering of the staged proof-before-classify integration. Synthetic timestamps and stage values are fixture data only. No measured fault success is claimed. The initial fixture-binding failure remains in its action receipt.

`source-protocol.json` pins the exact native/Python source definitions and records the complete policy. Root and peer review must confirm the source closure and candidate integration before any fault baseline is admitted. No user question or arbitrary observed-error learning is needed to fill this source-defined policy.
