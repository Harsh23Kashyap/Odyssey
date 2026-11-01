# Embedded worker catalog and current-source provenance bridge

Observed 2026-11-01T07:38:01.134913+00:00. DOC ONLY. No catalog, worker, source, gate, build, runtime configuration or admission change. No SDK, operational lock, validator, native source scan, trace download or protected-data access.

**Embedded legacy source declarations are not current attestations.** The original catalog bytes remain intact. This document supplies a separate observed-byte/source-callsite map; it does not silently replace its declarations or certify semantic equivalence.

## Current authority and original document

- Current catalog: `config/worker-measurement-catalog.json`, 53282 bytes, SHA-256 `ba6cae6f294959070a7ae7ec07c584544f1ce4f58233e840cf56f4e0c2c50d90`.
- Its exact current freeze row: `{"archived_path": "evidence/source/objects/ba6cae6f294959070a7ae7ec07c584544f1ce4f58233e840cf56f4e0c2c50d90", "bytes": 53282, "path": "config/worker-measurement-catalog.json", "sha256": "ba6cae6f294959070a7ae7ec07c584544f1ce4f58233e840cf56f4e0c2c50d90"}`.
- Live catalog and that archived object were independently compared byte-for-byte. The current freeze thus binds the catalog as an original document **containing older declarations**; it does not make those embedded declarations current.
- Current source freeze: 15135004 bytes, SHA-256 `68bf377ede264fbcdc77e3013b244ca868d2c3b116cbc7f10f813d61dcf3ea69`. Current build manifest: 7610 bytes, SHA-256 `628c29f31b101dd8794b207b656f2da362cc925f01c5e9c30049764b2dadab2a`.
- Build source identity `68bf377ede264fbcdc77e3013b244ca868d2c3b116cbc7f10f813d61dcf3ea69` matches the observed freeze. Package identity `8c5f42192fa57cb3315b9f027ca2a239bd6ae3eaf01c09c0f9ad3b2a2f6a20ea` and layer identity `613d82e995075e5712363269d3f56a577908a34fa0ee6edb7a8dbbe7faa29db7` are read from the genuine current manifest, not reissued here. Worker package body, ZIP/native equality, deployment and current source closure were not revalidated.

## Six declaration-to-current joins

| Logical source | Embedded declared SHA | Recovered declared object bytes | Current source bytes/SHA | Current archived object | Declared/current equal? |
|---|---|---|---|---|---|
| `src/application_timing.rs` | `18061437f8ff3354409cb5d4d107cfc9d7c77d3289f3e85520f8b58b2711457a` | 12598; `evidence/source/objects/18061437f8ff3354409cb5d4d107cfc9d7c77d3289f3e85520f8b58b2711457a` (full SHA checked) | 12598; `18061437f8ff3354409cb5d4d107cfc9d7c77d3289f3e85520f8b58b2711457a` | `evidence/source/objects/18061437f8ff3354409cb5d4d107cfc9d7c77d3289f3e85520f8b58b2711457a` | True |
| `src/input_verification.rs` | `10987af54e5c8afea5d2d06335a7ec2c7975a3124b61672e7bdfa4f0de1e3a52` | 16737; `evidence/source/objects/10987af54e5c8afea5d2d06335a7ec2c7975a3124b61672e7bdfa4f0de1e3a52` (full SHA checked) | 17502; `b57dea925c487393faa5c4abe433ac1e3cd5199a3d644e384c6abc078171befd` | `evidence/source/objects/b57dea925c487393faa5c4abe433ac1e3cd5199a3d644e384c6abc078171befd` | False |
| `src/s3.rs` | `b147e4705e54c0a5aeb66a2cb190300dc276512021045cb051b7bb41b1e2c516` | 64578; `evidence/source/objects/b147e4705e54c0a5aeb66a2cb190300dc276512021045cb051b7bb41b1e2c516` (full SHA checked) | 74431; `7ad91a2a4b1429eb78a3ffd3a851e650b04878b9c35ac0c0a76c5e64f9b47154` | `evidence/source/objects/7ad91a2a4b1429eb78a3ffd3a851e650b04878b9c35ac0c0a76c5e64f9b47154` | False |
| `src/bin/bootstrap.rs` | `00a7e3152332505e9aae3ad5380d0b3ba8ad752a6fd42af691618e3fa650b0af` | 72908; `evidence/source/objects/00a7e3152332505e9aae3ad5380d0b3ba8ad752a6fd42af691618e3fa650b0af` (full SHA checked) | 76366; `78f4af29911236d913a5f6875f9fa390385fa5527c60484c004179c02a7f4c39` | `evidence/source/objects/78f4af29911236d913a5f6875f9fa390385fa5527c60484c004179c02a7f4c39` | False |
| `src/lib.rs` | `5bcc244f568cb9fa5db1da0cc3160fa66d32de9dd67fc19fe359437af31a4a9a` | 53616; `evidence/source/objects/5bcc244f568cb9fa5db1da0cc3160fa66d32de9dd67fc19fe359437af31a4a9a` (full SHA checked) | 55719; `0b6a67198c81e58f0422f5647f4ce1734fbbfbe8fa0368c1dfbce7eec0489050` | `evidence/source/objects/0b6a67198c81e58f0422f5647f4ce1734fbbfbe8fa0368c1dfbce7eec0489050` | False |
| `src/auxiliary.rs` | `ec39ed019b389de905711f5ce18c569db11e3e5c3076289ec9559b16fe7c7a32` | 51758; `evidence/source/objects/ec39ed019b389de905711f5ce18c569db11e3e5c3076289ec9559b16fe7c7a32` (full SHA checked) | 51755; `2da76dffbfb35071a1c021b937421d5576140a95d00a11508267bed33e3d79c3` | `evidence/source/objects/2da76dffbfb35071a1c021b937421d5576140a95d00a11508267bed33e3d79c3` | False |

