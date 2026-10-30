"""Read-only phase ownership observation. No deletion or mutation API exists here."""
import argparse,base64,hashlib,json,os,re,time
from pathlib import Path
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2]
ACCOUNT='356764711652';REGION='us-west-1';PROFILE='edinburgh-shyam'
PREFIXES=('harsh-lambda-granular-v3','harsh-lambda-v3-output-')
SAVED='evidence/qualification/final-closure-ownership-v1/metadata-r1/cleanup-ownership.pending.json'
SAVED_SHA='c1ae554ed0cadd831341b63d34708f7801c141cba7338dfbcaccf0413f120cb7'
CONFIG_AUTHORITIES={'evidence/deployment/generations/8e9c080bdedb0feed15c9400cd94d2e94f19cda382f839e90c15acccd2489f4f/223b10ea12568c382b55c5ee08c471abd0ba25364c66916b037688c1d6cf90f8/index.json':'115868ff5590cc9ac94bcd90aa439bf17c075095fbf3423726ee14a9612b039d','evidence/qualification/output-only-deployment-v2/qualification-packet-windowed-v5-r1/output-deployment-index.json':'eafda36f386e4d96b250ce7015646a2536b774d454e6a097a947ea9ef76b1631'}
MAX_PAGES=200;MAX_FUNCTIONS=500;MAX_VERSIONS=1000;MAX_ALIASES=1000
TAGS=('campaign','source_freeze','build_manifest','worker_role','deployment_intent')
CONFIG=('FunctionName','FunctionArn','Version','CodeSha256','CodeSize','MemorySize','Timeout','Runtime','Architectures','State','LastUpdateStatus','RevisionId','PackageType','Handler','Role')
class GuardError(ValueError):pass
def need(v,c):
 if not v:raise GuardError(c)
def owned_name(name):return isinstance(name,str)and (name==PREFIXES[0]or name.startswith(PREFIXES[0]+'-')or name.startswith(PREFIXES[1]))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def canonical(v):return (json.dumps(v,sort_keys=True,separators=(',',':'))+'\n').encode()
def safe_file(root,rel):
 p=Path(rel);need(not p.is_absolute()and '..'not in p.parts and not any('reserve'in s.lower()or'confirmation'in s.lower()for s in p.parts),'SUBJECT_PATH_SCOPE');current=Path(root)
 for part in p.parts:current/=part;need(not current.is_symlink(),'SUBJECT_SYMLINK')
 need(current.is_file(),'SUBJECT_MISSING');return current

def destination(value):
 p=Path(value).absolute();need(p.parent==HERE and not p.exists()and not p.is_symlink(),'FRESH_DIRECT_CHILD_OUTPUT_REQUIRED');q=p
 while q!=q.parent:need(not q.is_symlink(),'OUTPUT_SYMLINK');q=q.parent
 return p
def error_info(error):
 response=getattr(error,'response',{});response=response if isinstance(response,dict)else{};meta=response.get('ResponseMetadata')or{};detail=response.get('Error')or{};code=detail.get('Code');status=meta.get('HTTPStatusCode')
 # Never persist SDK Message, body, repr, headers or URL.
 return {'guard_code':str(error)if isinstance(error,GuardError)else None,'status':'NOT_FOUND_RESPONSE'if code=='ResourceNotFoundException'else'PERMISSION_DENIED'if code in('AccessDenied','AccessDeniedException','UnauthorizedOperation')else'READ_API_FAILED','error_class':type(error).__name__,'aws_error_code':code if isinstance(code,str)and re.fullmatch(r'[A-Za-z0-9_.-]{1,100}',code)else None,'http_status':status if type(status)is int else None,'request_id':meta.get('RequestId')if isinstance(meta.get('RequestId'),str)and re.fullmatch(r'[A-Za-z0-9-]{1,100}',meta['RequestId'])else None}
def safe_config(raw):
 result={k:raw[k]for k in CONFIG if k in raw}
 layers=raw.get('Layers',[]);result['Layers']=[{'Arn':v['Arn'],'CodeSize':v.get('CodeSize')}for v in layers if isinstance(v,dict)and isinstance(v.get('Arn'),str)]
 if isinstance(raw.get('EphemeralStorage'),dict):result['EphemeralStorage']={'Size':raw['EphemeralStorage'].get('Size')}
 return result
def exact_arn(name,value,version=None):
 base=f'arn:aws:lambda:{REGION}:{ACCOUNT}:function:{name}'
 return value in([base]if version is None else[base+':'+version])

