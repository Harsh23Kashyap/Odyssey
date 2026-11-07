"""Refresh the journal's current-state panel from terminal receipts."""
import hashlib
import json
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path

cap = Path(__file__).resolve().parents[1]
out = cap / 'Q/current-recovery-status-v1'
out.mkdir(exist_ok=False)
read = lambda rel: json.loads((cap / rel).read_text())
assert read('evidence/actions/b1470431765e45eda78a46406ac29f4f/terminal.json')['result']['completed_cells'] == 40
assert read('Q/qualification-archive-cache-release-v1/run-v1/terminal.json')['release_bytes'] == 307546066
failed = read('evidence/actions/69afcc7f07804f468a026034b726b195/terminal.json')
assert failed['status'] == 'FAILED' and failed['error']['message'] == 'SESSION_OBJECT_GET_FAILED'
journal = cap.parent / 'ENGINEERING-JOURNAL.md'
before = journal.stat()
text = journal.read_text()
begin = '<!-- CURRENT ENGINEERING STATE BEGIN -->'
endmark = '<!-- CURRENT ENGINEERING STATE END -->'
start = text.index(begin)
end = text.index(endmark, start) + len(endmark)
old = text[start:end]
(out / 'prior-current-state-block.txt').write_text(old)
panel = f'''{begin}

## Current status ({datetime.now(timezone.utc).isoformat()})

ACTIVE; the complete research phase is not finished. The ordinary readiness refresh verified 40/40 cells with zero new attempts (action b1470431765e45eda78a46406ac29f4f). The metadata correction was installed by 9fb4afe430a64b2084b90c983a514d28. Frozen source 75d130aa and build 60f33b3f, and the native binaries, remain unchanged.

Three recent calibration attempts in Q6/SF5/6,144 MB/N1 have recorded correctness, full-trace completeness, archive completeness and benchmark eligibility. The resumed calibration action 69afcc7f07804f468a026034b726b195 then failed during archive auditing with AWS ExpiredToken. Attempt d0a9385c-af43-4606-833a-c42826fd3bf9 remains unresolved. Its original invocation response, metadata and request are retained; action 27bea7e7130e466da1111186f293ea2c prepared a hash-bound FINAL_INVOKE_RESPONSE proof. No outcome or retry is fabricated. Authentication renewal is pending, followed by auditor/session reconciliation and ordinary attempt reconciliation before further dispatch.

The V8 source package remains fully preserved and verified on S3: 102 members, 185,957,174 raw bytes, archive SHA f9b1a2614e57a2375648fdfceb603a872dceaa4d49162e4885d03da24aa235a0, closure SHA 416fb627863202a8e40e0427d0d8b999d14a3fd6179d70a80b34263098188b62. Its local compressed encoding was lawfully released; rehydrate and verify the exact archive before local replay. All current source/CAS/native member bodies remain retained.

Reviewed cache releases fe3e3fb65de54c9d991c95cf54bffbe2 and ef3018cc2d944626999eaf48ce211f43 recovered 196,437,700 and 307,546,066 bytes respectively, retaining exact restoration locators and prior full-GET proofs. The 48 GiB local floor and all attempt ceilings are unchanged. Recovery checkpoints are pushed through f5dafde61. The NumPy V2 archive has been built locally; its first preservation check refused missing audit flags before cloud calls, and the corrected local preservation audit is in preparation. No complete NumPy remote preservation claim is made.

Remaining work includes calibration and instrumentation qualification, overhead/fault and auxiliary suites, discovery, fitting and freezing models, confirmation, sealed-reserve collection without opening results, archive closure, offline reproduction, final report and scoped cleanup. No fitted granular model or overall completion percentage/ETA is established. Reserve contents remain unopened.

The prior current panel is preserved in capture-v10/Q/current-recovery-status-v1/prior-current-state-block.txt.

{endmark}'''
body = (text[:start] + panel + text[end:]).encode()
space = os.statvfs(journal.parent)
assert space.f_bavail * space.f_frsize >= 51539607552 + len(body) + 64 * 1024**2
temp = journal.with_name('.journal-recovery-' + uuid.uuid4().hex + '.tmp')
with temp.open('xb') as stream:
    stream.write(body)
    stream.flush()
    os.fsync(stream.fileno())
after = journal.stat()
assert (before.st_ino, before.st_size, before.st_mtime_ns) == (after.st_ino, after.st_size, after.st_mtime_ns), 'CONCURRENT_JOURNAL_CHANGE_TEMP_RETAINED'
os.replace(temp, journal)
print(json.dumps({'status': 'CURRENT_STATE_PANEL_UPDATED', 'prior_panel_sha256': hashlib.sha256(old.encode()).hexdigest()}))
