# Correct default overhead caps and bound post-capture downloads

The normal platform action `f3b8ab6902db4c1bb548292a12667eea`
downloaded the complete snapshot but failed in
`approved_overhead_scope` before writing a platform gate. Its budget wrapper
treated the sparse approved-cap exception map as the complete cell catalog.
The real ledger contains 320 charged cells, four approved overrides, and
1,714 charges. Neither the default-cap cells nor the override cells exceed
their existing limits.

The correction builds the complete frozen overhead catalog using the existing
`cells` and `CellState` implementations. It applies approved exceptions to the
original cap of eight and rejects unknown cells and invalid exception values.
The overhead ceiling remains 2,291, the global ceiling remains 15,584, and all
previous charges, exclusions and unavailable treatments remain unchanged.

Post-capture S3 reads use an eight-request queue. The collector receives results
in the original listing order and retains the actual SDK response metadata and
version IDs. Listed ETags bind conditional GET and are checked against returned ETags;
listed version IDs, when supplied, bind and verify reads. Queued futures cancel
on abort; active reads are joined for body closure under SDK socket timeouts.
Full body reads, SHA checks, pagination, exact joins and all
admission checks remain in the normal collector. Exceptions propagate; no
automatic retry or benchmark invocation is introduced. Raw-batch lookups retain
their existing synchronous path. This changes controller transport, not worker
execution or the worker's telemetry memory contract.

The focused tests cover ordinary cells alongside sparse exceptions, unknown
cells, invalid caps, request bounds, ordered bytes and metadata, body cleanup,
early consumer closure and read failure propagation. The real-ledger diagnostic
and failed-capture inventory are separate from admission evidence.

Status: 46 focused platform tests and the real-ledger cap check pass. All 24,905
content-addressed objects in the failed capture are hash-verified; all 26,693
files are inventoried. Official qualification v2 succeeded; qualification v3 for the listed-object identity
correction succeeded (action 6ecbe5a0885e44f9ac9c415448f1463a). Both focused
independent v3 reviewers found no material defect in the supplied scope.
Source freeze and build succeeded; native artifacts remain byte-identical.
The actual admission-wrapper replay passed offline against all 1,704 current attempts,
including only the exact ten approved excluded failures. All raw incomplete flags
remain unchanged. The diagnostic writes no gate. Normal prerequisite receipt
refresh is running. AWS STS verified the expected account and principal. The exporter-status
assessment and exact owner-scope joins are preserved in this directory. No new platform or instrumentation qualification gate is claimed.

The full approved research goal remains open, including auxiliary measurements,
discovery, model selection/freeze, confirmation, unopened reserve integrity
capture, archive closure, network-disabled analysis replay and final cleanup.
