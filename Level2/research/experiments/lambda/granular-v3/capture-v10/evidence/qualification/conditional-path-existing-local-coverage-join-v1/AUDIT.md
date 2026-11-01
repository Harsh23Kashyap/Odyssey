# Conditional paths: existing genuine local coverage joins

DOC ONLY, 2026-11-01. No execution/test/build, SDK, lock, native validator, large trace/frame read, download or protected-data access. Reuses existing small receipts/checks/index documents. V2 capability matrix stays immutable; this document supplies a narrower evidence join and corrects its expression-kernel wording.

## Authority and observation limits

Existing matrix `evidence/validation/scenario-runs/81c3a8dd4f8644c48c9687757c56be50/scenario-evidence.json` SHA `a41faa30421f643038709fb351da9830f53cadda5e325b8296c07be59ee5ca51`. Genuine action `evidence/actions/c35b1af9c68f4f9a9d311c1c2bb9955c/terminal.json` SHA `66d0cf3efe422db63361f89a0b598966342a1aca2f303849a2098511be000290` is SUCCEEDED / VERIFIED_LOCAL_ONLY. For the ten named scenario entries below, every selected small evidence file was freshly SHA-checked and its exact path/hash matched an actual terminal output. This is genuine saved execution provenance, not merely a test definition. 19 unique files were checked; all under1MiB.

Evidence distinctions: **fixture assertion** means the executed test source explicitly asserted a property before writing its saved passed marker. **saved runtime index evidence** means the saved recorder index reports completeness/counters and observed boundary dictionary names; it is not a new parse of raw event records. **raw event assertion** means the original executed fixture parsed its own records and asserted it; this audit did not repeat that parse. **source-only/unavailable** names an unclosed evidence join, not a missing hook diagnosis. No local evidence is transferred into AWS proof.

