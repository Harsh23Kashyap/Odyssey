# Output fixture runtime v2 candidate

This is a separate staged candidate. It preserves runtime v1 as an independent historical package and does not edit active sources, campaign configuration, worker artifacts, gates, or deployment records.

## Change in output-cell execution

For output cells backed by an archived fixture, the controller request carries an empty `inputs` list. The worker still validates the fixture descriptor against its embedded catalog and expected identities, then downloads the identity-bound fixture with the existing byte-length and SHA-256 verifier. The output-only execution path does not download or verify SF1 Parquet, register Parquet tables, or invoke DataFusion SQL planning/execution. It decodes the archived Arrow IPC batches once, derives the actual Arrow schema from those batches, validates row count and logical digest against the fixture/reference, then runs the existing IPC or Parquet encoding, local write, read-back validation, and output publication path.

Snapshots use `availability=OUTPUT_FIXTURE_NO_QUERY_PLAN` and `plan_status=NOT_APPLICABLE_PREBUILT_OUTPUT_FIXTURE`, with `sql_execution=false` and `nodes=[]`. The controller records `plan_parity_status=NOT_APPLICABLE_PREBUILT_OUTPUT_FIXTURE`; it does not compare the archived output cell with the prior SQL-planning snapshot. Source-Parquet `fetch_ns` and `input_verify_ns` are absent for this path, not recorded as zero. The request and worker metadata state that source input transfer/verification are not applicable. The measured fixture download and IPC decode remain separate timers.

Main-query and T operator request construction, worker execution, snapshots, and stage requirements retain their v1 behavior. The output fixture fields are separate from operator/query features; output cells remain excluded from operator-model training.

## Validation status

The r3 fixture manifest only describes locally prepared Arrow IPC bytes; the staged catalog is still `NOT_ARCHIVED`, so this candidate cannot select or dispatch an output worker. The archive contract accepts a genuine version ID as `VERSION_PINNED`, or the existing bucket’s explicit `UNVERSIONED_CONTENT_ADDRESSED` / `NULL_VERSION` response only with a content-addressed key, matching ETag, `IfMatch` on each GET, and a complete SHA-256/length verification. Unversioned objects are not described as immutable. The staged runtime is not a source freeze, build, deployment, or qualification receipt. No AWS calls or campaign invocations were made.

Root independently ran the combined output-role Python suite: 30 tests passed in 48.137 seconds (action `d60da0212dc04d58bad4abc08e7ddd3c`). Coverage includes output request construction, main/operator request parity, strict role validation, and failure settlement without worker reinvocation.

Actual host Rust tests `archived_fixture_only_path` passed both tests, covering all three fixture sizes in IPC and Parquet modes and length/rows/schema/digest rejection (action `627d6e2b71764f5a84f6ebb10703b761`). The repaired bootstrap passed host `cargo check --features lambda --bin bootstrap` (action `63a2de17092e43e6a3e7b85243433484`). `root-overlay-complete-binding-r3.json` binds every actual overlay native/config/testdata identity and Cargo manifest/lock to the candidate manifest, with separate helper and bootstrap copy receipts. These checks do not prove x86 Linux or deployed Lambda behavior, live S3 version/ETag guards, archival publication, or campaign admission.

The older `source-identities.json` is historical; use `candidate-source-identities-r2.json` for this revision. Invalidated root metadata and actual prior-overlay recovery are preserved under `history/provenance-correction`; neither is substituted for execution proof. Separate output-worker source freeze, Linux build and qualification, real fixture publication and deployment remain required.
