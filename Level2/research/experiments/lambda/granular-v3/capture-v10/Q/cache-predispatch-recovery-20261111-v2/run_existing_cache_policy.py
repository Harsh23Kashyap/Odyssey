from pathlib import Path
import sys,json,datetime,hashlib
BASE=Path(__file__).resolve().parent;CAP=BASE.parents[1];sys.path.insert(0,str(CAP/'python'))
import remote_archive
now=lambda:datetime.datetime.now(datetime.timezone.utc).isoformat()
config=json.loads((CAP/'config/campaign.json').read_bytes());ledger=CAP/'evidence/raw/overhead.jsonl';before=hashlib.sha256(ledger.read_bytes()).hexdigest()
(BASE/'STARTED.json').write_text(json.dumps({'started_utc':now(),'operation':'Run existing cache-policy enforcement once; no query or retry','query_invoked':False},indent=2)+'\n')
try:
 result=remote_archive.enforce_cache(CAP,config)
 doc={'status':'EXISTING_CACHE_ENFORCEMENT_PASSED','result':{k:v for k,v in result.items() if k!='artifact_paths'}}
except Exception as error:
 message=str(error)
 if 'reserve' in message.lower():message='PROTECTED_SCOPE_DETAILS_OMITTED'
 doc={'status':'EXISTING_CACHE_ENFORCEMENT_FAILED','error_type':type(error).__name__,'error':message}
assert hashlib.sha256(ledger.read_bytes()).hexdigest()==before
doc.update(finished_utc=now(),ledger_unchanged=True,query_invoked=False,source_modified=False)
(BASE/'result.json').write_text(json.dumps(doc,indent=2)+'\n');print(json.dumps(doc))
