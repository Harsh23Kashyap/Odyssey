<!-- PROJECT PROGRESSION READING MAP BEGIN -->

## Project progression and evidence boundaries

This is the canonical engineering Markdown for the granular v3 phase. The current-state panel above gives the next operational dependency; the dated entries below preserve what actually ran, including failures. This reading map puts the research question and experiment history ahead of the detailed recovery records. It does not declare the phase complete.

### How the experiments connect

| Generation | Question and interpretation | Evidence boundary |
|---|---|---|
| Historical EC2 Formula B | A diagnostic equation used realized read and processing timings to explain observed execution. | Those realized timings must not be presented as features available before a future Lambda invocation. |
| Original Lambda campaign | Established the original pre-execution prediction baseline, with approximately 29.41% handler MAPE. | Preserve that original campaign result separately from evaluations of its unchanged model on later observations. |
| Completed Lambda model v2 | Development selected Candidate B before fresh confirmation. Handler MAPE was 7.9602%, query-execution MAPE was 28.23%, and 138/158 complete confirmation cells were below 15% handler error. | This is the latest completed baseline. Its cell-coverage target was missed: 138/158 is 87.34%, below the 90% target. Confirmation was not used to retune the selected model. |
| Granular v3, this phase | Measure where work occurs inside the Lambda execution path, preserve the evidence, then test the approved improved models. | Qualification and overhead capture are in progress. No fitted or frozen granular v3 model, confirmation accuracy, or final phase result is claimed. |

The baseline's handler result and execution-stage result answer different questions. Improving the handler prediction did not resolve the execution-stage error. The v2 report also explicitly leaves direct Parquet decode timing as `null` / `NOT_INSTRUMENTED`. Those limitations motivate direct read, codec, decode and operator measurements in this phase; overlapping operator elapsed counters cannot supply the missing codec or decode wall time.

The baseline evidence is preserved here as exact document copies: [v2 handoff](capture-v10/Q/project-progression-frontmatter-20261111-v1/baseline-HANDOFF.md) and [v2 stage-level technical report](capture-v10/Q/project-progression-frontmatter-20261111-v1/baseline-TECHNICAL-REPORT.md). Their original paths, byte sizes and SHA-256 values are in the [copy/start receipt](capture-v10/Q/project-progression-frontmatter-20261111-v1/STARTED.json). These two copies are not a claim that the entire historical campaign archive has been copied into this directory.

### Approved direction and current scope

The [approved phase plan](SHYAM-NEXT-PHASE-PLAN.md) records Lambda execution, Parquet inputs on S3, scale factors through SF10, and memory configurations as the resource dimension. The phase adds detailed instrumentation and accepts measured instrumentation overhead. The main instrumented results and the tracing-off overhead controls retain their distinct labels.

The approved memory scope includes SDK, TLS and runtime paths. Its enforced allocation/address-space contract and its resource observations must retain their actual scopes; an address-space or allocator limit is not an isolated physical-RSS measurement. Producer waiting remains bounded by the approved 100 ms setting. Source review, local tests, Linux/native qualification, live deployment identity, trace completeness and scientific eligibility are separate checks.

The operational budgets remain authoritative. Earlier failures stay charged. An engineering acknowledgement of one preserved, settled loss permits only ordinary new attempts under existing limits; it does not promote an incomplete trace, refund an attempt, increase a cap, declare a cell infeasible or authorize automatic recovery of a future failure.

### Logical system walkthrough

```mermaid
flowchart LR
    S3["S3 Parquet inputs"] --> Input["Lambda input fetch and integrity verification"]
    Input --> Plan["Physical plan and static feature snapshot"]
    Plan --> DF["DataFusion execution"]
    DF --> Result["Result correctness and query observation"]
    Input -. "measurement events" .-> Recorder["Bounded recorder"]
    DF -. "read, codec, decode and operator events" .-> Recorder
    Recorder --> Helper["Telemetry/export helper"]
    Helper --> Raw["S3 raw evidence and receipts"]
    AWS["AWS platform records"] --> Join["Join by invocation identity"]
    Result --> Join
    Raw --> Auditor["Independent archive verification"]
    Auditor --> Join
    Join --> Eligible["Eligible or excluded classification"]
    Eligible --> Analysis["Derived tables and approved model protocol"]
```

