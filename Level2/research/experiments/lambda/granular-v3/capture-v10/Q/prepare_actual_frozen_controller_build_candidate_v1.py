"""Derive only the exact three-field metadata rekey from immutable native build2731."""
import ast,hashlib,json,sys
from pathlib import Path
r=Path(__file__).resolve().parents[1];sys.path.insert(0,str(r/'python'))
from actions import json_bytes
from campaign import require_gate
require_gate(r,'freeze-source')
b=r/'Q/runtime99-cohort-observer-transition-v1';out=b/'postfreeze-build-candidate-v1.json';assert not out.exists()
parent=r/'evidence/build/history/manifest.json.2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b.json';raw=parent.read_bytes();sha=hashlib.sha256(raw).hexdigest();assert sha=='2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b'
freeze=r/'evidence/source/freeze.json';fr=freeze.read_bytes();fs=hashlib.sha256(fr).hexdigest();assert fs!='75d130aaabf943daea8c538c73a16621614b09708033547e886d8322f39df8c5'
contract=json.loads((b/'source-contract-candidate-v8/source-contract-candidate-v1.json').read_bytes());tree=ast.parse((r/'python/current_native_qualification_transition.py').read_bytes());authority=next(ast.literal_eval(n.value) for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='RUNTIME99_SOURCE_AUTHORITY_SHA256' for t in n.targets));assert authority==contract['source_authority_sha256']
v=json.loads(raw);v['source_freeze_sha256']=fs;v['previous_build_manifest_sha256']=sha;v['controller_transition']={'authority_sha256':authority,'parent_build_sha256':sha}
out.write_bytes(json_bytes(v));result={'status':'EXACT_NATIVE2731_THREE_FIELD_REKEY_CANDIDATE_NOT_PUBLISHED','native_parent_build_sha256':sha,'source_freeze_sha256':fs,'candidate_ref':{'path':str(out.relative_to(r)),'bytes':out.stat().st_size,'sha256':hashlib.sha256(out.read_bytes()).hexdigest()},'native_binary_changed':False,'canonical_build_changed':False,'campaign_admission':False,'deployment_authorized':False}
(b/'postfreeze-build-candidate-result-v1.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result))
