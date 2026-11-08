"""Root review of exact isolated scope bytes and recorded real-capture replay."""
from pathlib import Path
import hashlib,json
root=Path(__file__).resolve().parents[1]
base=root/'evidence/qualification/platform-current-cohort-scope-v1'
def read(relative,expected=None):
 p=root/relative;b=p.read_bytes()
 if expected:assert hashlib.sha256(b).hexdigest()==expected
 return p,b
p,src=read('evidence/qualification/platform-current-cohort-scope-v1/candidate/python/platform_logs.py','cf77a71431ed46ab55b6c8a4e041efc865fe711fb2a15c3db0fbf90238737a94')
p,replayraw=read('evidence/qualification/platform-current-cohort-scope-v1/candidate/candidate-replay-v1.json','4c2d6952ae2d2fe27b4009ef117d0a17fb06e0ecfd0bad237d03a06791f3412d');v=json.loads(replayraw);s=v['candidate_scope']
assert v['activation_allowed'] is False and v['gate_issued'] is False
assert len(s['current_cohort_attempt_ids'])==261 and len(s['historical_reviewed_attempt_ids'])==265 and len(s['current_cohort_environment_ids'])==52
assert s['current_cohort_platform_complete'] is True and s['all_recorded_platform_complete'] is False
ref=v['original_index_ref'];ip,b=read(ref['path'],ref['sha256']);assert len(b)==ref['bytes'];index=json.loads(b)
t=json.loads((root/'evidence/actions/0b3ad9abf7764ea68ed1ed5244287928/terminal.json').read_text());assert ref in t['outputs'] and t['result']['platform_gate_eligible'] is False
assert set(index['current_cohort_attempt_ids'])==set(s['current_cohort_attempt_ids'])
assert index['current_cohort_platform_complete'] is False and index['all_recorded_platform_complete'] is False
for aid in ('dc4e1a036e154774b0cae39a7745819b','952348b906174aea8dd8dffc6122d19c','e6cc3cf3611c45dc89538d50c9266b0e'):
 action=json.loads((root/'evidence/actions'/aid/'terminal.json').read_text());assert action['status']=='SUCCEEDED' and action['exit_code']==0
out=base/'root-review-v1';out.mkdir(exist_ok=False)
r={'status':'ISOLATED_SCOPE_CANDIDATE_REVIEWED_FOR_INTEGRATION_NOT_ADMISSION','candidate_sha256':hashlib.sha256(src).hexdigest(),'replay_sha256':hashlib.sha256(replayraw).hexdigest(),'original_index_ref':ref,'reviewed_changes':['Current REPORT and environment scope uses exact reviewed generation and attempt attribution','Current missing/conflicting request or environment evidence remains blocking','Typed nonexecution evidence remains explicit','All-history rows and false completeness flags remain preserved','Native recovered cumulative export-error counters remain visible without inventing a new fatal rule'],'candidate_current_attempts':261,'candidate_current_environments':52,'original_capture_gate_eligible':False,'gate_written':False,'installation':False,'cloud_or_worker_calls':False,'remaining':['Broader offline verification','Exact-byte source freeze and native-preserving controller transition','Normal platform gate regeneration after activation']}
(out/'review.json').write_text(json.dumps(r,indent=2)+'\n');print(json.dumps(r))
