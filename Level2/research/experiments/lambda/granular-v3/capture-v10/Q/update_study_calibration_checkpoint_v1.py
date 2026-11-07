"""Refresh the study guide from verified receipts, preserving its prior paragraph."""
import hashlib
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

cap = Path(__file__).resolve().parents[1]
guide = cap.parents[4] / 'reports/study-guide/edinburgh-study-guide.html'
assert guide.is_file(), guide
out = cap / 'Q/study-calibration-checkpoint-v1'
out.mkdir(exist_ok=False)
raw = guide.read_bytes()
text = raw.decode()
pattern = r'<p id="checkpoint-w18-20261107">.*?</p>'
matches = re.findall(pattern, text, flags=re.S)
assert len(matches) == 1
readiness = json.loads((cap / 'evidence/actions/b1470431765e45eda78a46406ac29f4f/terminal.json').read_text())
release = json.loads((cap / 'Q/selected-archive-cache-release-v1/run-v1/terminal.json').read_text())
assert readiness['result']['completed_cells'] == 40
assert release['status'] == 'RELEASED_TWO_LOCAL_ARCHIVE_COPIES'
note = f'''<p id="checkpoint-w18-20261107"><b>Verified checkpoint, {datetime.now(timezone.utc).isoformat()}:</b> The complete V8 source package is preserved and verified on S3 (102 members; 185,957,174 raw bytes; six complete object readbacks), including 25 frozen source bodies and five native artifacts. The native-epoch metadata correction is installed, and the ordinary readiness refresh verified all 40 cells with zero new attempts. Three recent calibration attempts in Q6/SF5/6,144 MB/N1 have recorded correctness, full trace, archive completeness and benchmark eligibility. The following batch paused at the local storage guard after two additional settled attempts. A reviewed release of two historical archive cache copies recovered 196,437,700 bytes, with exact remote restoration records retained; calibration has resumed through its normal guarded entrypoint. The source archive itself is remote-only and must be rehydrated and hash-checked before any local archive replay. NumPy dependency archival remains incomplete because its stricter temporary-space guard refused the build. Qualification, auxiliary measurements, discovery, fitted models, confirmation, offline reproduction and final reporting remain incomplete. The reserve remains unopened. These evidence counts do not establish an overall completion percentage.</p>'''
(out / 'prior-paragraph.html').write_text(matches[0])
assert hashlib.sha256(guide.read_bytes()).digest() == hashlib.sha256(raw).digest()
guide.write_text(re.sub(pattern, lambda _: note, text, count=1, flags=re.S))
with guide.open('rb') as stream:
    os.fsync(stream.fileno())
print(json.dumps({'status': 'STUDY_GUIDE_CHECKPOINT_UPDATED', 'guide': str(guide), 'prior_sha256': hashlib.sha256(raw).hexdigest(), 'new_sha256': hashlib.sha256(guide.read_bytes()).hexdigest()}))
