"""One exact returned readiness query: offline preflight; reviewed S3-only settlement."""
import argparse,base64,hashlib,json,shutil,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
ATTEMPT='0bf19781-7d12-4f40-b4f6-ef6e237f499f';CELL='Q3-sf10-m10240-n1';BASE='evidence/attempts/readiness/'+CELL+'/'+ATTEMPT
SOURCE='551bea9dfff1b32bdbfe7fe1531cb9009a4797bcb40563885949c106c588a4b0';BUILD='e2a178a23c76b881cfd607a17c5a8d742ef9e7222ff8b79c5bbd5b83d15e0cfb'
PREFIX='harsh-lambda-granular-v3-r10-g551bea9dfff1-e2a178a2';BUCKET='harsh-lambda-full-v1-356764711652';OWNER='356764711652';KEYPREFIX='campaigns/lambda-granular-v3-capture-r10/readiness/'+CELL+'/'+ATTEMPT+'/'
PINS={'request.json':'0807ad0a889dd475f810647579ced689bb23826684056f0eccffac4eb143767c','invoke-response.bin':'814bbd90c954504b922ddfa3cc65b64c1f6fbabadf9234cf383cd9973815cef6','invoke-metadata.json':'d286de8d22e0c990407452f1a0809dd807af22d35bcdd5be8817a1c15526d576','invoke-controller-timing.json':'ac8760f098b73d322778ddfdc04e1712d51265e4ccf23b4af6746f1c2da12996'}
def sha(raw):return hashlib.sha256(raw).hexdigest()
def enc(x):return(json.dumps(x,sort_keys=True,separators=(',',':'))).encode()
def need(v,c):
 if not v:raise ValueError(c)
def file(rel):
 p=Path(rel);need(not p.is_absolute()and '..'not in p.parts and not {'reserve','sealed-reserve'}.intersection(p.parts),'RECOVERY_PATH_SCOPE');q=ROOT/p;need(q.is_file()and not any(x.is_symlink()for x in(q,*q.parents)),'REGULAR_INPUT_REQUIRED:'+rel);return q
def ref(rel):
 p=file(rel);raw=p.read_bytes();return {'path':rel,'bytes':len(raw),'sha256':sha(raw)}
