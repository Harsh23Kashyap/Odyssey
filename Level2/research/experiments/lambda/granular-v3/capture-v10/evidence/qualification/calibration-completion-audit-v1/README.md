# Read-only calibration completion audit

The native controller can return `CAPTURE_COMPLETE` after all cells are terminal,
including cells whose attempt caps were exhausted. This tool therefore audits
actual retained-success coverage rather than interpreting that label as 48
successful cells. It issues no gate, admission, mutation or SDK request.

```text
python -B audit_completion.py --root CAPTURE_ROOT
```

JSON goes only to standard output. Root can archive it through the normal action
recorder. Inputs are the explicit calibration order, calibration ledger, original
historical bindings and the current native epoch loader's finite references.
The tool never asks to unseal or reads reserve or confirmation measurements.

The order must contain exactly Q3/Q6/Q9 × SF1/2/5/10 × memory
1769/3072/6144/10240 × N1: 48 distinct correct cell identities. Historical proof
reconstruction uses the exact pinned v4 adapter. The real native
`load_admitted_epoch` is attempted; it must succeed before current completion can
be claimed. Otherwise the report says `NOT_ADMITTED`, retains the exact error,
and reports original historical coverage separately, with current retained
counts and scientifically complete counts unknown.

For an admitted epoch, all native states, current identities and all charged
attempts must match. Each current cell needs exactly three retained successes;
the admitted native state validates the two successful conditioning observations
in the same process before retention. Process resets can mean more than two
conditioning observations across an attempt history; their count is reported
rather than incorrectly requiring exactly two total. Historical complete cells
retain their original three-success proof. No old conditioning is credited to
a fresh runtime.

Statuses distinguish missing/unattempted, incomplete conditioning or repeats,
pending settlement, cap exhausted without infeasibility proof, cap exhausted
with the native confirmed-resource-infeasible classification, and invalid cap or
retained overcollection. Resource infeasibility still does not count as successful
measurement completion. Every dispatch stays in the attempt list with its
settlement, recorded eligibility, cohort, failure category and charge. Accepted
unknown transport resolutions remain listed and never become zero-time samples.

`all_48_cells_have_required_successes` can be true only for an admitted epoch with
48 proof-backed/current completed cells and no pending attempt. This is a capture
coverage conclusion, not proof of full platform closure, final instrumentation
qualification or full project completion. The tool rejects ledger changes while
the audit runs rather than combining rows and a later hash.

Validation: eight tests cover the exact matrix, cap exhaustion distinct from
success/infeasibility, confirmed infeasibility, all-48 coverage, pre-admission
historical-only scope, pending/unknown charge visibility, overcollection, and
foreign/mismatched rows. A read-only actual invocation found 205 settled charged
attempts and 37 historical complete cells, with the new epoch not yet admitted.
No cloud call or file output was performed by that invocation.
