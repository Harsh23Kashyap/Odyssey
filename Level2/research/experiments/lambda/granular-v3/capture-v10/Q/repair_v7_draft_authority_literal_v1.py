"""Preserve a failed Q draft and correct only its authority assignment replacement."""
import hashlib,json,re,shutil
from pathlib import Path
r=Path(__file__).resolve().parents[1];b=r/'Q/runtime99-cohort-observer-transition-v1';v=b/'source-contract-candidate-v7';old=b/'source-contract-candidate-v6'
backup=v/'failed-authority-draft-v1';backup.mkdir(exist_ok=False)
for rel in ('staged/python/current_native_qualification_transition.py','source-contract-candidate-v1.json','staged-manifest-v1.json'):
 p=backup/rel;p.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(v/rel,p)
raw=(old/'staged/python/current_native_qualification_transition.py').read_bytes().replace(b'source-contract-candidate-v6/source-contract-candidate-v1.json',b'source-contract-candidate-v7/source-contract-candidate-v1.json')
pattern=rb'(?m)^RUNTIME99_SOURCE_AUTHORITY_SHA256="[0-9a-f]{64}"$'
normalized,n=re.subn(pattern,b'RUNTIME99_SOURCE_AUTHORITY_SHA256=None',raw);assert n==1
sha=hashlib.sha256(normalized).hexdigest();raw,n=re.subn(pattern,lambda m:f'RUNTIME99_SOURCE_AUTHORITY_SHA256="{sha}"'.encode(),raw);assert n==1
compile(raw,'staged-gate','exec');(v/'staged/python/current_native_qualification_transition.py').write_bytes(raw)
c=json.loads((v/'source-contract-candidate-v1.json').read_bytes());rel='python/current_native_qualification_transition.py';row=next(x for x in c['files'] if x['path']==rel);row['after'].update(bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest());c['source_patch_map'][rel]['after']={k:row['after'][k] for k in ('bytes','sha256')};c['source_authority_sha256']=sha
(v/'source-contract-candidate-v1.json').write_text(json.dumps(c,sort_keys=True,indent=2)+'\n');(v/'staged-manifest-v1.json').unlink()
print('Preserved failed Q draft and corrected one anchored authority assignment; no canonical changes')