def preflight():
 sys.path.insert(0,str(ROOT/'python'));import controller as c
 need(sha(file('evidence/source/freeze.json').read_bytes())==SOURCE and sha(file('evidence/build/manifest.json').read_bytes())==BUILD,'ORIGINAL_CURRENT_GENERATION_REQUIRED')
 frozen={x['path']:x for x in json.loads(file('evidence/source/freeze.json').read_bytes())['artifacts']};code=[]
 for p in sorted((ROOT/'python').rglob('*.py')):
  rel=str(p.relative_to(ROOT));actual=ref(rel);need(rel in frozen and actual['sha256']==frozen[rel]['sha256']and actual['bytes']==frozen[rel]['bytes'],'FROZEN_PYTHON_CODE_DRIFT:'+rel);code.append(actual)
 raw=file('evidence/raw/readiness.jsonl').read_bytes();need(raw.endswith(b'\n'),'TORN_LEDGER');rows=[json.loads(x)for x in raw.splitlines()];dispatch=[x for x in rows if x.get('record_type')=='DISPATCH'and x.get('attempt_id')==ATTEMPT];need(len(dispatch)==1 and not any(x.get('attempt_id')==ATTEMPT and x.get('record_type')in('OUTCOME','RESOLUTION')for x in rows),'EXACT_SINGLE_PENDING_DISPATCH_REQUIRED');dispatch=dispatch[0]
 inputs=[]
 for name,pin in PINS.items():row=ref(BASE+'/'+name);need(row['sha256']==pin,'ORIGINAL_INVOKE_BYTES_DRIFT:'+name);inputs.append(row)
 request=json.loads(file(BASE+'/request.json').read_bytes());response=json.loads(file(BASE+'/invoke-response.bin').read_bytes());metadata=json.loads(file(BASE+'/invoke-metadata.json').read_bytes());timing=json.loads(file(BASE+'/invoke-controller-timing.json').read_bytes())
 for doc in (request,response):need((doc['attempt_id'],doc['cell_id'],doc['block'],doc['campaign_id'])==(ATTEMPT,CELL,'readiness','lambda-granular-v3-capture-r10'),'RETURNED_QUERY_IDENTITY')
 need(request['artifact_bucket']==BUCKET and request['artifact_prefix']+'/'==KEYPREFIX and dispatch['request_path']==BASE+'/request.json'and dispatch['request_sha256']==PINS['request.json'],'ORIGINAL_NAMESPACE_AND_REQUEST_BINDING')
 need(metadata.get('StatusCode')==200 and metadata.get('ExecutedVersion')=='1'and not metadata.get('FunctionError')and metadata['ResponseMetadata']['RequestId']==response['request_id'],'FINAL_RESPONSE_METADATA_BINDING')
 indexrel='evidence/deployment/generations/'+SOURCE+'/'+BUILD+'/index.json';index=json.loads(file(indexrel).read_bytes());function=next(x for x in index['functions']if x['memory_mb']==10240);need(dispatch['deployment_identity']=={k:function[k]for k in ('function_name','version','package_sha256')}and function['function_name']==PREFIX+'-m10240'and function['version']=='1'and request['expected_identities']['build']==function['package_sha256'],'DEPLOYED_ORIGINAL_FUNCTION_BINDING')
 log=base64.b64decode(metadata['LogResult']).decode();report=c.platform_report(log,response['request_id']);need(report.get('join_complete')is True and file(BASE+'/platform-tail.log').read_bytes()==log.encode(),'EXISTING_LOCAL_PLATFORM_REPORT_MUST_JOIN_NO_CLOUDWATCH')
 need(type(timing.get('controller_round_trip_ns'))is int and timing['controller_round_trip_ns']>0,'ORIGINAL_ROUNDTRIP_REQUIRED');need(response.get('application_completion_publication',{}).get('status')=='ACKNOWLEDGED','COMPLETION_REPAIR_PUT_NOT_AUTHORIZED')
 for name in ('artifact-index.json','trace-audit.json','trace-auditor-receipt.json','collector-s3-audit.json','plan-comparison.json'):
  p=ROOT/BASE/name;need(not p.exists()and not p.is_symlink(),'DERIVED_TERMINAL_EXISTS_REVIEW_REQUIRED:'+name)
 original=response.get('artifact',response.get('observation_artifact'));need(original['bucket']==BUCKET and original['key'].startswith(KEYPREFIX),'ORIGINAL_OBSERVATION_NAMESPACE');obsref=ref(BASE+'/objects/'+original['sha256']);need(obsref['sha256']==original['sha256']and obsref['bytes']==original['bytes'],'LOCAL_ORIGINAL_OBSERVATION_SHA');observation=json.loads(file(obsref['path']).read_bytes());trace=observation['trace_index'];rawtrace=sum(x['bytes']for x in trace['chunks']);need(len(trace['chunks'])==135 and rawtrace==360217464,'ORIGINAL_TRACE_SIZE_BINDING');need(shutil.disk_usage(ROOT).free>=48*1024**3+2*rawtrace+256*1024**2,'DISK_FLOOR_PLUS_RECOVERY_HEADROOM')
 partial=[ref(str(p.relative_to(ROOT)))for p in sorted((ROOT/BASE).iterdir())if p.is_file()];objects=[ref(str(p.relative_to(ROOT)))for p in sorted((ROOT/BASE/'objects').iterdir())if p.is_file()]
 for row in objects:need(Path(row['path']).name==row['sha256'],'EXISTING_OBJECT_RAW_IDENTITY')
 return {'status':'OFFLINE_PREFLIGHT_EXACT_RETURNED_QUERY_READY_FOR_ROOT_REVIEW','attempt_id':ATTEMPT,'cell_id':CELL,'source_freeze_sha256':SOURCE,'build_manifest_sha256':BUILD,'dispatch':dispatch,'request_inputs':inputs,'index':ref(indexrel),'existing_partial_files':partial,'existing_objects':objects,'frozen_python_sources':code,'observed_response':{k:response.get(k)for k in ('request_id','query_success','correctness_success','trace_complete','archive_complete')},'platform_report':report,'original_roundtrip_ns':timing['controller_round_trip_ns'],'trace_raw_bytes':rawtrace,'trace_chunk_count':135,'network_capability':'S3_HEAD_GET_ONLY_FIXED_BUCKET_EXACT_ATTEMPT_PREFIX','lambda_client_created':False,'new_auditor_session_created':False,'no_reinvoke':True,'attempt_cap_refunded':False,'actual_apply_performed':False}
