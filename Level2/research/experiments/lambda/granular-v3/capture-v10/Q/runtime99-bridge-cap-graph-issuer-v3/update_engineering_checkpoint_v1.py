"""Record actual remote source closure and validated bridge, with readiness pending."""
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
project = ROOT.parents[5]
closure = ROOT / 'Q/runtime99-source-delta-v1/composite-remote-closure-v6-candidate.json'
assert hashlib.sha256(closure.read_bytes()).hexdigest() == '4015d1d07dd2d9e268a596985e293d787c5f0f4bab455017fec5d31fb451b828'
bridge = json.loads((ROOT / 'Q/runtime99-bridge-cap-graph-issuer-v3/runs/aa2b08970f0545c28a60f2c354cbafbe/terminal.json').read_bytes())
assert bridge['status'] == 'LOCAL_BRIDGE_CAP_GRAPH_VALIDATED_NOT_CAMPAIGN_ADMISSION'
assert bridge['postwrite_validation']['caps_count'] == 40
with (ROOT.parent / 'ENGINEERING-JOURNAL.md').open('a') as stream:
    stream.write(f'''\n\n### V5 remote closure and V3 bridge renewal verified — {datetime.now(timezone.utc).isoformat()}\n\nSource preservation action `fc76484b70b6460ea56201d65fb338c3` completed six conditional PUTs and six full GETs. Offline finalization `c8b5443c7ad449acbf598bcf76a338c4` produced `capture-v10/Q/runtime99-source-delta-v1/composite-remote-closure-v6-candidate.json` (50,847 bytes; SHA-256 `4015d1d07dd2d9e268a596985e293d787c5f0f4bab455017fec5d31fb451b828`). It binds the actual e6be source freeze and published ad368 build to the 76-member, 27,230,756-byte archive. Independent audit `331e96ef03bd4c568cd62dfe2b4157c3` also verified the inherited 80-member V4 and 33-member earlier archives. The preservation review includes actual finalizer, audit and review-issuer source bytes; the uploader itself is one of the six verified objects.\n\nThe positive bridge preparation `ff852754a0f547e8953c9b1afc865c70` and root decision `da62863d029d4dc3a5ab59240ab92339` passed. Apply action `2161f8bfd20d43be80c1ca158fd3a575`, run `aa2b08970f0545c28a60f2c354cbafbe`, wrote only the six fixed bridge/cap documents, preserved the exact old candidate in history, and passed the normal bridge/cap consumers under the campaign lock. All 40 caps verified. Approved target caps stay Q3/SF2/N1=9, Q6/SF2/N1=7, Q1/SF5/N1=7 and Q6/SF5/N2=6 at 10,240 MB; shared readiness remains231 and global remains15,584. No previous charge was refunded. This is local authority renewal, not campaign admission.\n\nThe native runtime remains source99/build2731/indexee074, distinct from the new controller source/build. Its 37 earlier eligible readiness cells remain the same preserved cohort. No new Lambda query was dispatched during closure or graph renewal. Current deployment readback is the next gate before readiness resumes; discovery and later campaign/model/reporting phases remain outstanding. The reserve remains unopened.\n''')
study = project / 'Level2/reports/study-guide/edinburgh-study-guide.html'
text = study.read_text()
marker = 'id="approved-three-cell-20261106"'
start = text.index(marker) + len(marker)
end = text.index('</div>', start)
before = Path(__file__).resolve().parent / 'study-checkpoint-before-remote-closure.html'
with before.open('x') as stream:
    stream.write(text[start:end])
replacement = '''><p><b>Current continuation, 7 November:</b> Public local verification passed 807 Python tests and reviewed hosted-native checks. Source freeze <code>e6be8f2f…fb7e1</code> and published metadata build <code>ad368d56…b9504</code> now have a complete S3 source-package readback: six objects, 76 archive members, closure <code>4015d1d0…51b828</code>. Independent audit also verified the inherited 80-member and 33-member archives. The renewed bridge/cap graph passed its normal validators for all 40 cells (<code>2161f8bf</code>); approved caps and the 231/15,584 ceilings are unchanged. The native runtime remains source99/build2731, and readiness remains 37/40 pending deployment readback and the remaining cells. No new query was dispatched during this renewal. W local functional qualification passed its six positive and five negative cases, with all four raw evidence objects retained and fully read back from S3. These are qualification and preservation facts; campaign admission remains false, and the reserve remains unopened.</p>'''
study.write_text(text[:start] + replacement + text[end:])
print('Updated journal and study checkpoint from actual remote closure and bridge receipts.')
