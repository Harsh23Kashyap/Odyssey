"""Read-only auxiliary handoff validation against the qualified controller source."""
from pathlib import Path
import json,sys,hashlib,datetime
ROOT=Path(__file__).resolve().parents[2];CASE=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'python'))
from auxiliary_roles import qualification_artifacts,T_MANIFEST
config=json.loads((ROOT/'config/campaign.json').read_bytes())
refs=qualification_artifacts(ROOT,config,Path(T_MANIFEST))
result={'status':'CURRENT_SOURCE_AUXILIARY_QUALIFICATION_ARTIFACTS_BOUND','observed_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'source_freeze_sha256':hashlib.sha256((ROOT/'evidence/source/freeze.json').read_bytes()).hexdigest(),'bound_artifact_count':len(refs),'paths':[str(p.relative_to(ROOT)) for p in refs],'gate_written':False,'AWS_called':False,'measurements_claimed':False,'reserve_accessed':False}
with (CASE/'auxiliary-handoff-current-source-v1.json').open('x') as out:json.dump(result,out,indent=2,sort_keys=True);out.write('\n')
print(json.dumps({k:v for k,v in result.items() if k!='paths'}))