class S3ReadOnlyAttempt:
 def __init__(self,client):self.__client=client
 def _args(self,kw):
  need(kw.get('Bucket')==BUCKET and isinstance(kw.get('Key'),str)and kw['Key'].startswith(KEYPREFIX),'S3_OUTSIDE_ORIGINAL_ATTEMPT_FORBIDDEN');return dict(kw,ExpectedBucketOwner=OWNER)
 def head_object(self,**kw):return self.__client.head_object(**self._args(kw))
 def get_object(self,**kw):return self.__client.get_object(**self._args(kw))
 def __getattr__(self,name):raise ValueError('AWS_CAPABILITY_FORBIDDEN:'+name)
def apply(review_path,review_sha):
 sys.path.insert(0,str(ROOT/'python'));from actions import campaign_lock,run_action,atomic_create_json
 import controller as c, campaign
 with campaign_lock(ROOT):
  snapshot=preflight();raw=review_path.read_bytes();need(sha(raw)==review_sha,'EXACT_ROOT_REVIEW_SHA');review=json.loads(raw);need(review.get('status')=='ROOT_APPROVED_S3_ONLY_RETURNED_QUERY_SETTLEMENT'and review.get('script_sha256')==sha(Path(__file__).read_bytes())and review.get('preflight_sha256')==sha(enc(snapshot))and review.get('lambda_invocation_authorized')is False and review.get('new_auditor_session_authorized')is False and review.get('attempt_id')==ATTEMPT,'ROOT_REVIEW_SCOPE_BINDING')
  def settle(directory):
   need(preflight()==snapshot,'RECOVERY_PREFLIGHT_CHANGED');atomic_create_json(directory/'original-returned-query-preflight.json',snapshot)
   import boto3
   from botocore.config import Config
   config=campaign.configuration(ROOT);session=boto3.Session(profile_name=config['aws']['profile'],region_name='us-west-1');raws3=session.client('s3',endpoint_url='https://s3.us-west-1.amazonaws.com',config=Config(connect_timeout=10,read_timeout=180,retries={'mode':'standard','total_max_attempts':4},s3={'addressing_style':'path'}));s3=S3ReadOnlyAttempt(raws3)
   rows=c.read_records(c.ledger_path(ROOT,'readiness'));request=json.loads(file(BASE+'/request.json').read_bytes());metadata=json.loads(file(BASE+'/invoke-metadata.json').read_bytes());cell=next(x for x in json.loads(file('evidence/orders/readiness.json').read_bytes())if x['cell_id']==CELL);state=c.CellState(config['blocks']['readiness'],[x for x in rows if x['cell_id']==CELL],cell_id=CELL)
   from operations import ControllerTimings
   with ControllerTimings(ROOT/BASE,ATTEMPT,operation='s3_only_returned_query_recovery_no_reinvoke').activate():
    outcome=c.settle_response(ROOT,config,'readiness',cell,state,s3,ROOT/BASE,request,snapshot['dispatch'],metadata,file(BASE+'/invoke-response.bin').read_bytes(),snapshot['original_roundtrip_ns'],auditor=None)
   return {'attempt_id':ATTEMPT,'cohort':outcome['cohort'],'qualification':outcome['qualification'],'no_reinvoke':True,'attempt_cap_refunded':False,'artifact_paths':[ROOT/BASE/'artifact-index.json',ROOT/BASE/'trace-audit.json',ROOT/'evidence/raw/readiness.jsonl']}
  return run_action(ROOT,'s3-only-returned-query-settlement',[sys.executable,__file__,'--apply'],settle,inputs=[review_path,Path(__file__),*[ROOT/x['path']for x in snapshot['existing_partial_files']],ROOT/'evidence/raw/readiness.jsonl'],why='Settle exact positive returnedquery through unmodified frozenverifier auditor=None; S3HEAD/GET-only capability, noLambda/auditor/session/reinvoke/refund')
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--apply',action='store_true');p.add_argument('--review',type=Path);p.add_argument('--review-sha256');a=p.parse_args()
 if a.apply:
  need(a.review and a.review_sha256,'EXPLICIT_REVIEW_REQUIRED');result=apply(a.review.resolve(),a.review_sha256);print(json.dumps(result,default=str))
 else:
  result=preflight();print(json.dumps({'preflight':result,'preflight_sha256':sha(enc(result))},indent=2,sort_keys=True))