def pages(call,key,base=None,limit=MAX_FUNCTIONS,project=None):
 """Manual bounded AWS Marker/NextMarker, retaining partial sanitized collection later."""
 result=[];marker=None;seen=set();error=None
 for page in range(MAX_PAGES):
  args=dict(base or{});args['MaxItems']=50
  if marker is not None:args['Marker']=marker
  try:response=call(**args)
  except Exception as e:error=error_info(e);break
  values=response.get(key)
  if not isinstance(values,list):error={'status':'INVALID_RESPONSE','reason':'MISSING_LIST_FIELD'};break
  result.extend(project(values)if project else values)
  if len(result)>limit:result=result[:limit];error={'status':'TRUNCATED','reason':'ITEM_BOUND_EXCEEDED'};break
  next_marker=response.get('NextMarker')
  if not next_marker:
   if response.get('IsTruncated') is True or response.get('Truncated') is True:error={'status':'TRUNCATED','reason':'TRUNCATED_WITHOUT_MARKER'}
   break
  if not isinstance(next_marker,str)or next_marker in seen:error={'status':'TRUNCATED','reason':'REPEATED_OR_INVALID_MARKER'};break
  seen.add(next_marker);marker=next_marker
 else:error={'status':'TRUNCATED','reason':'PAGE_BOUND_EXCEEDED'}
 return result,{'status':'COMPLETE'if error is None else error['status'],'error':error,'pages_observed':page+1}

def compare(saved,observed,tags,expected_config=None):
 expected=saved['qualified_arn'];code=observed.get('CodeSha256');actual=None
 try:actual=base64.b64decode(code,validate=True).hex()if isinstance(code,str)else None
 except Exception:pass
 fields={'qualified_arn':observed.get('FunctionArn')==expected,'published_version':str(observed.get('Version'))==str(saved['published_version']),'package_sha256':actual==saved['package_sha256']}
 if saved.get('layer_arn'):fields['saved_layer_arn']=[v['Arn']for v in observed.get('Layers',[])]==[saved['layer_arn']]
 observed_safe=safe_config(observed)
 config_matches={k:observed_safe.get(k)==v for k,v in(expected_config or{}).items()if k in('MemorySize','Runtime','Architectures','Timeout','EphemeralStorage','Layers','PackageType','Handler','Role')}
 tag_expect={'campaign':'lambda-granular-v3-capture-r10'}
 for key in('source_freeze_sha256','build_manifest_sha256'):
  if saved.get(key):tag_expect[{'source_freeze_sha256':'source_freeze','build_manifest_sha256':'build_manifest'}[key]]=saved[key]
 return {'status':'SAVED_CONFIG_MATCH_TAG_REVIEW_PENDING'if all(fields.values())and all(config_matches.values())else'SAVED_SUBJECT_MISMATCH','field_matches':fields,'saved_configuration_matches':config_matches,'saved_configuration_scope':'Allowlisted saved deployment config'if expected_config else'No complete saved config selected; package/ARN/version plus available layer/tag expectations only','tag_matches':{k:tags.get(k)==v for k,v in tag_expect.items()}if tags is not None else None,'cleanup_authorized':False}