All six declared source bodies are recoverable as exact hash-addressed local objects and were freshly hash-checked; all six current live bodies match their current freeze rows and archived objects. Five differ from the catalog declaration; application_timing matches. This is byte provenance, not proof of unchanged semantics. For the five older objects, this bounded audit did not locate or execute an original producer/identity receipt binding that historical object to a particular compiled worker. Existence under a hash address is not such a receipt. Those historical execution joins remain separate evidence work, not permission to treat the old catalog as current.

## Entry/callsite correspondence without catalog replacement

The catalog has 39 declared measurements; it is not a list of all dynamic vendor events. Thirty-eight literal source anchors still occur in current source text. The remaining anchor is `let uploaded =` for application_completion_observer.publish_ns; current bootstrap.rs1195 spells `let uploaded=` and records publish_ns around upload_telemetry_artifact. Removing whitespace finds that textual anchor too. This is a concrete locator correction, **not a semantic-equivalence test**: timing boundary, error handling, scope and payload semantics still require source review and actual evidence.

The finite capability map is `evidence/qualification/plan4-finite-capability-matrix-v1/AUDIT.md`, 26524 bytes, SHA-256 `c4ef20c772dd08f70cf729a63c71ff5bb1953f35665cafacb691c0d157732a3d`. It lists actual filter/projection/join/aggregate/sort/Top-K/repartition/spill labels, Parquet preparation/codec/decoder paths and public SDK attempt/signing/body/local-write hooks. Its S/L/A distinctions stand: source presence, executed local scenario evidence and saved AWS runtime coverage are different facts.

## External corrected documentation: allowed use and remaining gaps

A separately reviewed external corrected catalog/callsite document can accurately pin current source hashes/line anchors and declare DIRECT versus MERGED versus NOT_INSTRUMENTED boundaries **without modifying the embedded catalog or binary**. It can serve as a human-readable current-source inventory and preserve the original artifact for historical replay. It cannot replace canonical source/build identities, satisfy a machine consumer expecting the embedded catalog pin, retroactively certify an old binary, alter admission criteria, or assert every hook executed in the current AWS runtime. Any machine use or canonical replacement must pass its ordinary reviewed source/contract process.

