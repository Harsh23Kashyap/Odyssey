# Output fixture preparation candidate v1

This directory is an offline preparation candidate only. The three immutable
Arrow IPC files are each generated once from the locally verified SF1
`lineitem.parquet`, using the existing frozen W1000/W10000/W100000 SQL and
independent reference. The three row counts are then shared by IPC and Snappy
Parquet output cells and by both memory settings; no six-format-by-memory
fixture variants are needed.

## Preparation and validation

`prepare_fixtures.py` accepts an empty output directory and calls the existing
`target/debug/local-run` binary with `--trace-off` for one IPC cell at each
row count. It first verifies the input bytes against the SF1 dataset manifest,
and checks each workload SQL and W reference against the pinned manifest and
reference identities. Each local run must report successful correctness and
its artifact digest must match the saved independent W reference on rows,
schema, both commutative digests, sorted row hashes, and ordered digest. It
then records exact artifact bytes/SHA-256, input/workload/reference/binary
identities, and logical schema/digest. Create-only files make the candidate
replayable without silent replacement.

Each local artifact's content-addressed `artifact_version` is its complete
SHA-256 (`sha256:<hex>`). Its object-store version ID is deliberately `null`
because this stage is offline and the bytes have not been archived.

The local artifact validation is not Lambda qualification. The manifest says
`NOT_ARCHIVED` until a separate approved immutable object archival action has
completed full-object readback and recorded version IDs. The fixtures are not
uploaded by this tool.

Run tests with:

```sh
python3 -m unittest discover -s evidence/qualification/output-fixture-preparation-v1 -p 'test*.py'
```

After review, actual fixture preparation can be run with:

```sh
python3 evidence/qualification/output-fixture-preparation-v1/prepare_fixtures.py \
  --output evidence/qualification/output-fixture-preparation-v1/actual-fixtures-r1
```

The generator refuses a nonempty destination. Preserve failed attempts in
their original folders; use a fresh destination for a retry.

## Minimal later worker integration

No current request field carries a fixture artifact. `build_request` currently
sets only `inputs` (lineitem Parquet), the W reference, and identity hashes;
native `Request` has `deny_unknown_fields`. `auxiliary::run` registers
`r.inputs`, plans `fixture_sql`, and `run_output_inner` executes and collects
that plan on every attempt. The `separate_fixture_preparation` catalog flag is
not consumed by the worker.

The required later patch is output-only and explicit:

1. Add a frozen fixture-set manifest identity and a typed
   `output_fixture` request descriptor with fixture ID, object key/version,
   expected full bytes/SHA-256, row count, Arrow schema/logical digest, source
   SF1 manifest/SQL/workload/reference identities. `build_request` populates
   it only for the twelve W cells. Do not overload `inputs`, `reference_json`,
   or output `artifact_prefix`.
2. Extend strict native `Request` parsing with that optional typed field, then
   require it for output W cells and reject it for operator/main cells. Verify
   descriptor against the embedded frozen fixture manifest before using it.
   Download only the named Arrow IPC object through the bounded S3 object
   transfer path, verify exact byte length and SHA, decode IPC, then check row
   count/schema/logical digest against the embedded expected identity. Keep the
   regular input downloader, hash verification and existing behavior unchanged
   for all non-output work.
3. For the output branch, replace `ctx.sql(fixture_sql)` plus execution stream
   collection with the validated fixture record batches. Preserve current
   output writer, local create/write/fsync/hash, IPC/Parquet round-trip,
   independent reference check, output publication, failure retention, and
   collector/archive rules. Do not report the old `fixture_prepare_collect_ns`
   as query work; define separate fixture download, decode/load, and digest
   timers, and update the output qualification schema for their availability.
4. Preserve SQL/data/reference hashes as fixture-generation provenance and
   verify those pins in the fixture descriptor/manifest. The output runtime no
   longer reads lineitem for fixture generation, so do not claim normal output
   `input_verify` as performed if those Parquet inputs are omitted. Explicitly
   choose and qualify whether output requests omit lineitem entirely or retain
   it for the declared storage/input-check contract; the expected full fixture
   fetch must remain separately identifiable either way.
5. Regenerate workload/preinvoke snapshots and output plans with the new fixture
   source identity; refresh measurement catalog, parser/schema tests, worker
   build identity, source archive and all dependent qualification gates. Add
   corruption, wrong-version/hash/length, wrong schema/count/digest, and
   malformed IPC tests. Qualify input-to-loaded-fixture validation and output
   encode/round-trip/publication under both memory settings and both formats
   before any of the 12 output cells is eligible.

This is intentionally a separate qualification generation: the current
qualified main-worker request/build hash and its gates must remain unchanged
until the output-only successor is independently qualified. No output runs,
publication, or campaign admission are implied by this candidate.

## r3 provenance-validator revision

The reusable validator now verifies actual dataset/workload/native-binary/generator files and source-input bytes, not just hash-string length. Dataset and workload source paths must match the project’s exact configuration paths. References must be the exact W1000/W10000/W100000 paths, with actual reference-byte SHA validation before parsing. SQL text/hash, input manifest/input file provenance, full logical digest, schema and native types must agree. The logical_digest entry now contains the complete reference digest (including algorithm, policies and protocols); logical_digest_sha256 hashes that same full object using canonical_json. The r1/r2 subset-digest manifests remain immutable historical evidence and are not silently upgraded.

All path components are checked for symlinks before file reads; fixture artifact paths cannot escape the declared output root. Artifact publication uses O_EXCL through atomic_create, so an existing destination is never overwritten, even if created concurrently. Existing output roots are not reused.

Six focused mutation tests passed action ada9a63aee144523bef82ce28a7c9f2c. They cover source/reference/artifact byte changes; SQL, digest, schema, native types and source-entry mutations; rehashed inconsistent native schema; missing fixture sizes; artifact escape; source-path replacement; symlink parents; and immutable destination refusal. Tests use synthetic byte fixtures and are provenance checks, not an Arrow decoder implementation. Actual local-run generation validates Arrow values against the independent reference before the manifest is accepted.

A new r3 generation is required because generator bytes and full digest semantics changed. It uses the same already-built local native binary and verified SF1 source, with trace-off, outside campaign ledgers. No AWS, runtime installation, campaign gate or reserve access is part of this preparation. Object-store version IDs remain null until a separate exact full-object archival operation is performed and verified; offline content-addressed artifact_version values are not S3 VersionIds.