This is a data and evidence flow, not an additive wall-time equation. Concurrent operator spans can overlap. Inclusive elapsed time, exclusive work, waiting and resource high-water values require their recorded definitions and cannot be summed indiscriminately.

| Component | Purpose in the experiment |
|---|---|
| S3 inputs and input verification | Keep the data identity reproducible for the configured query and scale factor. |
| Lambda query worker | Construct and execute the intended DataFusion plan while preserving query correctness and feature availability boundaries. |
| Parquet and operator hooks | Record the detailed work that coarse handler/execution timing cannot explain by itself. |
| Bounded recorder and helper | Preserve events within the approved wait and memory contract, with explicit loss/incompleteness when limits prevent a complete trace. |
| Raw archive and independent auditor | Bind object sizes and hashes to the actual attempt and distinguish query success from usable evidence. |
| Controller and action receipts | Enforce admission, budgets, process-aware conditioning, terminal settlement and safe resumption. |
| Analysis/model operations | Derive tables and fit/evaluate only through the approved protocol and feature-stage rules. |

### How to read the evidence

- A successful query with an incomplete trace is not a successful measurement. Correctness, trace completeness and benchmark eligibility are recorded independently.
- Conditioning observations and retained observations have different roles. They remain separately tagged even when both are correct and eligible.
- Missing or unavailable measurements retain `null` and an explicit status/reason. They are not substituted with zero or inferred by subtracting overlapping durations.
- Source hashing establishes byte identity. It does not establish semantic reading of every source file. Source-reading entries, tests, native qualification and cloud measurements retain separate provenance.
- Pre-invocation predictors, post-planning features and realized diagnostic timings must keep their availability stages. A later diagnostic observation cannot silently enter a pre-invocation predictor.
- Model selection, preprocessing, nested fitting and confirmation must follow the pinned approved protocol. A numerical fixture check is not a fitted discovery model or independent confirmation result.
- Protected reserve outcomes are excluded from ordinary reporting and model work. The journal retains the prior reserve-search scope uncertainty; this front matter does not resolve that uncertainty or assert a new integrity result.

### Current evidence map and remaining closeout work

| Topic | Current evidence and interpretation |
|---|---|
| Source and native identity | [Published source-transition result](capture-v10/Q/v12-final-transition-publication-20261110-v1/source-publication-result.json), [runtime bridge result](capture-v10/Q/v12-bridge-finalization-20261110-v1/publication-result.json), and [source-object closure](capture-v10/Q/v12-source-object-closure-20261110-v1/result-v2.json). These do not by themselves authorize a query. |
| Readiness and admission recovery | [Readiness-epoch metadata verification](capture-v10/Q/v12-readiness-epoch-metadata-20261110-v1/result.json) and [ordinary readiness completion checkpoint](capture-v10/Q/v12-readiness-epoch-metadata-20261110-v1/readiness-and-resume-checkpoint.json). The ordinary refresh completed 40 cells with zero new attempts. |
| Settled recorder losses | [Renewed acknowledgement result](capture-v10/Q/v12-recorder-loss-review-rebind-20261110-v1/result.json). Original evidence and prior reviews remain preserved; exclusions and charges are unchanged. |
| Resumed overhead measurements | [First resumed ledger snapshot](capture-v10/Q/v12-recorder-loss-review-rebind-20261110-v1/first-resumed-overhead-progress.json). It is a dated observation, not a permanently live counter or full-phase completion measure. |
| Source archive preparation | [Full local bundle readback](capture-v10/Q/v12-source-bundle-preparation-20261111-v1/readback.result.json): exact source-object membership and every member hash/size verified. Remote upload/readback and full campaign archive closure remain pending. |
| Meeting walkthroughs | [Study guide](../../../../reports/study-guide/edinburgh-study-guide.html) contains the saved real invocation, join and Parquet-page examples, with their evidence links and limits. |
| Final scientific results | Qualification completion, auxiliary measurements, discovery fits and candidate choice, confirmation, protected reserve capture/integrity, full archive closure, actual offline reproduction, final interpretation and cleanup remain required. No coefficients or accuracy claims are filled with planned values. |

The final documentation audit must still cover all 17 required journal sections in the approved plan, including the source-reading ledger, measurement dictionary, exact command explanations, usage, equations/coefficients, worked examples and safe resumption. The chronological entries below remain the record of actual commands and outcomes; intended commands are not evidence of execution.

<!-- PROJECT PROGRESSION READING MAP END -->
