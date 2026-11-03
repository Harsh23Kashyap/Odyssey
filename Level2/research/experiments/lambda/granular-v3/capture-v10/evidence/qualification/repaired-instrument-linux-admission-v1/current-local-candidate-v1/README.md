# Current local candidate validator

This namespace is a source-only candidate checker. It never issues PASS, writes
the canonical receipt, changes gates, deploys, invokes Lambda, or admits the
main campaign. A successful local result can only say
READY_FOR_INDEPENDENT_REVIEW_NOT_ISSUED.

## Input and local evidence

The input uses schema current-local-candidate-input-v1, exact current freeze,
build, worker package, and telemetry layer SHA pins, and eight required local
categories. Each report binding has a path, SHA-256, and byte count. The
validator hashes bound files and checks each known report schema and its
required semantics.

The Q6 path binds the current identity map to the exact build-manifest worker,
helper, and launcher roles, then verifies the three current, Q6 bundle, and
fixture copies by path, size, and SHA. The full trace result keeps its existing
native FULL_OBJECT proof method. This is a separate proof route from the
compressed selected-shard archives, which require one explicit FULL_GET to
EOF and exact compressed and member hashes.

## Archive identity closure

The archive_identity category requires one
current-local-archive-identity-closure-v1 report. It must bind:

- the current source/build v2 inventory and all 36 selected shard archives;
- the selected control metadata archive, including all direct candidate
  evidence witnesses and transitive Q6 image, trace, overlay, and parent assets;
- exactly ten result archives: Q6, ON warm20, and the eight planned scenario
  outputs.

The source/build checker compares the v2 inventory against the current freeze,
its full source mapping table, the fixed current executable/package roles, and
all external shard manifests. Each selected shard proof must agree with its
root review, global and shard hashes, source root identity, source/build pins,
writer/validator/core/lock hashes, destination, full-GET semantics, and complete
member rows.

The Q6 result uses its existing native FULL_OBJECT proof and receipt. The
other result archives use the distinct streamed FULL_GET proof path, with
exact inventory rows and restoration-map binding for any missing source body.
The validator does not convert a native checksum proof into a GET proof or
treat local gzip decoding as an S3 archive proof.

Before archive_identity can be reviewed, the validator matches this control manifest's candidate path, digest, and full 43-row direct reference set to the frozen partial-v2 input. The supplied final input must preserve its exact build identity and all seven non-archive category descriptors. Q6's native FULL_OBJECT bucket and key are checked against the Q6 identity map as well as the proof document.

The current draft control manifest is
control-closure-v1/manifest-v3.json. It binds 417 exact files totaling
372,974,206 bytes, including the issued index and 36 source-shard root reviews, below the selected archive writer's 600-file and 384 MiB
limits. It contains the complete local gzip sidecar for the 473,563,136-byte
parent disk with its full-decode SHA proof and restore map, plus a new overlay
candidate whose bytes match the prior preparation receipt. The overlay
receipt explicitly says the original file was not restored. The validator
rechecks the parent source hash and stat, replays the gzip stream to EOF, and
checks the overlay recovery receipt. These are local representation checks;
the control shard still requires reviewed S3 archival and full remote readback.

Archive proofs, root reviews, and the final control manifest are separate
bindings. Missing a shard, result archive, proof, member, restore map, or
transitive asset keeps the category pending. The archive report does not
include itself as a member; its path and hash are bound by the candidate input
and a separately published terminal index, avoiding an impossible self-hash.

## Run

After all actual archive proofs and reviews exist, use the recorded
source-only command form:

    python3 -B python/record_command.py --why 'Validate reviewed current local evidence candidate; no canonical write.' -- python3 -B evidence/qualification/repaired-instrument-linux-admission-v1/current-local-candidate-v1/validate_candidate.py evidence/qualification/repaired-instrument-linux-admission-v1/current-local-candidate-v1/candidate-input-partial-v2.json

A PENDING result is expected until all actual evidence and archive proofs
exist. Do not use test fixtures as a qualification candidate. Cloud readiness,
deployment, dispatch, and admission remain separate official gates.

## Control evidence details

The fresh-controls category binds four separate run reports, runner receipts,
preparation receipts, host guards, private QCOW files, and QMP path files. It
checks successful runs, distinct VM identities, guard receipts, and worker and
helper PID/start-tick pairs. Namespace PIDs may be reused between guest runs;
PID inequality alone does not establish VM freshness.

The fault category binds corrected TRACE_CAP and
COLLECTOR_SINK_FAILURE outputs to their exact fixture, runner, matrix, and
independent assessor action records. It checks the observed typed fault,
intentionally incomplete trace/index, retained partial evidence, and complete
worker/helper teardown. A failed prefix-retirement run is not eligible.

The actual partial v2 candidate was revalidated after the checker changes:
seven local categories are hash- and semantics-checked; archive_identity is
still missing its closure report and remains PENDING. No canonical receipt is
written and main-campaign admission remains false.
