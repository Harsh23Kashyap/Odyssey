"""Build the exact v11 stage manifest and run the existing strict preflight."""
import importlib.util,json,hashlib,os,datetime,sys
from pathlib import Path
OUT=Path(__file__).resolve().parent;CAP=OUT.parents[1];BASE=OUT/'activation-v11';stage=OUT/'staged';now=lambda:datetime.datetime.now(datetime.timezone.utc).isoformat();sys.path.insert(0,str(CAP/'python'))
(BASE/'preflight-started-v2.json').write_text(json.dumps({'started_utc':now(),'scope':'Read-only native proof replay and source-delta planning; no installed change, admission or dispatch'},indent=2)+'\n')
try:
 spec=importlib.util.spec_from_file_location('capacity_source_gate_v11',stage/'python/current_native_qualification_transition.py');gate=importlib.util.module_from_spec(spec);sys.modules[spec.name]=gate;spec.loader.exec_module(gate)
 native_path=CAP/'evidence/source/objects'/gate.RUNTIME99_SOURCE_PARENT['source_freeze_sha256'];native=gate.source_rows(json.loads(native_path.read_bytes()));latest=gate.source_rows(json.loads((BASE/'preimage/evidence/source/freeze.json').read_bytes()));rows=[]
 for rel in sorted(gate.RUNTIME99_PATCH_ALLOWLIST):
  dest=stage/rel
  if not dest.exists():
   src=CAP/rel;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(src.read_bytes());os.chmod(dest,src.stat().st_mode&0o777)
  raw=dest.read_bytes();parent=native.get(rel);rows.append({'path':rel,'parent_source_sha256':parent['sha256'] if parent else None,'parent_source_bytes':parent['bytes'] if parent else None,'current_controller_source':latest.get(rel),'candidate_new_file':parent is None,'staged_bytes':len(raw),'staged_sha256':hashlib.sha256(raw).hexdigest(),'staged_mode':dest.stat().st_mode&0o777})
 manifest={'schema':'runtime99-source-stage-manifest-v11','status':'RUNTIME99_V8_COMPOSITE_SOURCE_CANDIDATE_PENDING_REVIEW','source_delta_version':11,'campaign_id':'lambda-granular-v3-capture-r10','parent_freeze_sha256':gate.RUNTIME99_SOURCE_PARENT['source_freeze_sha256'],'controller_source_parent':gate.CONTROLLER_SOURCE_PARENT,'immediate_controller_source_refs':gate.CONTROLLER_SOURCE_CURRENT,'files':rows,'installed_source_changed':False,'campaign_admission':False,'deployment_authorized':False}
 # Existing preflight defines staged paths relative to the manifest directory.
 path=OUT/'stage-manifest-v11-v2.json';path.write_text(json.dumps(manifest,sort_keys=True,indent=2)+'\n');raw=path.read_bytes();ref={'path':str(path.relative_to(CAP)),'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()}
 allocation=json.loads((CAP/'config/telemetry-allocation-contract-v2.json').read_bytes());result=gate.preflight_runtime99_controller_successor(CAP,allocation,ref);result['recorded_utc']=now();result['source_delta_version']=11;(BASE/'strict-preflight-result-v2.json').write_text(json.dumps(result,sort_keys=True,indent=2)+'\n');summary={'status':'STRICT_SOURCE_PREFLIGHT_PASS_NOT_ADMISSION','finished_utc':now(),'manifest_ref':ref,'staged_allowed_files':len(rows),'source_patch_paths':result['source_patch_paths'],'new_native_build':False,'installed_source_changed':False,'query_invoked':False}
except Exception as e:summary={'status':'FAILED','finished_utc':now(),'error_type':type(e).__name__,'error':str(e),'installed_source_changed':False,'query_invoked':False}
(BASE/'preflight-terminal-v2.json').write_text(json.dumps(summary,indent=2)+'\n');print(json.dumps(summary));sys.exit(0 if summary['status'].startswith('STRICT_') else 1)
