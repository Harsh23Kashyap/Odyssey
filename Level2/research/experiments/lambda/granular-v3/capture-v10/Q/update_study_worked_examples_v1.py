"""Update the existing study checkpoint from independently verified evidence."""
import hashlib
import html
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

cap = Path(__file__).resolve().parents[1]
guide = cap.parents[4] / 'reports/study-guide/edinburgh-study-guide.html'
out = cap / 'Q/study-worked-examples-v1'
out.mkdir(exist_ok=False)
raw = guide.read_bytes()
text = raw.decode()
pattern = r'<p id="checkpoint-w18-20261107">.*?</p>'
matches = re.findall(pattern, text, flags=re.S)
assert len(matches) == 1
refs = [cap / 'Q/parquet-codec-example-v1/root-page-review-v1.json',
        cap / 'Q/calibration-invocation-brief-v1/current-generation-query-brief.json',
        cap / 'Q/calibration-invocation-brief-v1/transfer-only-brief-v2.json',
        cap / 'evidence/actions/0058bb7b1b114f959d235f17f4c0c0b0/terminal.json',
        cap / 'evidence/actions/f4b8ed730a3746ffb64f144375462710/terminal.json']
for path in refs: json.loads(path.read_bytes())
for path in refs[-2:]: assert json.loads(path.read_bytes())['status'] == 'SUCCEEDED'
note = f'''<p id="checkpoint-w18-20261107"><b>Verified checkpoint, {html.escape(datetime.now(timezone.utc).isoformat())}:</b> Current-worker readiness is complete for all 40 cells. Transfer calibration is active; these fetch-only attempts measure remote fetch and input verification, and do not execute SQL. The engineering journal now contains independently verified examples from a transfer invocation and a separate successful SQL readiness invocation (3772403c-53a1-45b0-a022-eaa56a94a849), including native join build and processing metrics. One captured lineitem/l_orderkey page has 37,727 compressed bytes, 37,721 expected uncompressed bytes validated by the decoder path, and a 9,257 ns Snappy codec elapsed span. A 13,764 ns values-decode span is one decoder call, not the entire page total. These elapsed timers overlap and are not OS CPU time or additive query-wall components. The examples establish direct measurement capability; they are not campaign averages or validation results. Source and NumPy dependency archives are preserved on S3 with bounded local caching and exact restoration records. Further qualification, auxiliary measurements, discovery, model fitting and freezing, confirmation, offline reproduction and final reporting remain incomplete. The reserve remains unopened. No overall completion percentage or end-to-end ETA has yet been verified.</p>'''
(out / 'prior-paragraph.html').write_text(matches[0])
assert guide.read_bytes() == raw
updated = re.sub(pattern, lambda _: note, text, count=1, flags=re.S).encode()
with guide.open('wb') as stream:
    stream.write(updated); stream.flush(); os.fsync(stream.fileno())
result = {'status': 'STUDY_GUIDE_UPDATED', 'guide': str(guide),
          'prior_sha256': hashlib.sha256(raw).hexdigest(),
          'new_sha256': hashlib.sha256(updated).hexdigest(),
          'references': [{'path': str(p.relative_to(cap)), 'sha256': hashlib.sha256(p.read_bytes()).hexdigest()} for p in refs]}
(out / 'result.json').write_text(json.dumps(result, indent=2) + '\n')
print(json.dumps(result))
