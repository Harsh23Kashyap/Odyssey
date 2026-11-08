"""Review the exact staged controller integration without installing it."""
import hashlib,json,subprocess,sys
from pathlib import Path
root=Path(__file__).resolve().parents[1]
b=root/'Q/runtime99-cohort-observer-transition-v1/source-contract-candidate-v8'
def ref(p):
 raw=p.read_bytes();return {'path':str(p.relative_to(root)),'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()}
contract=json.loads((b/'source-contract-candidate-v1.json').read_bytes())
assert ref(b/'source-contract-candidate-v1.json')['sha256']=='2592030400a87f211a39f31ff1f755ec9af872d8752d50b95bad60e5bc5a21f4'
assert ref(b/'actual-staged-gate-preflight-v1.json')['sha256']=='d8ea706e1016c93345ba9455376707bdc866d4f50844b30c841b96a6858f66a1'
for row in contract['files']:
 actual=ref(b/'staged'/row['path']);assert actual['sha256']==row['after']['sha256'] and actual['bytes']==row['after']['bytes']
subprocess.run([sys.executable,'-B',str(b/'test_source_stage_v8_contract.py')],check=True)
assert hashlib.sha256((root/'evidence/source/freeze.json').read_bytes()).hexdigest()=='75d130aaabf943daea8c538c73a16621614b09708033547e886d8322f39df8c5'
assert hashlib.sha256((root/'evidence/build/manifest.json').read_bytes()).hexdigest()=='60f33b3f881838e0a48f7b49b16196ee9ad334c72b77cdc113451d7af16d0648'
out=b/'root-review-v1';out.mkdir(exist_ok=False)
r={'status':'ROOT_REVIEWED_STAGED_INTEGRATION_FOR_OFFLINE_QUALIFICATION_ONLY','contract_ref':ref(b/'source-contract-candidate-v1.json'),'actual_unpatched_source_gate_preflight_ref':ref(b/'actual-staged-gate-preflight-v1.json'),'reviewed':['Exact historical T01 review and preserved freeze resolver; source closure returns immutable snapshot and provenance receipt; hosted selector changes one path constant and caller pin only; native verification function bodies unchanged','Source gate and bridge share exact transition candidate and review paths','Cap pins actual corrected bridge bytes','All 29 staged bodies match exact contract','Seven integration checks pass','Canonical controller source and build remain unchanged'],'installation':False,'gate_written':False,'deployment_or_dispatch_authorized':False,'remaining':['Actual cap bootstrap and source-transition graph','Reviewed source package and metadata publisher','Full merged offline qualification before activation']}
(out/'review.json').write_text(json.dumps(r,indent=2)+'\n');print(json.dumps(r))
