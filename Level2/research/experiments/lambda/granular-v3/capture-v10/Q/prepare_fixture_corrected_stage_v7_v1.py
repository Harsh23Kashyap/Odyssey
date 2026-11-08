"""Build V7 from exact reviewed V6 bodies and three corrected historical fixtures."""
import hashlib,json,re,shutil,stat
from pathlib import Path
r=Path(__file__).resolve().parents[1];b=r/'Q/runtime99-cohort-observer-transition-v1';old=b/'source-contract-candidate-v6';new=b/'source-contract-candidate-v7';stage=new/'staged'
paths=('tests/test_campaign.py','tests/test_auxiliary_schema.py','tests/test_runtime99_controller_bridge.py')
fix={p:(stage/p).read_bytes() for p in paths}
assert not (new/'source-contract-candidate-v1.json').exists()
c=json.loads((old/'source-contract-candidate-v1.json').read_bytes())
assert hashlib.sha256((old/'source-contract-candidate-v1.json').read_bytes()).hexdigest()=='164ab9bd38daebd28803ce888102aad8eab83c655c69676b756eae5f083e6229'
shutil.copytree(old/'staged',stage,dirs_exist_ok=True,copy_function=shutil.copy2)
for p,raw in fix.items():(stage/p).write_bytes(raw)
p=stage/'python/current_native_qualification_transition.py';raw=p.read_bytes();token=b'source-contract-candidate-v6/source-contract-candidate-v1.json';assert raw.count(token)==1
raw=raw.replace(token,b'source-contract-candidate-v7/source-contract-candidate-v1.json')
raw,n=re.subn(rb'(?m)^RUNTIME99_SOURCE_AUTHORITY_SHA256="[0-9a-f]{64}"$',b'RUNTIME99_SOURCE_AUTHORITY_SHA256=None',raw);assert n==1
authority=hashlib.sha256(raw).hexdigest();raw=raw.replace(b'RUNTIME99_SOURCE_AUTHORITY_SHA256=None',f'RUNTIME99_SOURCE_AUTHORITY_SHA256="{authority}"'.encode());p.write_bytes(raw)
changed=(*paths,'python/current_native_qualification_transition.py')
for rel in changed:
 p=stage/rel;raw=p.read_bytes();after={'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest(),'mode':stat.S_IMODE(p.stat().st_mode)}
 row=next(x for x in c['files'] if x['path']==rel);row['after']=after;c['source_patch_map'][rel]['after']={k:after[k] for k in ('bytes','sha256')}
c['source_authority_sha256']=authority
c['controller_preimage_delta_paths']=sorted(x['path'] for x in c['files'] if x['current_controller_before'] is None or any(x['current_controller_before'].get(k)!=x['after'][k] for k in ('bytes','sha256')))
c['fixture_correction_note']='Three historical test fixtures corrected after canonical suite861; production source identity checks preserved; real T01 immutable historical binding remains separately required.'
(new/'source-contract-candidate-v1.json').write_text(json.dumps(c,sort_keys=True,indent=2)+'\n')
for name in ('prepare_and_preflight_stage_v2.py','test_source_stage_v6_contract.py'):
 text=(old/name).read_text().replace('source-contract-candidate-v6','source-contract-candidate-v7').replace('SourceStageV6','SourceStageV7')
 target=new/(name.replace('stage_v6_contract','stage_v7_contract'));target.write_text(text)
print(json.dumps({'status':'FIXTURE_CORRECTED_V7_STAGE_NOT_INSTALLED','source_authority_sha256':authority,'source_paths':len(c['files']),'controller_changed_paths':c['controller_preimage_delta_paths']}))
