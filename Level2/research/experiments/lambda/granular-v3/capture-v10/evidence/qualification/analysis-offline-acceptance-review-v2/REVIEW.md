# Independent source review: offline schema4 acceptance candidate V2

Status: **REVISE before describing archive-root isolation as enforced.** The closure/read guards and synthetic child action path are substantially bounded, but the CLI root check does not reject an ancestor of the live capture root (or canonicalize before comparing). This permits a caller to name a broader directory containing live workspace files and explicitly declare them in the archive closure/manifest. It does not prove a real run would do so; the point is that the source does not enforce the advertised isolated-root boundary.

## Integrity and execution evidence

Candidate inventory SHA256 `c383825edd50dad07efd9ad575684da95dda7eb672771ffebc52ff36bbae2437` matched the requested ref. All five declared candidate files matched recorded byte counts and SHA256. Native action `3218dc855ecb4056a5f159457e9812b5` is SUCCEEDED, exit 0; its command receipt/logs report seven synthetic tests passed. Test bootstrap runs the real child CLI and copied installed `actions.py` in a canonical temporary archive, including action STARTED/input-snapshot/terminal/output finalization. Archive/controller/refit/replay adapters in that fixture are explicitly synthetic; scientific reproduction is UNRUN.

## Reviewed boundaries

- Exact schema/context refs bind a finite closure; every ref is length/SHA checked with stable stat identity. Required role refs must occur unchanged in the closure. Bootstrap source must be a closure ref whose full bytes equal the executing launcher. There is no automatic hydration or workspace sys.path fallback.
- Local-analysis manifest rejects remote storage contract and any remote reference, and each manifest file must match the closure. Separate remote audit receipt is retained as an opaque hash-bound ref; no full remote/reserve closure is reverified or claimed.
- Three exports (discovery, auxiliary, confirmation) must have exact records/cells/provenance refs in closure. Records and cells compare bytewise. Provenance normalization is limited to the two declared scratch output paths; all remaining provenance structure must compare exactly, and original provenance is retained.
- Native refit source rebuilds discovery plus qualified auxiliary only and compares the complete frozen schema4 bundle; no replacement bundle is written. Native replay routes through frozen confirmation report equality and numeric replay, with no fit call in replay. Reserve export is not called.
- Python socket/subprocess/system denial is explicit but is not an OS sandbox or compiled-code attestation. Runtime libraries are trusted; network/process denial must not be represented as a hostile-code boundary. The Python audit hook allows exact closure, trusted runtime-library trees, and generated action/output files; project modules are required from archive python root, and preloaded live project modules are rejected.
- Actual CLI invokes installed `actions.run_action` with bound launcher, context, and closure inputs; the real child fixture confirms receipt/finalization behavior. Failure propagates through action terminal handling. No actual science/native acceptance was run.

## Blocking isolation gap

`main()` uses `root=args.archive_root.absolute()` followed by `need(root!=LIVE ...)`. This rejects only literal equality with the hard-coded capture path; it does not canonicalize aliases or reject `root` equal to/containing `LIVE`. An ancestor root can declare live workspace descendants as closure refs and satisfy the same read allowlist. Require canonical resolution and reject the live root, all its ancestors, and any root/closure alias that resolves into the operational capture tree (or otherwise prove a separately materialized root). Then update child tests to exercise the rejected alias/ancestor cases. This is a source-level isolation requirement, not evidence of an actual leak.

## Limits

No actual discovery/confirmation/reserve material, SDK, locks, or native scientific route was accessed. Passing synthetic tests do not establish full closure completeness, full local manifest verification on a real archive, exact reproduction in the intended numerical runtime, or successful report replay. This report is not an execution authorization.
