# Predicate source, ABI and applicability provenance join

Read-only followup, 2026-11-01. Only finite source bodies and already identified historical receipt/source-identity metadata read. No validator, binary hashing, full source-map verification, SDK, native execution, lock or protected data read. No change to earlier frozen evidence.

## Historical local fixture to current source

Historical successful verify-local c35b1af9c68f4f9a9d311c1c2bb9955c lists verified-source-identity.json as an output with SHA11a2634da55e8342f06d9399c2bfc904eeddbffc2caa95bafeddc83a2bf8e35c. Its native subprocess STARTED records cargo test --offline --locked --workspace --features lambda -j4, not an independently requested new test. The previous audit freshly verified all9 scenario receipt/index/check files. Below compares that historical source identity, CURRENT freeze rows and actual CURRENT small source bodies; no whole-closure equivalence is claimed.

| Source | Fresh SHA256 | Current freeze match | Historical fixture-source match |
|---|---|---|---|
| `tests/rust_instrumentation_fixture.rs` | 797b5986d29b1b2d58f56e2a198d9cecd5c0f05ca11842a0d6216feafe948a2c | True | True |
| `tests/rust_instrumentation_patch.py` | 0b90e51a0ada2d9c547e07804965102daf960fa6f62fcce7778ae72c007f67ae | True | True |
| `vendor/parquet-56.2.1/src/arrow/async_reader/mod.rs` | 73e2a567d3f33e59e70ada9489b847fcd5085276abe19d65e6a56d96d7ae5aba | True | True |
| `crates/granular-trace/src/lib.rs` | 74f59a5bf907e20bae1fcfd6642c2366a9b4261ed66110cb371ad5f95b40cbbd | True | True |
| `python/trace_reader.py` | 8f2bef1fd2d20572a6d5d3e1ece985d55d09e364bad3fc0df4ecf9488e2d3501 | True | True |
| `src/lib.rs` | 0b6a67198c81e58f0422f5647f4ce1734fbbfbe8fa0368c1dfbce7eec0489050 | True | True |
| `Cargo.lock` | e76ef5087f99af146bd4edeea75e233c635fe72daae9f6bc06bcd0cb6100f74b | True | True |
| `vendor/registry-vendored/datafusion-common-50.3.0/src/config.rs` | aa6bce2cc604146a59e288afdf737bb80365730ad3ddf0fabc7c113cf602e44c | True | True |

The predicate-preparation patch/fixture, native writer and Python frame reader are byte-identical across those explicit recorded source identities. Reader ABI is GTRACE3 magic with22 unsigned64 fields (`<22Q`),176bytes per event, schema3; source contract and native writer match the historical source, rather than assuming ABI based on catalog labels. This finite source join supports reuse of the actual local predicate capability evidence under unchanged hook/ABI source. It does not attest a historical executable from its bytes or decode current AWS frames.

## Production applicability is source-defined false by default

Pinned DataFusion50.3.0 vendored config.rs533 declares `pub pushdown_filters: bool, default = false`. Its actual body SHAaa6bce2cc604146a59e288afdf737bb80365730ad3ddf0fabc7c113cf602e44c matches the CURRENT source freeze row and local registry copy. `.cargo/config.toml` explicitly replaces crates.io with vendor/registry-vendored, so the observed default is the bound dependency, not an unrelated installed version.

Production main src/lib.rs839–843 constructs SessionConfig::new(), sets partitions and information_schema only. Auxiliary.rs690–691 similarly sets partitions only. A bounded source search found no production pushdown_filters or SessionConfig::from_env/set_bool override. The qualification fixture explicitly enables pushdown_filters=true at tests/rust_instrumentation_fixture.rs211; its separate fixture case at528 explicitly disables it. The DataFusion source table/config OR policy and opener conditional make that distinction material.

Therefore the existing local coverage establishes supported, exercised predicate-preparation instrumentation when enabled. The ordinary current main configuration does not enable Parquet RowFilter pushdown; absence of that branch under the shown configuration is expected, rather than missing instrumentation. Label **not enabled in the inspected current source configuration**, not a fabricated observed AWS availability enum. A per-attempt NOT_APPLICABLE/NOT_PRESENT claim must still derive from that attempt's exact effective config/plan. Ordinary FilterExec predicate metrics, Q6 filter counts and broad boundary unions are not proof of Parquet predicate-preparation execution.

## Remaining minimum evidence and safe action

No new capability run needed. Keep the actual local fixture scenario as local functional evidence, with the finite unchanged source/ABI table above. To claim exact historical compiled-code execution identity, minimally retain/join the original native subprocess completion and test executable identity or original qualification source/build receipt covering that executable. Cargo test invocation and source identity alone do not supply the executable hash. Existing general native24413/worker-ZIP proofs attest their explicitly bound production build lineage; they cannot silently manufacture the test executable identity. This audit does not rerun those expensive proofs or claim they include this test artifact.

To assert current AWS branch availability, use the already captured effective request/plan/config from an ordinary qualified attempt, with source identity and explicit row-filter presence/absence. No actual AWS data is opened in this audit. Retain all original scenario/index/source receipts; no binary rebuild, configuration change or new execution is proposed merely for documentation completeness. Current overhead/fault/platform qualification remains independently required.
