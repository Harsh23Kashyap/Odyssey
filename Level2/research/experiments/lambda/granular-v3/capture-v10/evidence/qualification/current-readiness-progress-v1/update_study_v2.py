"""Publish a ledger-bound study checkpoint, preserving earlier history."""
import hashlib,json
from pathlib import Path
root=Path(__file__).resolve().parents[3]
checkpoint=root/'evidence/qualification/current-readiness-progress-v1/checkpoint-002.json'
d=json.loads(checkpoint.read_bytes())
assert d['eligible_cells']==37 and d['current_settled']==37 and not d['pending_attempt_ids']
study=root.parents[4]/'reports/study-guide/edinburgh-study-guide.html'
text=study.read_text();anchor='<h2>Engineering and implementation, step by step</h2>'
assert text.count(anchor)==1 and 'id="readiness-37-current-20261106"' not in text
note='<div class="callout" id="readiness-37-current-20261106"><p><b>Latest verified checkpoint, 6 November:</b> The current source99/build2731 generation has 37 of 40 readiness cells fully verified, with 37 settled eligible attempts and no pending invocation. The controller stopped because three remaining cells reached their lifetime per-cell attempt limits. Readiness has not passed; later query dispatch remains gated. Earlier attempts remain charged. AWS access was verified again. The separate output-writing worker is undergoing an isolated hosted Linux build and functional qualification preparation; its earlier interrupted Mac build ran no Rust tests. Discovery, model fitting/freezing, confirmation, sealed reserve collection, archive replay, final reporting and scoped cleanup remain outstanding. These readiness counts are not a percentage of the complete research phase. The exact ledger-bound checkpoint is linked from the canonical engineering journal.</p></div>'
tmp=study.with_name('.readiness-study-v2.tmp');assert not tmp.exists();tmp.write_text(text.replace(anchor,anchor+note,1));tmp.replace(study)
print(json.dumps({'checkpoint_sha256':hashlib.sha256(checkpoint.read_bytes()).hexdigest(),'study_sha256':hashlib.sha256(study.read_bytes()).hexdigest(),'network_used':False}))
