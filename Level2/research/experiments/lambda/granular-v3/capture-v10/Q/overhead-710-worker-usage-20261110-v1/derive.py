"""Worker usage for one immutable overhead prefix, not an account bill."""
import pathlib,json,gzip,hashlib,datetime,collections
from decimal import Decimal
Q=pathlib.Path(__file__).resolve().parent;CAP=Q.parents[1]
p=CAP/'Q/settled-cache-recovery-eacdb870-v1/overhead-710-prefix.jsonl.gz'
assert hashlib.sha256(p.read_bytes()).hexdigest()=='57164b92d4ca694951b8cfe06ea7fd0bd22765732d406273188129eaefd59d4d'
dispatches={};outcomes={};raw_sha=hashlib.sha256();raw_bytes=0
with gzip.open(p,'rb') as stream:
 for line in stream:
  raw_sha.update(line);raw_bytes+=len(line);row=json.loads(line)
  assert row['block']=='overhead'
  if row['record_type']=='DISPATCH':
   assert row['attempt_id'] not in dispatches;dispatches[row['attempt_id']]=row
  elif row['record_type']=='OUTCOME':
   assert row['attempt_id'] not in outcomes;outcomes[row['attempt_id']]=row
assert len(dispatches)==len(outcomes)==710 and set(dispatches)==set(outcomes)
assert raw_bytes==361804088 and raw_sha.hexdigest()=='20488490791287a5e3e4b542d4797800f3cb18c0e2c5fe7239fb5a519ae11efd'
groups={};unknown=[];total=Decimal(0)
for aid,row in outcomes.items():
 platform=row.get('platform') or {};billed=platform.get('billed_duration_ms');memory=platform.get('memory_mb')
 if billed is None or memory is None or not platform.get('join_complete'):
  unknown.append({'attempt_id':aid,'cell_id':row['cell_id'],'billed_duration_ms':billed,'memory_mb':memory,'join_complete':platform.get('join_complete')});continue
 billed=Decimal(str(billed));memory=Decimal(str(memory));assert billed>=0 and memory>0
 gbseconds=billed/Decimal(1000)*memory/Decimal(1024);total+=gbseconds
 group=groups.setdefault(str(memory),{'reports':0,'billed_duration_ms':Decimal(0),'gb_seconds':Decimal(0)})
 group['reports']+=1;group['billed_duration_ms']+=billed;group['gb_seconds']+=gbseconds
result={'schema_version':1,'campaign_id':'lambda-granular-v3-capture-r10','status':'CLOSED_PREFIX_WORKER_USAGE_ACCOUNTED_WITH_EXPLICIT_GAPS','finished_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'source':{'path':str(p.relative_to(CAP)),'sha256':'57164b92d4ca694951b8cfe06ea7fd0bd22765732d406273188129eaefd59d4d','raw_sha256':raw_sha.hexdigest(),'raw_bytes':raw_bytes},'worker_dispatches':710,'settled_outcomes':710,'complete_billing_reports':710-len(unknown),'unknown_billing':unknown,'known_worker_gb_seconds':str(total),'by_memory':{m:{k:str(v) if isinstance(v,Decimal) else v for k,v in g.items()} for m,g in sorted(groups.items())},'formula':'billed_duration_ms /1000 * configured_memory_mb /1024; no missing report is imputed','limitations':['Worker usage only, not global campaign usage, actual account bill, or a dollar cost.','Archive auditor invocations, S3 requests/storage/transfer and local qualification hosts are outside this table.','Every710 dispatch remains charged in the attempt ledger, including failures; missing billing evidence is not a refund.','This is a historical closed-prefix observation, not a live total.'],'cloud_calls':0,'reserve_access':False}
with (Q/'result.json').open('x') as f:json.dump(result,f,indent=2)
print(json.dumps({k:result[k] for k in ['worker_dispatches','complete_billing_reports','known_worker_gb_seconds']}));print('unknown',len(unknown))
