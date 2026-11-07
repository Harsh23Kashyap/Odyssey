import json, hashlib
from pathlib import Path
from datetime import datetime, timezone
cap=Path.cwd()
preview=json.loads((cap/'evidence/actions/3cbee1d118504f6da10dd874e3d9b24c/command.stdout.log').read_text())
assert preview['status']=='PREVIEW_VALIDATED_NO_WRITES'
for name in ['manifest_ref','emitter_ref','preflight_ref','cap_bootstrap_candidate_ref']:
 r=preview[name]; b=(cap/r['path']).read_bytes(); assert len(b)==r['bytes'] and hashlib.sha256(b).hexdigest()==r['sha256']
d={'schema':'runtime99-v8-controller-graph-pack-root-decision-v2','status':'ROOT_REVIEWED_Q_ONLY_GRAPH_PACK_EMISSION_V2','mode':'Q_ONLY_CANDIDATE_PACK_EMISSION','reviewed_by':'root','reviewed_utc':datetime.now(timezone.utc).isoformat(),**{k:preview[k] for k in ['manifest_ref','emitter_ref','preflight_ref','cap_bootstrap_candidate_ref','planned_target_paths','candidate_pack_path']},'authority':{'candidate_pack_emission':True,'canonical_writes':False,'activation_installed':False,'deployment_authorized':False,'campaign_admission':False,'cloud_calls':False,'query_invoked':False}}
p=cap/'Q/runtime99-v8-controller-transition-v1/graph-issuer/root-emission-decision-v1.json'
b=(json.dumps(d,sort_keys=True,indent=2)+'\n').encode()
with p.open('xb') as f: f.write(b)
print(json.dumps({'path':str(p.relative_to(cap)),'bytes':len(b),'sha256':hashlib.sha256(b).hexdigest()}))