- Task creation/enqueue independent timestamp pairs are **NOT_INSTRUMENTED** in the inspected input path; acquire/queue wait and object/task contexts are directly recorded.
- Local close is a post-drop event, **MERGED/NOT_INSTRUMENTED** for separate awaited close duration/error; flush is directly measured. Do not rename destructor elapsed as a syscall measurement.
- Signing/transmit/headers are direct public hooks; DNS/connect/TLS/socket/remote server components are not independently measured in those hooks. They are **NOT_INSTRUMENTED** here, not declared UNSUPPORTED by assertion.
- Filter selection/output, casts/arithmetic, full-sort keys/lexsort/materialization, spill IPC encode/write/read-decode and some join/merge helpers are **INCLUSIVE/MERGED**, not exclusive component sums.
- The existing predicate-preparation local scenario establishes a special branch was exercised under its explicit pushdown setting; it does not establish ordinary AWS pushdown configuration.
- Fresh current overhead/fault/resource/platform/trace/correctness qualification and actual per-label conditional-path evidence remain ordinary admission requirements. This bridge issues no scientific GO and makes no source/runtime behavior-equivalence claim.

## Bounded observations

Only the seven named current freeze entries, the six declared source objects, six current source objects, small manifest/catalog documents and previously generated capability Markdown were considered. No full native map reconstruction, entire historical freeze scan, archive/body download, model fitting or data capture occurred. The current catalog source mismatch is documented rather than repaired in place.

## Source clarification: task construction and semaphore landmarks

This clarification supersedes any interpretation of “task-created/enqueued pairs not independently instrumented” as “there is no pre-spawn creation landmark.” The actual source retains more than a first-poll-only parent.

`src/s3.rs:535–545` creates a file-scoped context and clones taskctx, then evaluates `ctx.instrument("s3.object", async move { ... })` as the argument to `tasks.spawn(...)`. Rust evaluates that argument before entering spawn. `TraceContext::instrument` at `crates/granular-trace/src/lib.rs:2798–2814` synchronously allocates the span ID and, **when enabled**, emits Kind::Begin/Outcome::Enter and captures its start Instant in the constructor. Therefore the s3.object Begin timestamp is a **pre-spawn instrumented-future construction landmark**, not first poll. It does not claim to timestamp the beginning of all preceding context allocation/clone work or isolate spawn CPU cost.

The async body starts only when polled: s3.rs545 records local start/wait Instants, awaits semaphore acquire, then records queue_wait_ns and emits s3.semaphore.acquired at546. Existing source thus retains (1) construction/pre-spawn Begin, (2) semaphore-acquired event, and (3) the inclusive elapsed wait started immediately before acquire. The construction-to-acquire interval includes spawn/scheduling until first body poll, small body setup, semaphore waiting and instrumentation overhead; it must not be labeled pure queue wait. The separately measured queue_wait_ns excludes pre-first-poll scheduling. Its internal wait-start Instant is not itself a dedicated timestamped enqueue event. A derived enqueue estimate from acquire minus wait would inherit clock/event-placement overhead; it is not a newly observed exact event.

Instrumented::poll at2970–3037 emits async.poll outcome/duration and enters the child span; it has a fallback Begin when start is absent, but in the normal enabled construction path start is already Some. Disabled instrumentation emits neither constructor Begin nor normal enabled-path trace events, so no landmark can be invented. A future dropped before completion emits Cancelled/Panicked End via PinnedDrop2956–2967 when a start exists; loss/trace completeness remains a separate qualification condition.

Correct classification: **DIRECT pre-spawn construction landmark + DIRECT acquire event/wait duration, with INCLUSIVE/MERGED construction-to-acquire lifecycle elapsed**. Independent “task allocation begins/ends,” isolated spawn CPU and an explicit semaphore-enqueue event pair remain **NOT_INSTRUMENTED** separately. No new instrumentation is justified merely to recover a creation landmark already present. This source-only clarification does not establish that a given saved AWS trace includes the complete event pair or every occurrence. Local post-drop close remains a post-drop event, never relabeled as a timed close syscall.

Clarification source pins: `crates/granular-trace/src/lib.rs`, 166726 bytes, SHA-256 `74f59a5bf907e20bae1fcfd6642c2366a9b4261ed66110cb371ad5f95b40cbbd`; `src/s3.rs`, 74431 bytes, SHA-256 `7ad91a2a4b1429eb78a3ffd3a851e650b04878b9c35ac0c0a76c5e64f9b47154`. No code/trace/SDK/QEMU/lock operation.
