"""Review the exact staged controller integration without installing it."""
import hashlib,json,subprocess,sys
from pathlib import Path
root=Path(__file__).resolve().parents[1]
b=root/'Q/runtime99-cohort-observer-transition-v1/source-contract-candidate-v7'
def ref(p):
 raw=p.read_bytes();return {'path':str(p.relative_to(root)),'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()}
contract=json.loads((b/'source-contract-candidate-v1.json').read_bytes())
assert ref(b/'source-contract-candidate-v1.json')['sha256']=='65e2aa0fb29bcb63849c2abe708f513d368f66f07cc14bb73b5d260fb61fd803'
assert ref(b/'actual-staged-gate-preflight-v1.json')['sha256']=='bc6f54ed6e76357c4a752cb8a58a4055478a7b271bc7b9970f3ee790556f8323'
for row in contract['files']:
 actual=ref(b/'staged'/row['path']);assert actual['sha256']==row['after']['sha256'] and actual['bytes']==row['after']['bytes']
subprocess.run([sys.executable,'-B',str(b/'test_source_stage_v7_contract.py')],check=True)
assert hashlib.sha256((root/'evidence/source/freeze.json').read_bytes()).hexdigest()=='75d130aaabf943daea8c538c73a16621614b09708033547e886d8322f39df8c5'
assert hashlib.sha256((root/'evidence/build/manifest.json').read_bytes()).hexdigest()=='60f33b3f881838e0a48f7b49b16196ee9ad334c72b77cdc113451d7af16d0648'
out=b/'root-review-v1';out.mkdir(exist_ok=False)
r={'status':'ROOT_REVIEWED_STAGED_INTEGRATION_FOR_OFFLINE_QUALIFICATION_ONLY','contract_ref':ref(b/'source-contract-candidate-v1.json'),'actual_unpatched_source_gate_preflight_ref':ref(b/'actual-staged-gate-preflight-v1.json'),'reviewed':['V6 to V7 exact gate path and three test fixture deltas; five focused fixture tests pass without weakening validators','Source gate and bridge share exact transition candidate and review paths','Cap pins actual corrected bridge bytes','All 29 staged bodies match exact contract','Seven integration checks pass','Canonical controller source and build remain unchanged'],'installation':False,'gate_written':False,'deployment_or_dispatch_authorized':False,'remaining':['Actual cap bootstrap and source-transition graph','Reviewed source package and metadata publisher','Full merged offline qualification before activation']}
(out/'review.json').write_text(json.dumps(r,indent=2)+'\n');print(json.dumps(r))
