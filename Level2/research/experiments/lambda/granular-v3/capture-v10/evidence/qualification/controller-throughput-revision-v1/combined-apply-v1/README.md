# Combined controller-only revision apply recipe

## State

Prepared for review only; no active files were changed. `apply_recipe.py --prepare-only` validates all 11 target files, the pinned cap-consent receipt, current source-freeze closure, and old/next worker-input sets without mutation.

The apply guard is **currently closed**: attempt `e760a375-3e48-40f7-9dc1-39721a7613e4` has one dispatch but no `OUTCOME` or `RESOLUTION` record in `evidence/raw/readiness.jsonl`. The apply script will refuse `--apply` until a terminal record is present. It also refuses while the campaign flock is held or a live `python/campaign.py` process for this capture is present.

## Bound source set

`apply-manifest.json` binds every destination's prior active SHA256 (or required absence for new files) and staged SHA256. It also binds the unchanged source-freeze SHA256, owner consent receipt, existing Q3 approval, exact approved quote/call/cell caps, e760 settlement guard, and the old/next worker-input set preflight. The script pins the manifest's SHA256.

The canonical cap-consent receipt remains `evidence/receipts/approvals/readiness-cell-cap-amendment-2026-10-26.json`, SHA256 `6c79d5c811f3c0e4350b773f67e23cdb3a2b42e14f66ee81e923f91a8f7a88bf`. The new `python/readiness_cell_cap_amendment.json` target is an exact byte-for-byte mirror of that approved receipt so the source closure includes the bytes under the Python tree that the current strict worker-reuse predicate excludes. The existing Q3 receipt remains bound at SHA256 `af648fe9bdc5b2efc5c3bc44e4e1ce072ada26c8521232168788d5f67ba56342`. The amendment keeps the global attempt ceiling at 15,584 and shared-readiness ceiling at 181.

The staged file set contains controller and operation throughput work, the three-cell budget amendment, and model source-pin enforcement plus regression tests. No Rust, Cargo manifests/lockfiles, SQL, config, vendor code, or worker binaries are targets. The new source-closure paths are the Python approval mirror and two new test files; all three are under `python/` or `tests/`.

## Worker-input set preflight

Before backup or apply, the recipe imports the current production `archive.source_paths` and `campaign.requires_worker_rebuild`, asserts the current source closure exactly matches the frozen manifest, verifies current source bytes against the freeze and content-addressed source objects, and asserts the staged `requires_worker_rebuild` function is AST-identical to the active one. It then computes the next source path set from the frozen set plus the exact three additions in the manifest, filters both sets through the unchanged predicate, and requires identical worker-input membership, count 24,413, and set SHA256 `6b3e707d3994102d1bf410364f236d2259fc462aa68a93a1c56930a18194ec6b`. The current source-closure verification also confirmed the existing 24,520-path freeze. The recipe does not broaden the worker-rebuild predicate. The later strict build reuse performs its own byte-by-byte checks.

## Apply safeguards

`--prepare-only` verifies manifest, approvals, source freeze and source closure, source path set, worker-input set, active preimages, and staged hashes. It does not inspect the e760 terminal condition and does not mutate files.

`--apply` additionally requires: (1) exact cap-consent content and SHA; (2) unchanged source freeze; (3) all expected active preimages/new-file absences; (4) one e760 dispatch plus an `OUTCOME` or `RESOLUTION`; (5) no active campaign lock or matching controller process. It creates a complete backup directory in a temporary sibling, fsyncs its files and manifest, and atomically renames that directory into place before replacing any active target. Replacements are atomic per file. On a replacement failure it restores prior files from the verified backup and removes only newly created files whose bytes still match the staged hash. It records a hash-bound apply receipt after successful verification.

Run only after the e760 terminal record appears and root reviews the exact manifest:

```sh
python3 evidence/qualification/controller-throughput-revision-v1/combined-apply-v1/apply_recipe.py --prepare-only
python3 evidence/qualification/controller-throughput-revision-v1/combined-apply-v1/apply_recipe.py --apply
```

Do not run the second command while the e760 guard is unsettled.

## Post-apply verification recipe

After applying, run the focused Python tests and syntax checks:

```sh
PYTHONPATH=python python3 tests/test_archive_throughput_revision.py
PYTHONPATH=python python3 tests/test_cell_cap_amendment.py
PYTHONPATH=python python3 tests/test_models.py
PYTHONPATH=python python3 tests/test_model_source_pin.py
python3 -m py_compile python/controller.py python/operations.py python/budget_policy.py python/archive.py python/campaign.py python/models.py
```

Then refresh the local source identity and freeze before any dependent campaign action. Because `references` and later gates bind their inputs, refresh gates in dependency order as needed:

```sh
python3 python/campaign.py prepare
python3 python/campaign.py references
python3 python/campaign.py verify-local
python3 python/campaign.py freeze-source
python3 python/campaign.py build --reuse-identical-worker
```

The explicit worker-reuse path is `campaign.requires_worker_rebuild` (`python/campaign.py:299-309`) and `build(..., reuse_identical_worker=True)` (`python/campaign.py:391-530`), exposed by `--reuse-identical-worker` (`python/campaign.py:1140-1145`). It excludes Python and tests from worker-rebuild inputs, then verifies the prior frozen worker inputs, prior package binaries, build command/toolchain, launcher source and binary before copying prior artifacts. This is a strict reuse gate, not a blanket no-build promise. The recipe has not run these commands.

Staged component evidence: archive/controller 13 mocked tests; cap amendment 17 tests in a temporary tree; model source-pin dispatch 5 tests; model suite 29 tests. These results are component evidence, not a combined active-tree test run.
