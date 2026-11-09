from pathlib import Path
import json,hashlib,datetime,sys,importlib.util,copy,os
cap=Path('/Users/harshkashyap/Projects/Research/University of Edinburgh/Level2/research/experiments/lambda/granular-v3/capture-v10');r=cap/'Q/recorder-backpressure-review-20261109-v1';base=r/'activation-v11';out=base/'successor-draft-v3';out.mkdir(exist_ok=False)
now=lambda:datetime.datetime.now(datetime.timezone.utc).isoformat()
def canon(v):return (json.dumps(v,sort_keys=True,indent=2)+'\n').encode()
def put(p,b):
 p.parent.mkdir(parents=True,exist_ok=True)
 with p.open('xb') as f:f.write(b);f.flush();os.fsync(f.fileno())
 return {'path':str(p.relative_to(cap)),'bytes':len(b),'sha256':hashlib.sha256(b).hexdigest()}
put(out/'STARTED.json',canon({'started_utc':now(),'purpose':'Prepare Q-only successor source metadata; not a canonical freeze, activation or admission'}))
sys.path.insert(0,str(cap/'python'));spec=importlib.util.spec_from_file_location('successor_draft_gate_v2',r/'staged/python/current_native_qualification_transition.py');g=importlib.util.module_from_spec(spec);sys.modules[spec.name]=g;spec.loader.exec_module(g)
pre=json.loads((base/'strict-preflight-result-v3.json').read_bytes());manifest=json.loads((r/'stage-manifest-v11-v3.json').read_bytes());freeze=json.loads((base/'preimage/evidence/source/freeze.json').read_bytes());rows={x['path']:x for x in freeze['artifacts']}
for row in manifest['files']:
 p=r/'staged'/row['path'];raw=p.read_bytes();h=hashlib.sha256(raw).hexdigest();assert h==row['staged_sha256']
 archived='evidence/source/objects/'+h
 rows[row['path']]={'path':row['path'],'bytes':len(raw),'sha256':h,'archived_path':archived}
freeze['artifacts']=[rows[p] for p in sorted(rows)];fr=put(out/'freeze-candidate.json',canon(freeze));native=g.source_rows(json.loads((cap/pre['parent_refs']['freeze']['path']).read_bytes()));after=g.source_rows(freeze)
pmap={p:{'before':native.get(p),'after':after.get(p)} for p in sorted(set(native)|set(after)) if native.get(p)!=after.get(p)};assert g._controller_patch_rows(native,after,pmap)==pre['source_patch_paths'];assert pmap==pre['source_patch_map']
build=copy.deepcopy(pre['native_artifacts']);build['source_freeze_sha256']=fr['sha256'];build['previous_build_manifest_sha256']=g.RUNTIME99_SOURCE_PARENT['build_manifest_sha256'];build['controller_transition']={'authority_sha256':g.RUNTIME99_SOURCE_AUTHORITY_SHA256,'parent_build_sha256':g.RUNTIME99_SOURCE_PARENT['build_manifest_sha256']};br=put(out/'build-candidate.json',canon(build))
assert all(build.get(k)==pre['native_artifacts'].get(k) for k in g.NATIVE_FIELDS)
old=g.source_rows(json.loads((cap/g.CONTROLLER_SOURCE_PARENT_HISTORY['source_freeze_ref']['path']).read_bytes()));files=[]
for row in manifest['files']:
 p=row['path'];files.append({'path':p,'parent_runtime_before':native.get(p),'current_controller_before':old.get(p),'after':{**after[p],'mode':row['staged_mode']}})
contract={'schema':'runtime99-cohort-observer-source-contract-candidate-v1','status':'COHORT_OBSERVER_SOURCE_CONTRACT_CANDIDATE_NOT_INSTALLED','controller_source_parent':g.CONTROLLER_SOURCE_PARENT,'immutable_controller_source_parent_snapshots':g.CONTROLLER_SOURCE_PARENT_HISTORY,'parent_runtime':g.RUNTIME99_SOURCE_PARENT,'files':files,'allowed_source_paths':sorted(g.RUNTIME99_PATCH_ALLOWLIST),'source_patch_paths':sorted(pmap),'source_patch_map':pmap,'controller_preimage_delta_paths':sorted(p for p in g.RUNTIME99_PATCH_ALLOWLIST if old.get(p)!=after.get(p)),'campaign_admission':False,'deployment_authorized':False,'native_requalification_claimed':False};cr=put(out/'contract-draft.json',canon(contract))
result={'status':'Q_ONLY_SUCCESSOR_METADATA_PREPARED_NOT_INSTALLED_OR_FULLY_ARCHIVED','finished_utc':now(),'freeze_candidate_ref':fr,'build_candidate_ref':br,'contract_draft_ref':cr,'source_rows':len(rows),'cumulative_patch_count':len(pmap),'native_fields_unchanged':True,'canonical_freeze_written':False,'all_source_object_bytes_audited':False,'remaining':['Archive and verify all successor source objects','Independent source review','Installed source and full local verification','Canonical freeze and source/bridge/cap activation contracts','Ordinary campaign admission'],'query_invoked':False,'reserve_access':False};put(out/'result.json',canon(result));print(json.dumps(result))
