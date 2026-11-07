"""Issue exact actual publication inputs and run the read-only V4 preflight."""
from pathlib import Path
import datetime
import hashlib
import json
import subprocess
import sys

cap=Path(__file__).resolve().parents[3]
here=Path(__file__).resolve().parent
def ref(rel):
    raw=(cap/rel).read_bytes()
    return {'path':rel,'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()}
def load(rel): return json.loads((cap/rel).read_bytes())
prefix=here.relative_to(cap).as_posix()
policy=load(prefix+'/input-contract-v1.json')
baseline={key:policy['baseline'][key] for key in ('canonical_build','source_closure','native_parent')}
for value in baseline.values(): assert ref(value['path'])==value
transition='evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/controller-runtime99-bridge-candidate-v2'
paths={'source_freeze':'evidence/source/freeze.json','source_contract':'Q/runtime99-v8-controller-transition-v1/source-contract/source-contract-v1.json','source_candidate':transition+'/source-transition-candidate-v2.json','source_review':transition+'/source-transition-root-review-v2.json','strict_source_result':'Q/runtime99-controller-allowlist-v24/strict-source-transition-result-v1.json','build_candidate':'Q/runtime99-controller-allowlist-v24/postfreeze-build-candidate-v1.json'}
successor={key:ref(value) for key,value in paths.items()}
assert successor['source_freeze']['sha256']=='75d130aaabf943daea8c538c73a16621614b09708033547e886d8322f39df8c5'
assert successor['build_candidate']['sha256']=='60f33b3f881838e0a48f7b49b16196ee9ad334c72b77cdc113451d7af16d0648'
assert successor['strict_source_result']['sha256']=='1aafc8068016ba6fa71323877a76fa466e508963623605a48fd7b6e81d4d1521'
assert load(paths['strict_source_result'])['status']=='QUALIFIED_NATIVE_RUNTIME99_CONTROLLER_SOURCE_TRANSITION'
manifest={'schema':'runtime99-build-rekey-v4-input-ref-manifest-v1','status':'ROOT_REVIEWED_RUNTIME99_BUILD_REKEY_V4_INPUT_REFS','reviewed_by':'root','reviewed_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'campaign_id':'lambda-granular-v3-capture-r10','schema_version':1,'campaign_admission':False,'deployment_authorized':False,'dispatch_authorized':False,'query_invoked':False,'reserve_opened':False,'baseline':baseline,'successor':successor}
manifest_rel=prefix+'/actual-input-refs-v1.json'
with (cap/manifest_rel).open('x') as f:
    json.dump(manifest,f,sort_keys=True,indent=2);f.write('\n')
publisher_rel=prefix+'/publish_runtime99_build_rekey_v4_candidate.py'
assert ref(publisher_rel)['sha256']=='564a8200a9fe37ffd3c8f47edb1fcfea5f1cdbe63ef44a4d3df514b62642f5b8'
print(json.dumps({'status':'ACTUAL_SIX_SUCCESSOR_REFS_ISSUED_PENDING_READ_ONLY_PUBLICATION_PREFLIGHT','manifest_ref':ref(manifest_rel)}),flush=True)
result=subprocess.run([sys.executable,'-B',str(cap/publisher_rel),'--input-ref-manifest',manifest_rel,'--input-ref-manifest-sha256',ref(manifest_rel)['sha256']],cwd=cap,check=False)
raise SystemExit(result.returncode)
