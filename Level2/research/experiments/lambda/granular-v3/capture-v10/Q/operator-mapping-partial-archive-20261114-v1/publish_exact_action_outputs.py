"""Publish only one completed nonreserve action's exact outputs; no query calls."""
from pathlib import Path
import datetime, hashlib, json, sys
import boto3
from botocore.config import Config
BASE=Path(__file__).resolve().parent
ROOT=BASE.parents[1]
sys.path.insert(0,str(ROOT/'python'))
from actions import atomic_create_json, digest
from archive_upload import _put_if_absent
from remote_archive import verify_remote_reference
ACTION='47bc60a70d894f1c82602d238ea67541'
terminal=ROOT/'evidence/actions'/ACTION/'terminal.json'
receipt=json.loads(terminal.read_bytes())
assert receipt['status']=='SUCCEEDED' and receipt['operation']=='operator-mapping'
config=json.loads((ROOT/'config/campaign.json').read_bytes())
rows=[*receipt['outputs'],{'path':str(terminal.relative_to(ROOT)),'bytes':terminal.stat().st_size,'sha256':digest(terminal)}]
assert len(rows)==6
for row in rows:
 path=ROOT/row['path']
 assert path.resolve().is_relative_to(ROOT/'evidence/actions'/ACTION)
 assert not path.is_symlink() and path.stat().st_size==row['bytes'] and digest(path)==row['sha256']
atomic_create_json(BASE/'STARTED.json',{'status':'STARTED','operation':'EXACT_NONRESERVE_OPERATOR_MAPPING_ACTION_OUTPUTS_PARTIAL_ARCHIVE','rows':rows,'query_invoked':False,'reserve_accessed':False})
session=boto3.Session(profile_name='edinburgh-shyam',region_name='us-west-1')
client_config=Config(connect_timeout=8,read_timeout=30,retries={'total_max_attempts':3})
assert session.client('sts',config=client_config).get_caller_identity()['Account']=='356764711652'
s3=session.client('s3',config=client_config)
verified=[]
for row in rows:
 reference={'bucket':config['aws']['bucket'],'key':config['aws']['artifact_prefix']+'/engineering/operator-mapping-outputs-v1/objects/'+row['sha256'],'sha256':row['sha256'],'bytes':row['bytes']}
 _put_if_absent(ROOT,{'local':row['path'],'remote':reference},s3,BASE/'operations.jsonl')
 remote=verify_remote_reference(s3,reference)
 assert remote['sha256']==row['sha256'] and remote['bytes']==row['bytes']
 verified.append({'local':row,'remote':remote})
result={'status':'EXACT_OPERATOR_MAPPING_ACTION_OUTPUTS_FULL_GET_SHA_VERIFIED','finished_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'action_id':ACTION,'objects':verified,'object_count':len(verified),'total_source_bytes':sum(row['bytes'] for row in rows),'full_campaign_archive_closure':False,'scope':'Only six exact nonreserve operator-mapping action outputs and terminal; source/input closure is separate.','local_evidence_deleted':False,'query_invoked':False,'reserve_accessed':False}
atomic_create_json(BASE/'result.json',result)
print(json.dumps({k:v for k,v in result.items() if k!='objects'}))