| Conditional path | Explicit executed fixture assertion | Saved runtime-index evidence checked now | Classification / remaining exact limit |
|---|---|---|---|
| Spill write/read/merge/unlink | rust_instrumentation_fixture.rs597–696: bounded131072B pool, real SQL sorted result/multiplicity, positive native spill count; asserts write_all/read/read_decode/merge.pass_runs/**tempfile.file.unlink** names and validate_complete_trace | sort-spill index: enabled/complete,34310 written,0rejected,0open; dictionary includes unlink | Existing actual local asserted coverage, not source-only. No new raw-frame parse or actual unlink-errno/failure-path assertion; no AWS spill claim. |
| Top-K and fine expressions | fixture504–592 asserts topk.heap_selection/evaluate_keys plus scalar aggregate/filter/projection and **cast.kernel/binary.kernel_dispatch/case.evaluate/scalar_function.invoke**; on/off result/plan parity | Shared interrupted-execution fixture checks topk=true; enabled index complete10426events,0rejected/open, detailed Top-K names | Existing actual local coverage even though matrix has no separate topk row. Do not infer absence from scenario-name list. Per-label counts/durations not rederived here. |
| Cancellation / early stream drop | Same fixture drops an actually executed stream after one batch; original raw-record assertions link stream IDs and require operator.stream_drop Outcome::Cancelled | Shared enabled index complete and includes stream identity/drop/poll names; scenario-checks early_limit_or_cancellation=true/native_metrics_on_stream_drop=true | Genuine executed raw-event assertion in original producer. This audit reads saved checks/index, not frames; not Lambda timeout/process-kill proof. |
| Error/corrupt page | fixture700–876 produces a corrupt page, asserts returned error and complete trace on query error; saved checks retain corrupt_page_returned_error | corrupt/typed indexes complete;343/639written respectively,0rejected/open | Actual local query-error coverage. Does not establish every I/O, storage, collector or upload fault branch. |
| Codec/decode/predicate/projection | fixture211,245–281 enables pushdown; asserts predicate fetch/evaluate/decode_evaluate, values/levels/batch; codec only compressed arm, on/off values and plan parity | Plain-enabled15908events/Snappy-enabled16510, complete0rejected/open; disabled0; phase-specific predicate and codec/value/level/batch dictionary joins | Local explicit preparation-path coverage. Ordinary AWS pushdown default/actual plan remains separate; source hook not missing. |
| Page-index/statistics pruning | Source page_filter165,338–340 and row_group_filter116–138 expose span/decisions; no dedicated positive-pruning assertion found in the ten selected matrix entries | Both enabled predicate indexes list page_index/page.decision/page.offset_rows and statistics names | Observed runtime dictionary coverage stronger than source-only; exact matched/pruned counts, offset values and proof rows actually pruned NOT established without selected event/native-metric values. Existing small checks do not assert a positive-pruning case. |
| Bloom pruning | row_group_filter221 records decision value2 when no Bloom metadata;0/1 otherwise | Enabled predicate indexes contain bloom.decision | **Cannot infer positive Bloom-filter evaluation/pruning** from dictionary name. Need actual values plus fixture/input Bloom metadata or another existing asserted case. Hook exists; exact positive-path evidence unavailable in this bounded join. |

## Narrow correction for the V2 projection wording

Correct appended wording: **Projection retains an inclusive expression/output-array envelope, and the pinned physical-expression layer additionally instruments direct child kernels for casts, binary dispatch, CASE evaluation and scalar-function invocation. These child labels are explicitly asserted in a genuine executed local fixture and present in its saved enabled trace dictionary. They overlap the projection parent and must not be added as disjoint wall components. This does not establish that every arithmetic implementation or every expression variant has a separately measured kernel, nor does it transfer local coverage to AWS.**

Actual callsites: vendor/datafusion-physical-expr-50.3.0/src/expressions/cast.rs148; expressions/binary.rs374; expressions/case.rs498; scalar_function.rs280. This corrects the overly broad implication in V2 that casts/arithmetic are only merged under expr.evaluate. V2 itself remains unchanged.

## What actually remains blocking or unavailable

The existing scenario matrix explicitly retains pending checksum_failure, storage_pressure and upload_failure. Its selected local success markers cannot replace those missing scenario results or actual current fault/overhead qualification gates. Codec/decoder/predicate-preparation and spill/Top-K hooks should not be reinstrumented merely to cure an audit-evidence gap: genuine local assertions already exist.

Before saying the finite measurement contract is completely validated, close the remaining positive page/Bloom-pruning value/input-identity join (or document actual per-input NOT_APPLICABLE with evidence), bind original local compiled/native source identities through the current source-equivalence authority, and retain genuine current fault/overhead/platform/resource/trace admission. No new required branch is invented here: these are distinctions between PLAN promised measurements and what this bounded evidence join actually proves. Saved dictionaries alone do not prove all branches, error outcomes, exact call counts or elapsed metrics; source-only audit absence is not missing implementation.

No current admission test or full validator ran. No recommendation here authorizes capture, source change or a new execution. Reuse more existing small receipts first if a narrower join can close a specific gap.

## Exact checked saved evidence

| Document | Bytes | SHA-256 |
|---|---:|---|
| `evidence/actions/c35b1af9c68f4f9a9d311c1c2bb9955c/fixtures/granular-source-qualification-8133-02369787-aad5-4c74-84da-2314cedb6f53/fixture-passed.json` | 92 | `9cd33ad50a72ca779a86f317ab3097f2d7913f8441dde84d1a59c28d531fedfd` |
| `evidence/actions/c35b1af9c68f4f9a9d311c1c2bb9955c/fixtures/granular-source-qualification-8133-02369787-aad5-4c74-84da-2314cedb6f53/scenario-checks.json` | 419 | `75a1c499997884bd802e97ef7b77c5adf478c1070e88c9e5d9e5a9c2ff17842a` |
| `evidence/actions/c35b1af9c68f4f9a9d311c1c2bb9955c/fixtures/granular-source-qualification-8133-02369787-aad5-4c74-84da-2314cedb6f53/shape-plain.json` | 1221 | `4130fe17ce646e655b7f4daa5f1752d8635a825305933111bb431d04b4fc360b` |
| `evidence/actions/c35b1af9c68f4f9a9d311c1c2bb9955c/fixtures/granular-source-qualification-8133-02369787-aad5-4c74-84da-2314cedb6f53/shape-snappy.json` | 1215 | `06f9c136bff88f17d71fea2028382b71072c0c5aab0c2e0cde54032b48bb5eb2` |
| `evidence/actions/c35b1af9c68f4f9a9d311c1c2bb9955c/fixtures/granular-source-qualification-8133-02369787-aad5-4c74-84da-2314cedb6f53/trace-plain-false/trace-index.json` | 3522 | `4c6111c6d358daa51a959341c0c149b0fa491073713e4f427be70464d76ca70c` |
| `evidence/actions/c35b1af9c68f4f9a9d311c1c2bb9955c/fixtures/granular-source-qualification-8133-02369787-aad5-4c74-84da-2314cedb6f53/trace-plain-true/trace-index.json` | 45994 | `dfbfcf893e6ca950c235a5cea8d828d084ea398f866f4c400d22735bef13c835` |
| `evidence/actions/c35b1af9c68f4f9a9d311c1c2bb9955c/fixtures/granular-source-qualification-8133-02369787-aad5-4c74-84da-2314cedb6f53/trace-snappy-false/trace-index.json` | 3524 | `145e36934232439c5910b18c74e7c4255cf9a184071f816c630418b0046bd7d0` |
| `evidence/actions/c35b1af9c68f4f9a9d311c1c2bb9955c/fixtures/granular-source-qualification-8133-02369787-aad5-4c74-84da-2314cedb6f53/trace-snappy-true/trace-index.json` | 46093 | `a018adec4c7306abd167f8e879aad0e2dda18042dcb88a132144190b9159adb5` |
| `evidence/actions/c35b1af9c68f4f9a9d311c1c2bb9955c/fixtures/granular-source-qualification-8133-56c3abe0-5495-41f1-862b-004c7036e45d/fixture-passed.json` | 92 | `9cd33ad50a72ca779a86f317ab3097f2d7913f8441dde84d1a59c28d531fedfd` |
| `evidence/actions/c35b1af9c68f4f9a9d311c1c2bb9955c/fixtures/granular-source-qualification-8133-56c3abe0-5495-41f1-862b-004c7036e45d/scenario-checks.json` | 440 | `a76dbbc352f996e1cbe0d94fb8a39b1da3b849995354015f2c16909b05c07c91` |
| `evidence/actions/c35b1af9c68f4f9a9d311c1c2bb9955c/fixtures/granular-source-qualification-8133-56c3abe0-5495-41f1-862b-004c7036e45d/trace-corrupt/trace-index.json` | 27171 | `2d4ba9a632746e1ced2c555f5e49cfadfd44d28c85f358be18247ea1979e0448` |
| `evidence/actions/c35b1af9c68f4f9a9d311c1c2bb9955c/fixtures/granular-source-qualification-8133-56c3abe0-5495-41f1-862b-004c7036e45d/trace-typed/trace-index.json` | 29580 | `1a62db8d230e03f9d2152f126cda5f16447f1c21fbeda3849640167fed853467` |
| `evidence/actions/c35b1af9c68f4f9a9d311c1c2bb9955c/fixtures/granular-source-qualification-8133-61321206-a7ee-4c5c-bb45-19355d7aa3b3/fixture-passed.json` | 92 | `9cd33ad50a72ca779a86f317ab3097f2d7913f8441dde84d1a59c28d531fedfd` |
| `evidence/actions/c35b1af9c68f4f9a9d311c1c2bb9955c/fixtures/granular-source-qualification-8133-61321206-a7ee-4c5c-bb45-19355d7aa3b3/scenario-checks.json` | 6985 | `1a6518b2ddc84f87724d3ba8c3da879c9971b3c017e16e10e6fdd14e8eaedafa` |
| `evidence/actions/c35b1af9c68f4f9a9d311c1c2bb9955c/fixtures/granular-source-qualification-8133-61321206-a7ee-4c5c-bb45-19355d7aa3b3/trace/trace-index.json` | 33971 | `803151af17b4e141d28b9e8e4348618aa11ae826d36527003df9def08476e81f` |
| `evidence/actions/c35b1af9c68f4f9a9d311c1c2bb9955c/fixtures/granular-source-qualification-8133-82054963-cf81-4a4a-a22b-912d0886cacf/fixture-passed.json` | 92 | `9cd33ad50a72ca779a86f317ab3097f2d7913f8441dde84d1a59c28d531fedfd` |
| `evidence/actions/c35b1af9c68f4f9a9d311c1c2bb9955c/fixtures/granular-source-qualification-8133-82054963-cf81-4a4a-a22b-912d0886cacf/scenario-checks.json` | 279 | `a412675effc7443bc09a08669b4d8771ce07c6dbf5c2b22207027f83b67a4323` |
| `evidence/actions/c35b1af9c68f4f9a9d311c1c2bb9955c/fixtures/granular-source-qualification-8133-82054963-cf81-4a4a-a22b-912d0886cacf/trace-false/trace-index.json` | 2893 | `561bc41e7917bc2b457ac65cd280c7ec0112cb3b6a41b930c17d46e0485ae32f` |
| `evidence/actions/c35b1af9c68f4f9a9d311c1c2bb9955c/fixtures/granular-source-qualification-8133-82054963-cf81-4a4a-a22b-912d0886cacf/trace-true/trace-index.json` | 85684 | `5a249c1d734a80c55d04f9f597f1195dc1a27263bf916f7d080c2fdfe94f2db0` |

## Source pins for assertions and expression correction

| Source | Bytes | Current SHA-256 | Matrix source identity match? |
|---|---:|---|---|
| `tests/rust_instrumentation_fixture.rs` | 35983 | `797b5986d29b1b2d58f56e2a198d9cecd5c0f05ca11842a0d6216feafe948a2c` | Not separately listed in small scenario source list; exact match in genuine producer verified-source-identity output |
| `vendor/datafusion-physical-expr-50.3.0/src/expressions/cast.rs` | 25088 | `1b87ea5332c7aa1cb2332aba0533f6264e00d2bf1b5fc7041f2ed39804f46614` | True |
| `vendor/datafusion-physical-expr-50.3.0/src/expressions/binary.rs` | 182707 | `2f9152849d8d19778aca1b896bb8de16f41998b6a49646c0f356870fa99eda95` | True |
| `vendor/datafusion-physical-expr-50.3.0/src/expressions/case.rs` | 49638 | `e611c9a043ff2b3051b7e394b8457e32689dd69eb7612a84220ae568eb657cef` | True |
| `vendor/datafusion-physical-expr-50.3.0/src/scalar_function.rs` | 14444 | `c03873d2c4484a36f1b932bf3f355f1ea8cbf0cd278d78b0f93b2cd8fe33003a` | True |

Source identity match in this table is a finite fixture/callsite check, not a reconstruction of the whole original compiled binary or native source map. Matrix input source-binding_errors: [].

### Exact original fixture source join

The scenario matrix's reduced source list omits the Rust fixture, so absence there is not a mismatch. The genuine producer terminal also binds `evidence/actions/c35b1af9c68f4f9a9d311c1c2bb9955c/verified-source-identity.json`,5058604B, SHA11a2634da55e8342f06d9399c2bfc904eeddbffc2caa95bafeddc83a2bf8e35c. That identity document was freshly SHA-checked against its terminal output and parsed only to select the fixture entry:35983B/SHA797b5986d29b1b2d58f56e2a198d9cecd5c0f05ca11842a0d6216feafe948a2c, exactly matching current fixture bytes. This binds the cited assertions to the actual original local producer source identity. It is not a replay, native validator, complete-source rehash or compiled binary reconstruction. Four cited physical-expression source hashes independently match the small scenario list as shown above.
