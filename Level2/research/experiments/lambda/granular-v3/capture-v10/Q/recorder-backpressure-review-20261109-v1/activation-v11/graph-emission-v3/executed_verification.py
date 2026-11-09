from pathlib import Path
import sys,json,datetime,traceback
cap=Path('/Users/harshkashyap/Projects/Research/University of Edinburgh/Level2/research/experiments/lambda/granular-v3/capture-v10');sys.path.insert(0,str(cap/'python'));out=cap/'Q/recorder-backpressure-review-20261109-v1/activation-v11/graph-emission-v3';now=lambda:datetime.datetime.now(datetime.timezone.utc).isoformat()
(out/'verification-STARTED.json').write_text(json.dumps({'started_utc':now(),'purpose':'Strict source, bridge, and effective-cap validation; no query'},indent=2)+'\n');checks={}
try:
 import current_native_qualification_transition as g
 checks['source']=g.verify(cap,json.loads((cap/'config/telemetry-allocation-contract-v2.json').read_bytes()))
 import runtime99_controller_bridge as b
 checks['bridge']=b.validate_active_bridge_authority(cap)
 from campaign import configuration
 config=configuration(cap);checks['configuration']={'status':'PASS','campaign_id':config['campaign_id']}
 result={'status':'PASS','finished_utc':now(),'checks':checks,'query_invoked':False}
except Exception as e:result={'status':'FAIL','finished_utc':now(),'completed_checks':list(checks),'error_type':type(e).__name__,'error':str(e),'traceback':traceback.format_exc(),'query_invoked':False}
(out/'verification-result.json').write_text(json.dumps(result,sort_keys=True,indent=2,default=str)+'\n');print(json.dumps({k:v for k,v in result.items() if k!='checks'}));sys.exit(0 if result['status']=='PASS' else 1)
