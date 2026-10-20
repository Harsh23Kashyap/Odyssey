# Lambda runtime source provenance

- Crate: `lambda_runtime` 0.14.4
- Registry source: `/Users/harshkashyap/.cargo/registry/src/index.crates.io-1949cf8c6b5b557f/lambda_runtime-0.14.4`
- Registry crate archive: `lambda_runtime-0.14.4.crate`
- Archive SHA-256 (matches the original registry `Cargo.lock` checksum): `edb1a631df22d6d81314268a94fda06ab15b3fa1fcea660e7c5c162caa8fba6b`
- Original `src/requests.rs` SHA-256: `d90f4e765bc208baf5ca2f750827b6e2ea73044206acce3a4e89b95eaebbab86`
- Original `src/layers/panic.rs` SHA-256: `7b364c3780e89c0267fb88a3588d748b320cd13c2645d168a23468b333d4513d`
- VCS commit recorded by the registry source: `7ac22741fc64140c1c0b82a0d2f2ce05933e8d9f`
- License declared in the original crate manifest: `Apache-2.0`. The published crate archive does not contain a standalone license file. `vendor/lambda_runtime-0.14.4/LICENSE-APACHE` contains the standard Apache-2.0 text copied from the local `polyval` 0.6.2 registry package; SHA-256: `a9040321c3712d8fd0b09cf52b17445de04a23a10165049ae187cd39e5c86be5`.
- Lockfile update command: `cargo update -p lambda_runtime --offline --manifest-path Cargo.toml`

The vendored crate was copied from the extracted registry source before modifying its manifest and runtime sources. The unmodified published `.crate` archive is retained beside this manifest for comparison.

Runtime ownership changes are limited to synchronous response/error construction and diagnostic conversion paths in `src/requests.rs` and `src/layers/panic.rs`. `EventCompletionRequest::into_req` and `EventErrorRequest::into_req` scope the full synchronous request build and buffered JSON serialization, returning before any await. `EventErrorRequest::new` scopes only conversion into `Diagnostic`. Panic-layer scopes wrap only synchronous error conversion/logging and panic diagnostic construction; handler calls and future polling remain outside allocation scopes. `src/bin/runtime_response_probe.rs` and `python/runtime_response_fixture.py` add a local probe witness that verifies a diagnostic-formatting allocation is owned by the fixed heap.
