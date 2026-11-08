"""Batch historical witness binding and current hosted-prefreeze selector into one source closure."""
import hashlib,json,re,shutil,stat
from pathlib import Path
r=Path(__file__).resolve().parents[1];b=r/'Q/runtime99-cohort-observer-transition-v1';old=b/'source-contract-candidate-v7';new=b/'source-contract-candidate-v8';assert not new.exists()
t=r/'Q/current-t01-historical-freeze-binding-v2/staged';h=b/'hosted-prefreeze-candidate-v1/staged'
overlays={'python/t_witness.py':t/'python/t_witness.py','tests/test_auxiliary_schema.py':t/'tests/test_auxiliary_schema.py','python/hosted_native_adoption/hosted_native_adoption_candidate.py':h/'python/hosted_native_adoption/hosted_native_adoption_candidate.py','python/campaign.py':h/'python/campaign.py'}
for p in overlays.values():assert p.is_file() and not p.is_symlink();compile(p.read_bytes(),str(p),'exec')
shutil.copytree(old/'staged',new/'staged',copy_function=shutil.copy2)
for rel,p in overlays.items():shutil.copy2(p,new/'staged'/rel)
p=new/'staged/python/current_native_qualification_transition.py';raw=p.read_bytes();token=b'source-contract-candidate-v7/source-contract-candidate-v1.json';assert raw.count(token)==1;raw=raw.replace(token,b'source-contract-candidate-v8/source-contract-candidate-v1.json')
pattern=rb'(?m)^RUNTIME99_SOURCE_AUTHORITY_SHA256="[0-9a-f]{64}"$';normalized,n=re.subn(pattern,b'RUNTIME99_SOURCE_AUTHORITY_SHA256=None',raw);assert n==1
authority=hashlib.sha256(normalized).hexdigest();raw,n=re.subn(pattern,lambda m:f'RUNTIME99_SOURCE_AUTHORITY_SHA256="{authority}"'.encode(),raw);assert n==1;compile(raw,str(p),'exec');p.write_bytes(raw)
c=json.loads((old/'source-contract-candidate-v1.json').read_bytes())
for rel in (*overlays,'python/current_native_qualification_transition.py'):
 p=new/'staged'/rel;raw=p.read_bytes();after={'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest(),'mode':stat.S_IMODE(p.stat().st_mode)};row=next(x for x in c['files'] if x['path']==rel);row['after']=after;c['source_patch_map'][rel]['after']={k:after[k] for k in ('bytes','sha256')}
c['source_authority_sha256']=authority;c['controller_preimage_delta_paths']=sorted(x['path'] for x in c['files'] if x['current_controller_before'] is None or any(x['current_controller_before'].get(k)!=x['after'][k] for k in ('bytes','sha256')))
c['batched_transition_note']='Keep original native99 runtime. Resolve only exact historical T01 freeze via preserved bytes; select newly reviewed current hosted-prefreeze proof instead of legacy25-path source plan.'
(new/'source-contract-candidate-v1.json').write_text(json.dumps(c,sort_keys=True,indent=2)+'\n')
for name in ('prepare_and_preflight_stage_v2.py','test_source_stage_v7_contract.py'):
 text=(old/name).read_text().replace('source-contract-candidate-v7','source-contract-candidate-v8').replace('SourceStageV7','SourceStageV8');(new/name.replace('stage_v7_contract','stage_v8_contract')).write_text(text)
print(json.dumps({'status':'BATCHED_V8_STAGE_NOT_INSTALLED','source_paths':len(c['files']),'source_authority_sha256':authority,'paths':c['controller_preimage_delta_paths']}))
