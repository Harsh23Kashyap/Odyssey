import json,hashlib,os
from pathlib import Path
from datetime import datetime,timezone
root=Path.cwd(); base='Q/execution-environment-closure-v1/s3-preservation-v1/'
def ref(path):
 b=(root/path).read_bytes(); return {'path':path,'bytes':len(b),'sha256':hashlib.sha256(b).hexdigest()}
delta=ref('Q/execution-environment-closure-v1/v9-restore-delta-v1.json'); uploader=ref(base+'preserve_v9_delta_v2.py'); assert delta['sha256']=='b9a790408972e16f7ecc8e11dbe5d053a853cae30d01ad0e3dbbca318d48030c' and uploader['sha256']=='339d9fc333220a879bfc88e7482cef7cdd58787421b84aecc714222bf1695f28'
t=json.loads((root/'evidence/actions/d78181b5e41e412dae14f9e60134ab15/terminal.json').read_text()); assert t['status']=='SUCCEEDED'
f=json.loads((root/'evidence/budget/launch-forecast.json').read_text()); rates=f['rates_usd']; maxbytes=128*1024; gb=maxbytes/1024**3; cost=gb*(rates['internet_egress_gb_first_tier']+rates['s3_gb_month'])+rates['s3_put_list']+2*rates['s3_get']
forecast={'schema':'v9-restoration-delta-storage-forecast-v1','created_utc':datetime.now(timezone.utc).isoformat(),'currency':'USD','estimated_upper_bound_usd':cost,'max_estimated_usd':.01,'max_object_bytes':maxbytes,'put_max':1,'full_get_max':1,'head_max':1,'storage_months_included':1,'discount_assumed':False,'archive_rehydration_cost_excluded':True,'pricing_basis':'archived November 6 launch forecast; no live tariff claim','launch_forecast_ref':ref('evidence/budget/launch-forecast.json')}
p=root/(base+'cost-forecast-v1.json'); p.open('x').write(json.dumps(forecast,sort_keys=True,indent=2)+'\n')
d={'schema':'execution-environment-v9-delta-root-review-v1','status':'ROOT_REVIEWED_V9_RESTORATION_DELTA_S3_PRESERVATION_V1','reviewed_by':'root','reviewed_utc':datetime.now(timezone.utc).isoformat(),'delta_ref':delta,'uploader_ref':uploader,'bucket':'harsh-lambda-full-v1-356764711652','profile':'edinburgh-shyam','region':'us-west-1','principal_arn':'arn:aws:iam::356764711652:user/harsh','key_template':'campaigns/lambda-granular-v3-capture-r10/qualification/environment-v9-cache-restore-v1/'+delta['sha256']+'/{uuid}/restore-delta.json','max_object_bytes':maxbytes,'max_object_count':1,'forecast_usd':cost,'forecast_ref':ref(base+'cost-forecast-v1.json'),'v10_head_check':True,'campaign_admission':False,'deployment_authorized':False,'dispatch_authorized':False,'lambda_invoked':False,'archive_eviction_authorized':False,'reconstruction_proof_ref':ref('evidence/actions/d78181b5e41e412dae14f9e60134ab15/command.stdout.log'),'scope':'Preserve and full-read one exact restoration delta only; cache release needs a subsequent independent review'}
p=root/(base+'root-s3-preservation-review-v1.json')
with p.open('x') as out: json.dump(d,out,sort_keys=True,indent=2); out.write('\n'); out.flush(); os.fsync(out.fileno())
print(json.dumps({'review_ref':ref(base+'root-s3-preservation-review-v1.json'),'forecast_usd':cost,'network_used':False,'archive_eviction_authorized':False}))
