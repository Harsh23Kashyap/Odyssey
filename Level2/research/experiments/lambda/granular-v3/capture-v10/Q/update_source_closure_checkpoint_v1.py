"""Update human-facing status from actual archive, graph and gate outcomes."""
import hashlib
import json
import os
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path

cap = Path.cwd()
repo = cap.parents[5]
out = cap/'Q/source-closure-status-checkpoint-v1'
out.mkdir(exist_ok=False)
closure_path = cap/'Q/runtime99-source-delta-v1/package-v8-preservation-candidate/remote-closure-v8-candidate.json'
raw = closure_path.read_bytes()
assert hashlib.sha256(raw).hexdigest() == '416fb627863202a8e40e0427d0d8b999d14a3fd6179d70a80b34263098188b62'
closure = json.loads(raw)
assert closure['member_count'] == 102 and len(closure['objects']) == 6
now = datetime.now(timezone.utc).isoformat()
journal = cap.parent/'ENGINEERING-JOURNAL.md'
before_stat = journal.stat()
text = journal.read_text()
start = text.index('<!-- CURRENT ENGINEERING STATE BEGIN -->')
end = text.index('<!-- CURRENT ENGINEERING STATE END -->',start)+len('<!-- CURRENT ENGINEERING STATE END -->')
old = text[start:end]
(out/'prior-current-state-block.txt').write_text(old)
panel = f'''<!-- CURRENT ENGINEERING STATE BEGIN -->

## Current status ({now})

ACTIVE; the full research phase remains incomplete. The latest native readiness evidence covers 40/40 cells, but its current controller gate has not yet been refreshed. The readiness ledger remains 121 dispatches / 121 outcomes. No new scientific query was dispatched during this source/archive recovery.

The current frozen controller source is 75d130aaabf943daea8c538c73a16621614b09708033547e886d8322f39df8c5 and build metadata is 60f33b3f881838e0a48f7b49b16196ee9ad334c72b77cdc113451d7af16d0648. The five native artifacts remain unchanged. Full guarded verification previously passed 840 Python tests, auxiliary compatibility and 20 reference checks, using retained hosted native-test evidence.

Actual V8 source package preparation passed b2670fda594846b2b3e7f5ac116d21d4: 102 members / 185,957,174 raw bytes / 105,896,037 compressed bytes, including all 25 frozen source bodies and five native artifacts. Six conditional S3 PUTs and six complete GETs passed ee4d4146f9da46a7ae845bbeb4aee61e. The archive SHA is f9b1a2614e57a2375648fdfceb603a872dceaa4d49162e4885d03da24aa235a0. Offline closure 4d3a08a9da0342e89634f1354eac01c0 produced SHA 416fb627863202a8e40e0427d0d8b999d14a3fd6179d70a80b34263098188b62. The first closure reader failed on absent optional receipt fields; its versioned successor was validated against the actual receipts without altering them.

Six reviewed bridge/cap control documents were installed in 212f1c7d55fa474ab90475f9f58c4ba2, with production binding checks and preserved beforeimages. Ordinary forecast, input-identity and input-head gates were refreshed. Live validation of the existing qualified Lambda generation passed 76b0532ed86245b99de8a7c8828e181b. The default Python lacked CRT, and the SDK-only environment lacked NumPy; a dedicated offline-created runtime now verifies Python 3.14.7, boto3/botocore 1.43.103, NumPy 2.4.4 and CRT 0.36.0. Its CRT bytes match the archived SDK. The NumPy byte closure is being completed separately; V10 alone is not claimed to contain NumPy.

The next dependency is a metadata-only correction to the readiness native-epoch candidate/review/activation chain. The ordinary readiness action d228e4528d1d448883f6534d106e0bd1 refused READINESS_NATIVE_EPOCH_REVIEWED_CONTROLLER_GATE_REF_MISMATCH before dispatch. No gate is being bypassed. Every historical attempt stays charged, and the global 15,584 / readiness 231 ceilings are unchanged.

Verified cache releases retained exact remote recovery locators. The optional repeated six-object readback was cancelled before any object completed; it is not fresh proof. Original full-GET proofs remain the recovery basis. S3-primary storage and the unchanged 48-GiB local floor remain in force.

Remaining work includes current readiness/qualification, calibration, overhead/fault and auxiliary suites, discovery, model fitting and freeze, confirmation, sealed-reserve integrity, offline reproduction, final reporting and scoped cleanup. The model source contains grouped fitting and operator cross-fitting, and a separate model-refit4 command for exact discovery refitting; no fitted granular result is claimed. Reserve contents remain unopened. Overall percentage and final ETA are not yet verified.

The prior current-state block is preserved byte-for-byte in capture-v10/Q/source-closure-status-checkpoint-v1/prior-current-state-block.txt; its older “current” headings are historical snapshots.

<!-- CURRENT ENGINEERING STATE END -->'''
updated = text[:start]+panel+text[end:]
body = updated.encode()
vfs = os.statvfs(journal.parent)
assert vfs.f_bavail*vfs.f_frsize >= 51539607552+len(body)+64*1024*1024
temp = journal.with_name('.journal-source-checkpoint-'+uuid.uuid4().hex+'.tmp')
with temp.open('xb') as f:
    f.write(body);f.flush();os.fsync(f.fileno())
after_stat = journal.stat()
assert (before_stat.st_ino,before_stat.st_size,before_stat.st_mtime_ns) == (after_stat.st_ino,after_stat.st_size,after_stat.st_mtime_ns), 'CONCURRENT_JOURNAL_CHANGE_TEMP_RETAINED'
os.replace(temp,journal)
page = repo/'Level2/reports/study-guide/edinburgh-study-guide.html'
html = page.read_text()
matches = list(re.finditer(r'<p[^>]*id="checkpoint-w18-20261107".*?</p>',html,re.S))
assert len(matches) == 1
(out/'prior-study-checkpoint.html').write_text(matches[0].group(0))
new = f'<p id="checkpoint-w18-20261107"><b>Verified checkpoint, {now}:</b> The complete V8 source package is now preserved and verified on S3: 102 members, 185,957,174 raw bytes and six full object readbacks, including all 25 frozen source bodies and five native artifacts. Source archive SHA f9b1a2614e57a2375648fdfceb603a872dceaa4d49162e4885d03da24aa235a0; finalized closure SHA 416fb627863202a8e40e0427d0d8b999d14a3fd6179d70a80b34263098188b62. Six bridge/cap documents are installed and source/build remain 75d/60f with unchanged native binaries. Forecast and input gates are current, and live validation of the qualified Lambda generation passed. The readiness refresh stopped before dispatch on a stale verifier-hash metadata reference; its correction is under review. Historical native readiness remains 40/40, with no new scientific query claimed in this recovery. A complete controller environment is verified; a separate NumPy byte closure remains in preparation. Qualification, auxiliary measurements, discovery, fitted models, confirmation, offline reproduction and final reporting remain incomplete. The reserve remains unopened. These evidence counts do not define an overall completion percentage.</p>'
page.write_text(html[:matches[0].start()]+new+html[matches[0].end():])
print(json.dumps({'status':'CURRENT_JOURNAL_AND_STUDY_CHECKPOINT_UPDATED','prior_block_sha256':hashlib.sha256(old.encode()).hexdigest()}))
