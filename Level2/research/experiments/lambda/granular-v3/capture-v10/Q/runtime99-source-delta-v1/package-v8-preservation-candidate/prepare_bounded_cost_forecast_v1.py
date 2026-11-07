import json,hashlib
from pathlib import Path
from datetime import datetime,timezone
root=Path.cwd()
def ref(p):
 b=(root/p).read_bytes(); return {'path':p,'bytes':len(b),'sha256':hashlib.sha256(b).hexdigest()}
f=json.loads((root/'evidence/budget/launch-forecast.json').read_text()); rates=f['rates_usd']; sources=[]
for r in f['pricing_sources'] if 'pricing_sources' in f else []:
 if r.get('service') in ('AmazonS3','AWSDataTransfer'): sources.append(r)
# Bind all published tariff bodies, independent of optional service-name labels.
for value in f.values():
 if isinstance(value,list):
  for r in value:
   if isinstance(r,dict) and isinstance(r.get('path'),str) and '/pricing/' in r['path']:
    q=ref(r['path']); assert q['sha256']==r['sha256']; sources.append(q)
assert len(sources)>=2
cap=140*1024**2; gb=cap/1024**3
parts={'six_puts':6*rates['s3_put_list'],'six_gets':6*rates['s3_get'],'six_head_get_equivalent':6*rates['s3_get'],'one_full_download':gb*rates['internet_egress_gb_first_tier'],'one_month_retained_storage':gb*rates['s3_gb_month']}
d={'schema':'runtime99-source-package-v8-preservation-cost-forecast-v1','status':'BOUNDED_SIX_OBJECT_PRESERVATION_COST_FORECAST','currency':'USD','created_utc':datetime.now(timezone.utc).isoformat(),'max_archive_bytes':128*1024**2,'max_total_object_bytes':cap,'object_count':6,'estimated_cost_usd':sum(parts.values()),'max_estimated_cost_usd':0.05,'components_upper_bound_usd':parts,'rates_usd':rates,'pricing_body_refs':sources,'launch_forecast_ref':ref('evidence/budget/launch-forecast.json'),'assumptions':['Uses archived November 6 tariff bodies; no new live price lookup claimed.','One PUT and one complete GET per object, six HEAD checks; no SDK automatic retries.','Includes one month retained storage; subsequent months accrue separately.','No free-tier discount assumed. Taxes and optional future restoration excluded.'],'cloud_calls_performed':False,'query_invoked':False}
p=root/'Q/runtime99-source-delta-v1/package-v8-preservation-candidate/cost-forecast-v1.json'
with p.open('x') as out: json.dump(d,out,sort_keys=True,indent=2); out.write('\n')
print(json.dumps(ref(str(p.relative_to(root)))))
