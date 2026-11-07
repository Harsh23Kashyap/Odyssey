"""Publish receipt-backed reconciliation and NumPy preservation status."""
import hashlib
import json
import os
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path

cap = Path(__file__).resolve().parents[1]
proof_path = cap / 'Q/controller-numpy-closure-v2/preservation-v2-final/runs/a2fd79d0-ee88-4707-9e48-0c8d31a91036/terminal.json'
proof = json.loads(proof_path.read_text())
assert proof['status'] == 'NUMPY_CLOSURE_S3_FULL_GET_VERIFIED_NOT_ADMISSION'
assert len(proof['objects']) == 6 and all(row['full_get_sha256_verified'] is True and row['get_http_status'] == 200 for row in proof['objects'])
with (cap / 'evidence/raw/calibration.jsonl').open('rb') as stream:
    stream.seek(max(0, stream.seek(0, 2) - 2000000))
    rows = [json.loads(line) for line in stream.read().splitlines()[1:]]
settled = [row for row in rows if row.get('record_type') == 'OUTCOME' and row.get('attempt_id') == 'd0a9385c-af43-4606-833a-c42826fd3bf9']
assert len(settled) == 1 and settled[0]['qualification']['benchmark_eligible'] is True
out = cap / 'Q/authenticated-recovery-checkpoint-v1'
out.mkdir(exist_ok=False)
now = datetime.now(timezone.utc).isoformat()
summary = f'''Verified checkpoint, {now}: AWS identity was verified for account 356764711652/user harsh. Original-response reconciliation ac2ec43e09e54dd899c9df0fa508daa3 settled d0a9385c-af43-4606-833a-c42826fd3bf9 without rerunning the query; correctness, full trace, archive, platform, identity and cleanup qualification are all true. Calibration has resumed through its ordinary guarded entrypoint.

NumPy preservation action f75a6dfee8764e1c8968565032e9c63d completed six conditional PUTs and six complete GETs. Archive 9257eb0feb5379e948ee16d75e37deb234d8ee5815d8d378ab280e501d34573a is 15,225,440 bytes; its manifest, descriptor, builder/test/uploader source bundle, audit and exact root review were also read back completely. This supplements the retained SDK/CRT environment evidence; macOS system-library boundaries remain explicit. The original audit failure is retained and the corrected evidence is in preservation-v2-final.

Readiness is verified at 40/40; reviewed historical archive releases recovered 196,437,700 and 307,546,066 bytes. Frozen controller source 75d130aa/build 60f33b3f and qualified native artifacts remain unchanged. All original attempts remain charged, storage and resource limits remain enforced, and reserve contents remain unopened.

The full research phase remains incomplete: calibration/qualification, overhead and fault checks, auxiliary measurements, discovery, model fitting and freezing, confirmation, sealed reserve capture, archive verification, offline reproduction, final reporting and scoped cleanup still require their actual acceptance evidence. No overall percentage or final ETA is established.'''
journal = cap.parent / 'ENGINEERING-JOURNAL.md'
before = journal.stat()
text = journal.read_text()
begin = '<!-- CURRENT ENGINEERING STATE BEGIN -->'
endmark = '<!-- CURRENT ENGINEERING STATE END -->'
start = text.index(begin)
end = text.index(endmark, start) + len(endmark)
(out / 'prior-current-state-block.txt').write_text(text[start:end])
body = (text[:start] + begin + '\n\n## Current status\n\n' + summary + '\n\nPrior current panel: capture-v10/Q/authenticated-recovery-checkpoint-v1/prior-current-state-block.txt\n\n' + endmark + text[end:]).encode()
space = os.statvfs(journal.parent)
assert space.f_bavail * space.f_frsize >= 51539607552 + len(body) + 64 * 1024**2
temp = journal.with_name('.journal-authenticated-' + uuid.uuid4().hex + '.tmp')
with temp.open('xb') as stream:
    stream.write(body); stream.flush(); os.fsync(stream.fileno())
after = journal.stat()
assert (before.st_ino, before.st_size, before.st_mtime_ns) == (after.st_ino, after.st_size, after.st_mtime_ns), 'CONCURRENT_JOURNAL_CHANGE_TEMP_RETAINED'
os.replace(temp, journal)
guide = cap.parents[4] / 'reports/study-guide/edinburgh-study-guide.html'
html = guide.read_text()
pattern = r'<p id="checkpoint-w18-20261107">.*?</p>'
matches = re.findall(pattern, html, re.S)
assert len(matches) == 1
(out / 'prior-study-paragraph.html').write_text(matches[0])
paragraph = '<p id="checkpoint-w18-20261107">' + summary.replace('\n\n', ' ') + '</p>'
guide.write_text(re.sub(pattern, lambda _: paragraph, html, count=1, flags=re.S))
print(json.dumps({'status': 'JOURNAL_AND_STUDY_AUTHENTICATED_CHECKPOINT_UPDATED', 'numpy_proof_sha256': hashlib.sha256(proof_path.read_bytes()).hexdigest()}))
