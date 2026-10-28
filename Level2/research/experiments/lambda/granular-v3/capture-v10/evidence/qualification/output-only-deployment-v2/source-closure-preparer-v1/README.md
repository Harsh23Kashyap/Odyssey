# Output-role source closure preparer v1

This tool stages a distinct **source candidate** for the output-only worker. It does not change the active campaign tree, main worker, deployment index, gates, or receipts. It never calls AWS and does not build or deploy.

The default command is a read-only preflight:

```sh
PYTHONDONTWRITEBYTECODE=1 python evidence/qualification/output-only-deployment-v2/source-closure-preparer-v1/prepare_output_role.py
```

It hashes the actual Cargo package inputs, `.cargo/config.toml`, all local crates and patch trees, the complete `vendor/` tree (including the offline crates.io replacement), current Python/config sources and the staged role overlays. It checks all 438 registry packages in `Cargo.lock` against the package checksum and full declared file membership/SHA-256 map in each `.cargo-checksum.json`. It also verifies every `[patch.crates-io]` path is in the closure. Generated caches are excluded only at the three exact crate-root paths `crates/granular-trace/target`, `crates/telemetry-fixed-heap/target`, and `crates/telemetry-shared-ring/target`; nested source paths named `target`, including `vendor/registry-vendored/cc-1.4.5/src/target`, stay in the closure. The composition uses the merged `output-only-deployment-v2` Python/config candidate, but takes all four native files from the current runtime-v2 candidate and checks their exact hashes. This is deliberate: the role-v2 snapshot can contain older native files. It reports `PREFLIGHT_BLOCKED_ARCHIVE_NOT_VERIFIED` while the staged catalog is `NOT_ARCHIVED`; it performs no writes.

Finalization is a separate source-only operation after real publication, complete full-object GET receipts, and a root catalog review exist:

```sh
PYTHONDONTWRITEBYTECODE=1 python evidence/qualification/output-only-deployment-v2/source-closure-preparer-v1/prepare_output_role.py \
  --finalize --archive-catalog <reviewed-catalog.json> --review <root-catalog-review.json> \
  --destination evidence/qualification/output-only-deployment-v2/source-candidates/<unique-name>
```

Catalog and review inputs must be under this capture tree and cannot pass through a `reserve` path. The destination must be a new direct child of `source-candidates/`; the tool will create that parent only after all evidence/source checks pass.

The preparer rejects a non-archived catalog, stale fixture-manifest or publisher pin, stale main campaign configuration, missing/mismatched per-fixture receipts, incomplete GET identity, unsupported version mode, a changed source set/byte after preflight, symlinked paths, or a nonempty destination. On success it copies the exact Cargo lock, Cargo source configuration, all `src/`, local crates and patches, the complete vendored registry, Python package and config, then applies the role/runtime overlays and reviewed catalog. It also copies the catalog review, all three full-GET receipts, fixture preparation manifest, publisher source, build recipe, and source review identities into a provenance subdirectory. It writes `SOURCE-CANDIDATE-MANIFEST.json` with per-file SHA-256 and an explicit not-built/not-qualified/not-deployed status. A partial new destination is retained for inspection if a copy fails and the refusal reports the partial output; rerun requires a different empty directory.

The existing `build-recipes.json` remains the build recipe. This preparer does not claim a source freeze, build receipt, package hash, deployment index, Linux qualification, role admission, or campaign readiness. Those require a subsequent root-reviewed freeze, pinned offline build, binary/source closure receipt, independent output-role qualification and deployment review. The candidate manifest carries the unchanged main deployed source freeze, build manifest, index, worker package and telemetry-layer identities from the pinned reference recipe.

The earlier `source-candidates/archived-r1` closure is preserved as history and is known to omit the vendored `cc-1.4.5/src/target/*.rs` sources due to a broad basename filter. Do not build from it. Successor candidates must be generated with this exact source walk and checksum validator, then independently reviewed and verified before build use.

## Current preflight

Current staged catalog status: `NOT_ARCHIVED`. Therefore no final source candidate is emitted. The reviewed publisher recipe is not itself evidence of a real publication; a future catalog and matching per-object receipts must be supplied explicitly.
