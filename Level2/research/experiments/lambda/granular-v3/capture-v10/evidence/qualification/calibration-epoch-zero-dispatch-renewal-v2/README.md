# Native zero-dispatch renewal v2 with reserve-content protection

This wrapper lives outside production source. It does not replace native run_block, synthesize successful captures or alter original attempts. Default inspection is offline. Root-only --apply runs the genuine native callbacks and can make live AWS configuration/archive reads, but three pre-dispatch layers and a transport guard forbid Lambda invocation.

The final source context is pinned: actual source4e8948db..., build227b0c33..., issued canonicaldc4f6dba... and all managed Python/config metadata. The normal native deployment-generation cohort is recomputed rather than trusting old success counts. Readiness requires all 40 cells complete; stress requires 14 complete plus two native CONFIRMED_INFEASIBLE_IN_CAPTURE cells. Pending, recorder-fatal, identity/correctness failures stop unless the exact existing native archive-only exception validator proves the original excluded case. No exception is broadened.

Observed local validation:

- Four focused tests passed: help/no writes; exact ledger snapshots and dispatch counting; changed-ledger/new-attempt rejection; all runtime guards block before effects and restore original methods.
- Actual native offline readiness inspection passed with 41 current-cohort terminal IDs, 40 completed cells, zero dispatchable cells, original deployment/source identity preserved, and the single exact original archive-only exclusion retained. This inspection made no AWS calls and wrote no gate.
- Stress is validated with the same native cohort/state/feasibility callbacks at inspection/apply. The earlier current-context local state replay established 18 original terminals, 14 complete cells, two confirmed resource-infeasible cells and zero dispatchable cells; no stress apply has been executed by this implementation agent.

Inspection commands, safe before/after actual fresh deployment:

```sh
python3 -B python/record_command.py --why 'Test zero-dispatch renewal guards and ledger equality without AWS.' -- python3 -B evidence/qualification/calibration-epoch-zero-dispatch-renewal-v2/test_zero.py
python3 -B python/record_command.py --why 'Recompute native current readiness cohort and prove there is no query work; no AWS or gate writes.' -- python3 -B evidence/qualification/calibration-epoch-zero-dispatch-renewal-v2/renew_zero.py --block readiness
python3 -B python/record_command.py --why 'Recompute native current stress cohort and proven terminal resource classifications; no AWS or gate writes.' -- python3 -B evidence/qualification/calibration-epoch-zero-dispatch-renewal-v2/renew_zero.py --block stress
```

Only after actual fresh `deploy --deployment-purpose calibration` has completed and its normal deploy gate contains the exact new-generation index may root execute the reviewed apply commands. Use the existing pinned SDK environment for apply, because live native callbacks require boto3/botocore. For example, substitute the exact executable/environment already used by the campaign:

```sh
python3 -B evidence/qualification/calibration-epoch-zero-dispatch-renewal-v2/renew_zero.py --block readiness --apply --review <actual relative review JSON>
python3 -B evidence/qualification/calibration-epoch-zero-dispatch-renewal-v2/renew_zero.py --block stress --apply --review <actual relative review JSON>
```

The actual review must have status BOUNDED_GO_FOR_NATIVE_ZERO_DISPATCH_GATE_RENEWAL_NOT_QUERY_ADMISSION and bind exact pins_ref and tool_ref, each with relative path, bytes and SHA-256. The packet creates no review. Apply takes the ordinary campaign lock, validates launch gates and actual fresh-generation deploy-index output, and requires current readiness before renewing stress.

During the real native callback:

1. controller.execute_attempt raises at entry, before request/attempt/DISPATCH work.
2. controller.append_jsonl refuses DISPATCH and SESSION_DISPATCH rows before append.
3. SessionClient._start_session raises before auditor budget/session dispatch.
4. Botocore BaseClient refuses every Lambda Invoke, InvokeAsync and InvokeWithResponseStream operation before transport. Read-only configuration calls remain native.

The wrapper snapshots readiness/stress/calibration query ledgers and the four explicit auditor session/job ledgers before and after the callback. Reserve ledger paths undergo only existence/symlink metadata checks; reserve contents are never opened. Snapshot byte lengths/SHA/counts are stored as immutable action outputs so future appended audit ledgers do not invalidate this gate. Mutable auditor ledgers themselves are deliberately not gate inputs. The selected query ledger remains a normal native gate input/output. On any callback failure the after snapshot is still preserved; no gate is marked.

Actual result acceptance requires state CAPTURE_COMPLETE, new_attempts exactly zero, the correct completed/exhausted counts and byte-for-byte unchanged protected ledger snapshots. The native run_block output and validation artifacts become the real action receipt. mark_gate supersedes only the selected gate with history retention, then require_gate validates it. Runtime guard changes are process-local and restored in finally/context exit; no production source is modified.

Normal cache maintenance may read/register/archive evidence and perform local cache operations. A cache hold, authentication failure or unexpected work causes a failed/paused renewal, not a hidden query retry or a copied success. Inspect that exact result and its ledger snapshots before trying again.


## V2 reserve guard correction

V1 excluded reserve from snapshots but genuine native shared_budget_summary can traverse related campaigns and count reserve ledgers. V2 closes that actual path. Before default inspection and before apply launch/native callbacks, it derives the same campaign_roots set and exact native ledger_path(root,'reserve') for every root. It uses only lstat metadata and rejects a ledger that exists (even empty), a ledger symlink or a symlink in its ancestry. It never opens a reserve ledger to decide whether it is empty.

Inside the complete protected scope it guards native _dispatch_count, native/archive assert_readable and reserve access-audit appends. It also rejects reserve-content opens through builtins.open, io.open/Path.open and os.open. This closes a file-created-after-preflight race: the native counter rechecks absence, and direct content open is denied independently. These guards cover protected reserve/sealed-reserve components across all roots, not just the current campaign. It does not fabricate a zero count: absent reserve goes through the real native _dispatch_count, which naturally returns zero without opening a file; ordinary ledger budget counts remain native and unchanged. An appearing ledger stops renewal.

Nine focused tests passed (four original guard tests plus five reserve-specific tests). Negative fixtures prove an existing reserve file and a related-root symlink are refused before native budget can open them. A race fixture creates an empty ledger after guard entry and native shared_budget_summary is still blocked before reserve open. Direct builtins/io/OS opens are denied. A positive fixture executes the actual native shared_budget_summary, counts one ordinary dispatch and genuinely absent reserve as zero.

Actual project metadata-only validation passed for all 11 configured campaign roots: all 11 reserve ledger paths were absent. Zero reserve files were opened and no AWS call was made. No v2 apply or gate write has been performed by this implementation agent. V1 remains unchanged as historical evidence; its earlier review must not be reused for v2.
