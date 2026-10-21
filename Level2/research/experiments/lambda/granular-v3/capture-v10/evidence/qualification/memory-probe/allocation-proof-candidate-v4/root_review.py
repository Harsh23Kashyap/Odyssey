"""Root replay of the exact finite enforcement candidate; no canonical mutation."""
from pathlib import Path
import importlib.util,json,hashlib
HERE=Path(__file__).resolve().parent
p=HERE/'local-readiness-candidate-v4.json'
h=hashlib.sha256(p.read_bytes()).hexdigest()
assert h=='ad3781e76ada70edd8f663e19d401089a57027f04cc5f85b1bc422ca8fc2d314'
spec=importlib.util.spec_from_file_location('local_candidate',HERE/'prepare_local_readiness_candidate.py')
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
v=json.loads(p.read_text());assert v==m.build_candidate()
r=v['proposed_receipt']
assert r['outcome']=='PASS' and r['qualification_stage']=='LOCAL_PINNED_X86_READINESS'
assert r['accounting_envelope_bytes']==56*1024**2 and r['unassigned_headroom_bytes']==8*1024**2
assert r['physical_rss_hard_cap'] is False and r['main_campaign_admitted'] is False
assert v['evidence_summary']['pressure_pair']['run001_failure']['written']==49912
assert v['evidence_summary']['pressure_pair']['run002_success']['written_events']==50000
out={'outcome':'PASS_FINITE_LOCAL_ENFORCEMENT_CANDIDATE_REPLAY','candidate_sha256':h,'evidence_bindings':len(v['evidence_inventory']),'canonical_unchanged':True,'root_review':'Root inspected the source ownership/enforcement boundaries, archive receipt/index guards, failure preservation, scope limits and exact-candidate/baseline compare before supersede. Independent limits establish the arithmetic bound; sampled maxima do not establish it. This is not main campaign admission.'}
with (HERE/'root-review.json').open('x') as f:json.dump(out,f,indent=2,sort_keys=True);f.write('\n')
print(json.dumps(out))