def reconcile(client,saved,expected_configs=None):
 subjects=saved.get('known_functions');need(isinstance(subjects,list)and len(subjects)==7 and len({x['qualified_arn']for x in subjects})==7 and all(owned_name(x['function_name'])for x in subjects),'EXACT_SEVEN_SAVED_SUBJECTS_REQUIRED');by_name={r['function_name']:r for r in subjects};need(len(by_name)==7,'DUPLICATE_SAVED_NAME')
 listings,pagination=pages(client.list_functions,'Functions',limit=MAX_FUNCTIONS,project=lambda items:[safe_config(r)for r in items if isinstance(r,dict)and owned_name(r.get('FunctionName'))])
 # Scope filter precedes copying configuration or calling any per-function API.
 selected={}
 for row in listings:
  name=row.get('FunctionName')if isinstance(row,dict)else None
  if owned_name(name):
   if name in selected:
    pagination={'status':'TRUNCATED','error':{'status':'TRUNCATED','reason':'DUPLICATE_PHASE_LIST_ITEM'},'pages_observed':pagination['pages_observed']}
   else:selected[name]=row
 need(len(selected)<=MAX_FUNCTIONS,'PHASE_FUNCTION_BOUND_EXCEEDED')
 records=[];consumer_map={};tag_keys_seen=set()
 for name,row in sorted(selected.items()):
  record={'function_name':name,'scope':'KNOWN_SAVED_SUBJECT'if name in by_name else'DISCOVERED_PHASE_PREFIX_UNRESOLVED','listed_config':safe_config(row),'cleanup_authorized':False};base=f'arn:aws:lambda:{REGION}:{ACCOUNT}:function:{name}'
  need(exact_arn(name,row.get('FunctionArn')),'LISTED_FUNCTION_ARN_SCOPE')
  try:
   response=client.list_tags(Resource=base);raw_tags=response.get('Tags');need(isinstance(raw_tags,dict),'TAGS_RESPONSE_INVALID');tags={k:(v if re.fullmatch({'campaign':r'lambda-granular-v3-[A-Za-z0-9_-]{1,80}','source_freeze':r'[a-f0-9]{64}','build_manifest':r'[a-f0-9]{64}','deployment_intent':r'[a-f0-9-]{32,36}','worker_role':r'(main|output|auditor|analysis|operator)'}[k],v)else '<UNEXPECTED_FORMAT>')for k,v in raw_tags.items()if k in TAGS and isinstance(v,str)};record['tags']={'status':'VISIBLE','ownership_fields':tags}
  except Exception as e:tags=None;record['tags']=error_info(e)
  try:
   current=client.get_function_configuration(FunctionName=name);need(current.get('FunctionName')==name and exact_arn(name,current.get('FunctionArn')),'CURRENT_FUNCTION_IDENTITY_MISMATCH');record['current_config']={'status':'OBSERVED','configuration':safe_config(current)}
  except Exception as e:record['current_config']=error_info(e)
  versions,vstatus=pages(client.list_versions_by_function,'Versions',{'FunctionName':name},MAX_VERSIONS);version_rows=[]
  for v in versions:
   version=str(v.get('Version',''))
   if version=='$LATEST':continue
   need(re.fullmatch(r'[1-9][0-9]*',version)is not None and v.get('FunctionName')==name and exact_arn(name,v.get('FunctionArn'),version),'PUBLISHED_VERSION_IDENTITY_MISMATCH');version_rows.append(safe_config(v))
  record['published_versions']={'pagination':vstatus,'items':version_rows}
  aliases,astatus=pages(client.list_aliases,'Aliases',{'FunctionName':name},MAX_ALIASES);safe_alias=[]
  for a in aliases:
   alias=a.get('Name');version=str(a.get('FunctionVersion',''));need(isinstance(alias,str)and re.fullmatch(r'[A-Za-z0-9-_]{1,128}',alias)and exact_arn(name,a.get('AliasArn'),alias),'ALIAS_IDENTITY_MISMATCH');safe_alias.append({'Name':alias,'AliasArn':a['AliasArn'],'FunctionVersion':version,'RevisionId':a.get('RevisionId'),'weighted_published_versions':list((a.get('RoutingConfig',{}).get('AdditionalVersionWeights')or{}).keys())})
  record['aliases']={'pagination':astatus,'items':safe_alias}
  if name in by_name:
   subject=by_name[name];record['saved_subject']=subject
   try:
    version=str(subject['published_version']);qualified=client.get_function_configuration(FunctionName=name,Qualifier=version);need(qualified.get('FunctionName')==name and exact_arn(name,qualified.get('FunctionArn'),version),'QUALIFIED_FUNCTION_IDENTITY_MISMATCH');record['saved_version_observation']={'status':'OBSERVED','configuration':safe_config(qualified),'comparison':compare(subject,qualified,tags,(expected_configs or{}).get(name))}
   except Exception as e:record['saved_version_observation']=error_info(e)
  else:record['unresolved']=['Prefix match is not ownership approval; locate original create/deploy receipt, source/build and exact tags.']
  configs=[record['listed_config'],*[v for v in version_rows]]
  if record['current_config'].get('configuration'):configs.append(record['current_config']['configuration'])
  for c in configs:
   for layer in c.get('Layers',[]):consumer_map.setdefault(layer['Arn'],set()).add(c.get('FunctionArn')or base)
  records.append(record)
 missing=[{'function_name':name,'qualified_arn':s['qualified_arn'],'status':'NOT_LISTED_NOT_PROVEN_ABSENT'if pagination['status']!='COMPLETE'else'NOT_IN_COMPLETE_LIST_REQUIRES_DIRECT_FRESH_CHECK','cleanup_authorized':False}for name,s in sorted(by_name.items())if name not in selected]
 return {'status':'OBSERVED_SNAPSHOT_NOT_CLEANUP_AUTHORITY','account':ACCOUNT,'region':REGION,'profile':PROFILE,'function_prefix_filters':list(PREFIXES),'list_functions_pagination':pagination,'phase_functions':records,'saved_subjects_not_listed':missing,'layer_consumers':{arn:sorted(ids)for arn,ids in sorted(consumer_map.items())},'layer_consumer_scope':'Observed matching phase functions and permitted published versions only; nonmatching functions not persisted or queried, so all-account layer consumer completeness is NOT established.','other_function_details_persisted':False,'cleanup_authorized':False,'write_api_calls':0,'unresolved':['Any denied/incomplete version, alias or tag response blocks whole-function deletion authority.','Historical prefix matches require original ownership receipts; no source identity is inferred.','Fresh final check and exact root review remain mandatory after closure/upload/replay.','No layer deletion authority; all-account consumers were not inspected.']}

