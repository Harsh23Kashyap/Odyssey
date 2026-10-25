"""Revalidate an already-created exact generation through the normal deploy routine."""
from pathlib import Path
import hashlib,json,sys
R=Path('.').resolve();sys.path.insert(0,str(R/'python'))
from campaign import configuration,campaign_lock,launch_preconditions,mark_gate,require_gate
from actions import run_action
from controller import deploy
index=R/'evidence/deployment/generations/10416f686b563c0949c298c57192d2b06e84308b6a083ed5cd2dffbe34b3a3b4/3dc2c2eebc693d8958c3e39d3572b540a74448ea7b3f1533efbf53da6fa5287d/index.json'
assert hashlib.sha256(index.read_bytes()).hexdigest()=='d846385da73e5050ed80de7239b2d212a10055e6e828f84b3ec842de729aaa50'
assert len(json.loads(index.read_text())['functions'])==4
for memory in [1769,3072,6144,10240]:assert (index.parent/f'{memory}.json').is_file()
with campaign_lock(R):
 launch_preconditions(R);cfg=configuration(R)
 receipt=run_action(R,'deploy',sys.argv,lambda directory:deploy(R,cfg),inputs=[Path(__file__).resolve(),R/'config/campaign.json',R/'evidence/source/freeze.json',R/'evidence/build/manifest.json',R/'evidence/qualification/telemetry-allocation-x86.json',index],why='Normal CLI cached deploy gate still refers to the prior generation because generic gate inputs did not include changed Rust. Revalidate all four already-created current functions and layer using the unchanged normal deploy routine, then bind deploy gate to current build/freeze/index. No query invocation.')
 mark_gate(R,'deploy',receipt);require_gate(R,'deploy')
 print(json.dumps({'action_id':receipt['action_id'],'status':receipt['status'],'result':receipt['result'],'invoked':False}))
