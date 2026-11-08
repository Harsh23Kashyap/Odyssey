from pathlib import Path
import hashlib,json
r=Path(__file__).resolve().parents[1];repo=r.parents[5]
p=repo/'Level2/reports/study-guide/edinburgh-study-guide.html';q=r/'Q/study-calibration-checkpoint-v2';q.mkdir()
raw=p.read_bytes();s=raw.decode();old='ordinary qualification stopped before dispatch at a stale readiness-epoch verifier reference. The reviewed three-document renewal is installed and the actual full production native/readiness context passes. Dispatch is currently waiting for byte-preserving storage recovery to restore the unchanged 48 GiB free-space floor. Remaining work includes qualification, auxiliary measurements, discovery, fitted models, confirmation, unopened reserve capture, archive/offline reproduction, reporting and scoped cleanup.'
new='current-worker readiness is complete for all 40 cells, with platform evidence complete for that current cohort. Stress recertification records 14 complete and two exhausted cells; strict expected-failure accounting retains two platform gaps and does not admit those failures as scientific measurements. Calibration recertification records 47 complete and one exhausted cell, with archive audit closed. Calibration platform-evidence collection is running; its gate has not yet passed. Verified storage recovery restored the unchanged 48 GiB dispatch floor without changing logical evidence bytes or the current worker binaries. Remaining work includes qualification, auxiliary measurements, discovery, fitted models, confirmation, unopened reserve capture, archive/offline reproduction, reporting and scoped cleanup.'

assert s.count(old)==1
(q/'before.html').write_bytes(raw);updated=s.replace(old,new).encode();p.write_bytes(updated)
with (q/'result.json').open('x') as f:json.dump({'status':'STUDY_CHECKPOINT_CORRECTED_FROM_ACTUAL_TERMINAL_RECEIPTS','before_sha256':hashlib.sha256(raw).hexdigest(),'after_sha256':hashlib.sha256(updated).hexdigest(),'query_invoked':False,'source_changed':False},f,indent=2)
print('Study checkpoint updated')