def make_clients():
 import boto3
 from botocore.config import Config
 session=boto3.Session(profile_name=PROFILE,region_name=REGION);config=Config(connect_timeout=5,read_timeout=15,retries={'total_max_attempts':1,'mode':'standard'})
 identity=session.client('sts',config=config).get_caller_identity();need(identity.get('Account')==ACCOUNT,'AWS_ACCOUNT_MISMATCH');return session.client('lambda',config=config)
def save(path,value):
 with path.open('x')as f:json.dump(value,f,indent=2,sort_keys=True);f.write('\n');f.flush();os.fsync(f.fileno())
def capture(root,output):
 output=destination(output);subject=safe_file(root,SAVED);need(sha(subject)==SAVED_SHA,'SAVED_SUBJECT_FILE_CHANGED');saved=json.loads(subject.read_bytes());need(saved.get('account')==ACCOUNT and saved.get('region')==REGION,'SAVED_ACCOUNT_REGION_MISMATCH')
 configs={}
 for rel,h in CONFIG_AUTHORITIES.items():
  authority=safe_file(root,rel);need(sha(authority)==h,'SAVED_CONFIG_AUTHORITY_CHANGED')
  for row in json.loads(authority.read_bytes())['functions']:
   need(row['function_name']not in configs,'DUPLICATE_SAVED_CONFIG');configs[row['function_name']]=safe_config(row['configuration'])
 output.mkdir(mode=0o700);report=None;started=time.time_ns();executed_sha=sha(Path(__file__))
 try:
  client=make_clients();report=reconcile(client,saved,configs);
  for rel,h in CONFIG_AUTHORITIES.items():need(sha(safe_file(root,rel))==h,'POST_SAVED_CONFIG_AUTHORITY_CHANGED')
  need(sha(Path(__file__))==executed_sha,'EXECUTED_SOURCE_CHANGED');need(sha(subject)==SAVED_SHA,'POST_SAVED_SUBJECT_FILE_CHANGED');report.update(saved_configuration_authorities=CONFIG_AUTHORITIES,observed_started_utc_ns=started,observed_completed_utc_ns=time.time_ns(),saved_subject_path=SAVED,saved_subject_sha256=SAVED_SHA,executed_source_sha256=executed_sha);save(output/'observation.json',report);return report
 except Exception as e:
  failure={'status':'READONLY_CAPTURE_FAILED_NO_AUTHORITY','failure':error_info(e),'write_api_calls':0,'saved_subject_sha256':SAVED_SHA};save(output/'failure.json',failure);raise GuardError('READONLY_CAPTURE_FAILED_SAFE_ERROR')from None

def main():
 p=argparse.ArgumentParser();p.add_argument('--root',type=Path,default=ROOT);p.add_argument('--output',type=Path);p.add_argument('--capture-readonly',action='store_true');a=p.parse_args()
 if not a.capture_readonly:print(json.dumps({'status':'PENDING_ROOT_REVIEW_EXPLICIT_CAPTURE_REQUIRED','sdk_imported':False,'input_files_opened':False}));return
 need(a.root.resolve()==ROOT and a.output is not None,'EXACT_ROOT_AND_FRESH_OUTPUT_REQUIRED');v=capture(a.root,a.output);print(json.dumps({'status':v['status'],'phase_function_count':len(v['phase_functions']),'cleanup_authorized':False}))
if __name__=='__main__':main()
