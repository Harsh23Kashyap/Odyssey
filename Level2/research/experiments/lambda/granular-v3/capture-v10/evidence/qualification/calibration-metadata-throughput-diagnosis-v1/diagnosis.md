# Calibration filesystem metadata diagnosis

Scope: read-only source inspection and the existing one-second process sample. No validator, full body pass, SDK, campaign lock, or live-context mutation was run. This is a future optimization proposal, not approval or a measured speedup.

## What the evidence establishes

The saved `calibration-preflight-observations-v1/after-vm-preservation-1/process-sample.txt` reports 752 main-thread samples; one visible branch contains 364 `os_lstat` samples. It establishes filesystem metadata activity during that interval, not Python function attribution or a whole-run percentage. Parent-observed subject preparation was about 379 seconds; the prior 16-attempt batch was about 5369 seconds (335.6 seconds per attempt including startup/worker/archive work). Those timings do not isolate a single checker.

## Concrete repeated work

* `python/archive.py:22` `contained` resolves the root, checks leaf symlink, calls `candidate.resolve()` (which itself walks components), then explicitly walks every ancestor with `is_symlink`. Every `calibration_epoch_admission.read` (`:15`) uses it. Cost is at least O(references × path depth), with overlapping directory prefixes revisited; this is not proof of O(N²).
* `archive.verify_sources` (`:379`) calls `campaign.source_identity` (`campaign.py:324`), which enumerates source_paths and hashes every live source. It then independently calls source_paths again, then hashes both live and archived bodies for each freeze row. Thus the live source body is read at least twice within this single routine; namespace enumeration also repeats.
* Epoch `source_paths` (`calibration_epoch_admission.py:39`) hashes finite historical references and calls runtime.source_refs; `calibration_epoch_runtime.source_refs` (`:71`) individually `_read`s every archived original-source object. Each `_read` (`:8`) walks ancestors with is_symlink before hashing. These are fresh integrity checks, but repeated physical references can occur across logical roles and callers.
* `RuntimeContext.verify_current` (`calibration_epoch_runtime.py:42`) invokes verify_sources, then freshly rehashes archived_source_map and controller._source_map_from_freeze (`controller.py:585`), derives both native maps, and hashes package/layer bytes. Epoch validate_creation_source (`admission.py:77`) subsequently calls source_paths and verify_native_input_equivalence again. No evidence here justifies dropping any logical obligation.
* V5 builder `propose` (`prepare_subject.py:87–110`) captures the complete native_preflight once, with context refs rechecked afterward. Runner `native_preflight` (`resume_batch.py:210`) independently does so before the ACK/ordinary CLI. These are separate intentional trust boundaries, not one cache opportunity.
* `controller.py:2298–2299` invokes admit_dispatch specifically for calibration. `admission.py:163–168` reloads the admitted epoch, including the static validation above. Hence this expensive path is per calibration attempt, not only per batch. Ordinary future blocks do not use this calibration branch. Existing native budget/fatal/pending/trace checks must remain fresh.
* V5 cache checks (`resume_batch.py:329–341`) are separately before/after preparation and before ACK; they enumerate active remote-archive manifests and usage under their own lock. The sample cannot apportion their cost versus source checks. Preserve their allocation/free-space/pending checks.

## Smallest bounded future proposal

Keep the existing full-source validation semantics and each current call boundary. Within ONE invocation of a full validator, create an explicit short-lived pass object: canonical lexical path + expected SHA + byte length identify a physical read; retain EVERY logical binding and reject conflicting expectations. Read every unique physical body freshly in that pass, with descriptor-bound O_NOFOLLOW ancestor traversal and bounded directory FD reuse. Perform the complete original native source namespace enumeration and final directory/leaf identity checks before returning. Discard all state on return/failure. No success cache across dispatches, gates, ledger changes, process boundaries, or callbacks.

First target the duplicate source_identity/source_paths/live-body loop inside verify_sources, then share that same fresh pass only with the immediately nested explicit runtime/historical checks if their complete logical union and ordering can be represented. Do not globally monkeypatch digest, contained, pathlib, or return old gate successes. No cached stat-only acceptance. A stable lock-disciplined checkpoint is the claim; no atomic concurrent-filesystem snapshot claim.

Expected algorithmic improvement is repeated ancestor traversal approaching distinct directory-prefix count rather than reference-depth sum, and fewer duplicate full-byte reads within that same pass. No wall-clock or multiplicative benefit is defensible before real parity/timing. The previously staged fresh-pass/shadow prototypes are research inputs, not installed or qualified authorities.

## Required validation before any future adoption

1. Compare complete baseline/candidate logical reference vectors, rejection categories, namespace membership, native maps and worker/layer ZIP identities on the actual frozen subject; run both fresh before/after passes with coherent immutable source pins.
2. Negative cases: same-size body mutation, duplicate/conflicting SHA or size, changed binding/index/config, missing or inserted Rust/vendor/controller source, ancestor/leaf symlink replacement, rename, directory replacement, hardlinks, concurrent mutation at allowed boundaries, FD eviction/exhaustion, and failed finalizer. A second pass must rehash all unique bodies.
3. Test actual builder preparation, runner pre-ACK and controller per-attempt paths separately; preserve thirteen gates, stop/ACK crash cleanup, settled ledger accounting, global/shared/per-cell caps, fatal/pending checks, cache floor, qualified worker/config identity, original full GET/trace details and independent audit semantics.
4. Only then normal finite source-contract review, full local tests/source freeze/build/native equivalence and affected gate renewal. No active current batch change and no scientific-plan reduction.
