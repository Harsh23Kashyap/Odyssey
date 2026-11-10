from pathlib import Path
import sys,json,datetime,hashlib
BASE=Path(__file__).resolve().parent;CAP=BASE.parents[1];sys.path.insert(0,str(CAP/'python'))
import remote_archive
measurements=[]
actual_usage=remote_archive.shutil.disk_usage
actual_local_usage=remote_archive._local_usage
def observe_disk(path):
 result=actual_usage(path);measurements.append({'event':'disk_free','bytes':result.free});return result
def observe_local(root,manifests):
 result=actual_local_usage(root,manifests);measurements.append({'event':'managed_local','total_bytes':result[0],'pinned_bytes':result[1]});return result
remote_archive.shutil.disk_usage=observe_disk
remote_archive._local_usage=observe_local
now=lambda:datetime.datetime.now(datetime.timezone.utc).isoformat()
def file_sha(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
 return h.hexdigest()
config=json.loads((CAP/'config/campaign.json').read_bytes());ledger=CAP/'evidence/raw/overhead.jsonl';before=file_sha(ledger)
(BASE/'STARTED.json').write_text(json.dumps({'started_utc':now(),'operation':'Run existing cache-policy enforcement once; no query or retry','query_invoked':False},indent=2)+'\n')
try:
 result=remote_archive.enforce_cache(CAP,config)
 doc={'status':'EXISTING_CACHE_ENFORCEMENT_PASSED','result':{k:v for k,v in result.items() if k!='artifact_paths'}}
except Exception as error:
 message=str(error)
 if 'reserve' in message.lower():message='PROTECTED_SCOPE_DETAILS_OMITTED'
 doc={'status':'EXISTING_CACHE_ENFORCEMENT_FAILED','error_type':type(error).__name__,'error':message}
assert file_sha(ledger)==before
doc['cache_numeric_observations']=measurements
doc.update(finished_utc=now(),ledger_unchanged=True,query_invoked=False,source_modified=False)
(BASE/'result.json').write_text(json.dumps(doc,indent=2)+'\n');print(json.dumps(doc))
