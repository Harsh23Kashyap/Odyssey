# Measurement32 with one exact owner-approved cap9 exception

FROZEN STAGED CANDIDATE, not admitted or executed on the campaign. Active files and measurement-fault-context-v2 are unchanged. This successor includes only measurement control/runtime dependencies; it excludes fault execution. Unchanged transport, metadata, session S3, retry and no-reserve counter code is copied from the pinned reviewed v2 subjects; small explicit diffs identify every changed module. Large inherited adapter logic is retained with context/source pins changed, rather than reimplementing attribution/ACK/protocol machinery.

## Exact owner policy and identity honesty

Owner decision `calibration-r4-recovery-v1/owner-decision.approved.json` SHA830baab832aa70abf0b31aeef5ec09666b59f23b8e52d5b2d8782ffa271c4ab6 authorizes ONLY Q3-sf1-m3072-n1 effective cap9. Raw calibration cap remains8 and all other47 calibration/320 overhead cells remain8. The original9a538fe3 attempt stays charged and excluded; native RESOLUTION canonicalSHAf4b4db9f27cd031fde86a1184867350c82ad9743d461d4b6d4939cca6be523c4, proof438002... and appendreceipt864b... are required. No new unknown transport case is waived by this policy. Missing/pending/substituted/originaleligible outcome refuses. Timing values are not manufactured, original attempt is never invoked again and no cap is refunded.

The existing native `approved_cell_caps` CellState mechanism is used. Process-scoped campaign.configuration adds only the exact approved map to a deep copy of its normalized calibration definition; no on-disk config/source changes, base cap alteration, new native request field, runtime resource change or identity relabel. Raw config SHA and request scientific/resource values remain original. Both supervisor/builder definitions and child CLI receive the same explicit policy. At child transport entry the owner-policy module and receipt are action inputs; root-reviewed batch/ACK review binds the same reference; a journal event binds each new calibration DISPATCH ID/cell/effective cap/row digest to that policy without rewriting accounting rows. Hooks restore on exit.

Owner attribution is procedural evidence of the actual human reply, not cryptographic authentication. Replacing its document/hash or claiming engineering approval is refused.

## Cadence and proof bounds

Calibration/overhead one-batch maximum is32 worker attempts and32 new auditor sessions, with conservative allowance min(32,remaining cell attempts,shared block remaining,floor(global remaining/2),1536-analysis dispatches). Global15584, shared calibration634/overhead2291, auditor1536 and per-cell conditioning2/retained3 are unchanged. Native session jobs64 (not8) remain supported; fullGET bytebound remains8GiB. The original complete-session/identity/START-END/body/ledger-prefix checks stay in place. No retry of Invoke and no automatic next batch/phase.

Original per-dispatch stop/budget/cache/disk/request/auditor checks remain unchanged. This does not claim a new full source SHA sweep before every worker; ordinary source/bridge/gate sweeps remain at their existing boundaries. All unknown/partial/empty sessions and recorder/correctness failures still stop and require exact original recovery. Larger slices can hit unchanged8GiB audit proof cap; that is a recovery hold, not permission to increase proof limits or repeat queries.

Future consumers validating calibration after its ninth attempt must also carry this exact separately reviewed policy; unwrapped ordinary config stillcap8 and should fail closed. This package does NOT silently widen faults, auxiliary, discovery, confirmation or reserve. Their future policy integration needs separate review.

## Commands for root review only

Offline isolated tests (17 methods; FakeS3 subcases exercise real32-job67-object fullGET audit in both phases, corruption/missing/wrongphase refusal; result validator payload boundary is the inherited explicit fixture):

```
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s evidence/qualification/measurement-context32-cap9-v2 -p 'test_*.py'
```

After independent review, root alone may prepare a fresh PENDING baseline with live settled counters/gates (no SDK/ACK):

```
PYTHONDONTWRITEBYTECODE=1 python3 evidence/qualification/measurement-context32-cap9-v2/prepare_measurement_baseline.py --root "$PWD" --block calibration --output evidence/qualification/measurement-context32-cap9-v2/calibration-next.pending.json
```

Builder verifies package index, canonical6225/source8bf/buildf195, actual gates, no-reserve existence barriers, exact owner/recovery proof, and production read-only snapshot. It cannot approve. Root must independently preserve/review that exact output and create a distinct reviewed baseline with reviewer/status/current counters before any supervisor preflight. No reviewed baseline has been generated here. Main invocation remains blocked until then.

The source-index covers runtime and pending templates; builder is independently pinned in source-identities to avoid self-reference. No canonical source renewal is claimed or needed merely for these evidence-only wrappers; active source edit or scientific resource/gate change would require normal renewal.

Tests are isolated small trees/actual source-class extraction and pinned small owner/recovery documents. No actual campaign snapshot/baseline/preflight/apply, AWS, native build, VM or reserve data was accessed by the author. Original raw calibration was read only to bind the owner-authorized exact RESOLUTION row, as requested by root.

## Runpy namespace correction before operational review

Initial staged freeze is retained in history/pre-runpy-namespace-fix. Self-review found that patching imported campaign.configuration alone does not affect the configuration callable independently defined by runpy's __main__ execution. The final policy context intercepts ONLY exact pinned python/campaign.py with run_name __main__: it loads the same unchanged source once without automatic main, obtains the actual main/configuration shared function globals, installs only the explicit normalization callable there, invokes the original main once under normal argv, and restores the callable and runpy hook finally. All actual source bytes and original main function remain unchanged. Other runpy targets/names delegate unchanged. A fresh python-I regression imports the full actual campaign source, keeps original main/configuration, stubs only expensive telemetry/readiness policy and action dispatch boundaries, observes cap9 inside the original main path, asserts one execution, source/rawconfig hashes, restored namespace hooks and zero SDK imports. A second fresh-interpreter case raises from the original main dispatch boundary and verifies exception-path restoration. This is not a live controller preflight or proof of cloud admission.

## V2 exact ACK ownership repair

V1 and its actual failed run remain immutable. The sole behavior change in this successor is that root-reviewed-batch.json includes `run_id=self.run_id` and `batch=1`, satisfying the inherited exact ownership checker. Context paths/source pins/index/builder were renewed coherently; all32/cap9/global/auditor/no-reserve/source-proof limits remain unchanged. Actual previous signin failure dispatched no new worker and its ACK is already retired under the separately pinned recovery review; this successor never edits that history.

Three new isolated regressions execute supervisor _apply review/ACK creation and the actual inherited archival/ownership retirement methods on normal and child-exception exits. The exception test rejects ANY ownership/fallback note and requires ordinary retired-pointer shape (no failclosed fallback), exact history bytes, no active permit and unchanged synthetic ledgers. A foreign-review negative confirms cleanup without failed-create ownership override leaves an unowned ACK untouched. SDK invocation, actual baseline snapshot and fullGET work are not performed by these synthetic tests.
