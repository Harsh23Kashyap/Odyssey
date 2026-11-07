"""Root issue actual post-freeze refs, then prepare Q-only V24 packet."""
from pathlib import Path
import datetime
import hashlib
import json
import subprocess
import sys

cap = Path(__file__).resolve().parents[2]
here = Path(__file__).resolve().parent
sys.path.insert(0,str(cap / 'python'))
import campaign
def ref(rel):
    raw=(cap / rel).read_bytes()
    return {'path':rel,'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()}
campaign.require_verified_sources(cap)
gates={}
for name in ('verify-local','freeze-source'):
    assert campaign.gate_is_current(cap,name)
    gate=campaign.require_gate(cap,name)
    gates[name]={'gate_ref':ref('evidence/gates/'+name+'.json'),'terminal_ref':ref(gate['receipt_path'])}
preflight_rel='Q/runtime99-v8-controller-transition-v1/source-contract/root-actual-preflight-v2.json'
preflight=json.loads((cap / preflight_rel).read_bytes())
contract_rel='Q/runtime99-v8-controller-transition-v1/source-contract/source-contract-v1.json'
assert ref(contract_rel)['sha256']=='c19927bf5282b89f2421b85cec8ebca0bfea84108135234410a6137ecf73a59e'
old=json.loads((cap / 'evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/controller-runtime99-bridge-candidate-v1/source-transition-candidate-v1.json').read_bytes())
value={'schema':'runtime99-v24-postfreeze-packet-input-v2','status':'ROOT_REVIEWED_RUNTIME99_V24_POSTFREEZE_PACKET_INPUTS_V2','reviewed_by':'root','reviewed_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'campaign_admission':False,'deployment_authorized':False,'dispatch_authorized':False,'query_invoked':False,'campaign_source_ref':ref('python/campaign.py'),'public_gate_refs':gates,'source_contract_ref':ref(contract_rel),'preflight_ref':ref(preflight_rel),'staged_manifest_ref':preflight['staged_manifest_ref'],'successor_freeze_ref':ref('evidence/source/freeze.json'),'runtime_continuity':old['runtime_continuity']}
manifest=here / 'postfreeze-inputs-v2.json'
with manifest.open('x') as stream:
    json.dump(value,stream,sort_keys=True,indent=2)
    stream.write('\n')
helper=here / 'prepare_v24_packet_v3.py'
assert hashlib.sha256(helper.read_bytes()).hexdigest()=='a228a3e245db1b64bb5f409bc1825e2e20e9270744222c278981f09097a284c6'
result=subprocess.run([sys.executable,'-B',str(helper),'--input-manifest-sha256',ref(str(manifest.relative_to(cap)))['sha256']],cwd=cap,check=False)
raise SystemExit(result.returncode)
