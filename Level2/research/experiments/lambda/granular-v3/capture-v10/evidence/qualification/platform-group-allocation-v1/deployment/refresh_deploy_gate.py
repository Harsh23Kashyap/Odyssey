"""Revalidate an already-created exact generation through the normal deploy routine."""
from pathlib import Path
import hashlib,json,sys
R=Path('.').resolve();sys.path.insert(0,str(R/'python'))
from campaign import configuration,campaign_lock,launch_preconditions,mark_gate,require_gate
from actions import run_action
from controller import deploy
index=R/'evidence/deployment/generations/8b178c97e102f3bbe6390e0a07987d7525b4bd4d7d8beb4958ad6a54a8761eb3/058aa84b25035fde26c1d0fd7881160712b81d3eb84ea7f23eeabe03b3814976/index.json'
assert hashlib.sha256(index.read_bytes()).hexdigest()=='244c06cdff4cdc1135294e4e12dc16b5dea2867e2ac6e23a5151e6be54418764'
assert len(json.loads(index.read_text())['functions'])==4
for memory in [1769,3072,6144,10240]:assert (index.parent/f'{memory}.json').is_file()
with campaign_lock(R):
 launch_preconditions(R);cfg=configuration(R)
 receipt=run_action(R,'deploy',sys.argv,lambda directory:deploy(R,cfg),inputs=[Path(__file__).resolve(),R/'config/campaign.json',R/'evidence/source/freeze.json',R/'evidence/build/manifest.json',R/'evidence/qualification/telemetry-allocation-x86.json',index],why='Normal CLI cached deploy gate still refers to the prior generation because generic gate inputs did not include changed Rust. Revalidate all four already-created current functions and layer using the unchanged normal deploy routine, then bind deploy gate to current build/freeze/index. No query invocation.')
 mark_gate(R,'deploy',receipt);require_gate(R,'deploy')
 print(json.dumps({'action_id':receipt['action_id'],'status':receipt['status'],'result':receipt['result'],'invoked':False}))
