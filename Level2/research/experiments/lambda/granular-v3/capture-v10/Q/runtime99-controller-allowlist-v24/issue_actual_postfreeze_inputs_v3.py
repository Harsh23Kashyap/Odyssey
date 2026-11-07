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
# The pinned packet helper performs the authoritative current-source and gate
# checks before emitting outputs. Here bind the exact successful receipts.
gates={}
for name in ('verify-local','freeze-source'):
    gate=json.loads((cap/('evidence/gates/'+name+'.json')).read_bytes())
    terminal_ref=ref(gate['receipt_path'])
    assert terminal_ref['sha256']==gate['receipt_sha256']
    terminal=json.loads((cap/gate['receipt_path']).read_bytes())
    assert terminal['status']=='SUCCEEDED' and terminal['exit_code']==0
    gates[name]={'gate_ref':ref('evidence/gates/'+name+'.json'),'terminal_ref':ref(gate['receipt_path'])}
preflight_rel='Q/runtime99-v8-controller-transition-v1/source-contract/root-actual-preflight-v3.json'
preflight=json.loads((cap / preflight_rel).read_bytes())
contract_rel='Q/runtime99-v8-controller-transition-v1/source-contract/source-contract-v1.json'
assert ref(contract_rel)['sha256']=='c19927bf5282b89f2421b85cec8ebca0bfea84108135234410a6137ecf73a59e'
old=json.loads((cap / 'evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/controller-runtime99-bridge-candidate-v1/source-transition-candidate-v1.json').read_bytes())
value={'schema':'runtime99-v24-postfreeze-packet-input-v2','status':'ROOT_REVIEWED_RUNTIME99_V24_POSTFREEZE_PACKET_INPUTS_V2','reviewed_by':'root','reviewed_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'campaign_admission':False,'deployment_authorized':False,'dispatch_authorized':False,'query_invoked':False,'campaign_source_ref':ref('python/campaign.py'),'public_gate_refs':gates,'source_contract_ref':ref(contract_rel),'preflight_ref':ref(preflight_rel),'staged_manifest_ref':preflight['staged_manifest_ref'],'successor_freeze_ref':ref('evidence/source/freeze.json'),'runtime_continuity':old['runtime_continuity']}
value['campaign_id']='lambda-granular-v3-capture-r10'
value['preflight_derivation_ref']=ref('Q/runtime99-v8-controller-transition-v1/source-contract/root-actual-preflight-v3-derivation.json')
value['packet_helper_ref']=ref('Q/runtime99-controller-allowlist-v24/prepare_v24_packet_v4.py')
value['review_basis']='Saved actual prefreeze production result rebound only to a map-only corrected manifest; all25 staged/live source bytes unchanged, no new prefreeze replay claimed. Full normal postfreeze strict gate remains required.'
manifest=here / 'postfreeze-inputs-v3.json'
with manifest.open('x') as stream:
    json.dump(value,stream,sort_keys=True,indent=2)
    stream.write('\n')
helper=here / 'prepare_v24_packet_v4.py'
assert hashlib.sha256(helper.read_bytes()).hexdigest()=='a10df8242c7e07c4c396827529d43c0c36398fba9d875b32803152aac9481ff5'
print(json.dumps({'status':'ACTUAL_POSTFREEZE_INPUTS_V3_ISSUED_PENDING_PACKET_VALIDATION','input_manifest_ref':ref(str(manifest.relative_to(cap)))}),flush=True)
result=subprocess.run([sys.executable,'-B',str(helper),'--input-manifest-sha256',ref(str(manifest.relative_to(cap)))['sha256']],cwd=cap,check=False)
raise SystemExit(result.returncode)
