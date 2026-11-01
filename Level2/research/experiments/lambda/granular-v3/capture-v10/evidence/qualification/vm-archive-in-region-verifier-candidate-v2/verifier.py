"""Finite qualification archive verifier. No DataFusion, query, arbitrary key or unlink authority."""
import gzip,hashlib,json,os,platform,re,shutil,tarfile,tempfile,time,uuid
from pathlib import Path
BUCKET='harsh-lambda-full-v1-356764711652';ACCOUNT='356764711652';REGION='us-west-1'
BASE='campaigns/lambda-granular-v3-capture-r10/qualification-host/full-system-x86-v1/vm-originals-preservation-v1'
ARCHIVE_SHA='89e69e7f5ed623e13468c075d33aa056d15e68995f9de922817ae491e7aa37db';ARCHIVE_BYTES=1481913275
ARCHIVE_KEY=BASE+'/92d2b4ee0548bc1df0a32800ac07796ee1d41d30de20521b330ee1ffa23a5c59/'+ARCHIVE_SHA+'/archive.tar.gz'
INDEX_KEY=ARCHIVE_KEY.rsplit('/',1)[0]+'/index.json'
ETAG='"8199ce0d9588786e84e4c8537bd42f0c"';INDEX_SHA='215d4adcab2c428a63af0c6964a2fea03546462bdb1b10f4d26871f4e67db472';INDEX_BYTES=2171
DECODED_BYTES=2799504384;BUFFER=1024**2;SMALL=65536;SPOOL_CAP=2*1024**3;FREE_RESERVE=160*1024**2
SUCCESS='REMOTE_IN_REGION_FULL_GET_SHA_AND_TAR_RESTORE_PROOF_NOT_UNLINK'

def need(v,c):
 if not v:raise ValueError(c)
def sha(b):return hashlib.sha256(b).hexdigest()
def encoded(v):return (json.dumps(v,sort_keys=True,indent=2,default=str)+'\n').encode()
def canonical_id(v):
 need(isinstance(v,str)and str(uuid.UUID(v))==v,'JOB_UUID');return v
def location(v):
 need(isinstance(v,dict)and set(v)=={'bucket','key','bytes','sha256'},'LOCATION_SCHEMA');need(v['bucket']==BUCKET and isinstance(v['key'],str)and v['key'].startswith(BASE+'/')and len(v['key'])<=1024 and not any(x in ('','..','.')for x in v['key'].split('/')),'LOCATION_SCOPE');need(type(v['bytes'])is int and 0<v['bytes']<=SMALL and isinstance(v['sha256'],str)and re.fullmatch('[0-9a-f]{64}',v['sha256']),'SMALL_IDENTITY');return v

def config(event,context):
 raw=os.environ.get('VM_ARCHIVE_VERIFIER_CONFIG','');need(len(raw.encode())<=SMALL and bool(raw),'CONFIG_BOUND');digest=sha(raw.encode());need(os.environ.get('VM_ARCHIVE_VERIFIER_CONFIG_SHA256')==digest,'CONFIG_SHA');cfg=json.loads(raw);need(set(cfg)in ({'schema_version','archive','index','proof_prefix'},{'schema_version','archive','index','proof_prefix','restore_manifest_ref'})and cfg['schema_version']==1,'CONFIG_FIELDS');need(isinstance(event,dict)and len(encoded(event))<=SMALL and set(event)=={'schema_version','job_id','config_sha256'}and event['schema_version']==1 and event['config_sha256']==digest,'REQUEST_SCHEMA');job=canonical_id(event['job_id']);need(cfg['proof_prefix']==BASE+'/jobs/'+job,'PROOF_PREFIX');a=cfg['archive'];need(a=={'bucket':BUCKET,'key':ARCHIVE_KEY,'bytes':ARCHIVE_BYTES,'sha256':ARCHIVE_SHA,'etag':ETAG,'version_id':None},'EXACT_ARCHIVE_ONLY');i=location(cfg['index']);need(i['bytes']==INDEX_BYTES and i['sha256']==INDEX_SHA and i['key']==INDEX_KEY,'EXACT_INDEX_IDENTITY')
 if 'restore_manifest_ref'in cfg:location(cfg['restore_manifest_ref'])
 package=os.environ.get('VM_VERIFIER_PACKAGE_SHA256','');need(re.fullmatch('[0-9a-f]{64}',package),'PACKAGE_PIN');version=str(context.function_version);arn=context.invoked_function_arn;need(version.isascii()and version.isdecimal()and int(version)>0 and str(int(version))==version,'QUALIFIED_VERSION');need(arn==f'arn:aws:lambda:{REGION}:{ACCOUNT}:function:harsh-lambda-granular-v3-r10-preserve-{package[:12]}:{version}','QUALIFIED_ARN');need(str(context.memory_limit_in_mb)=='1024'and os.environ.get('AWS_REGION')==REGION,'RUNTIME_CONFIG');request_id=context.aws_request_id;need(isinstance(request_id,str)and 0<len(request_id)<=128,'REQUEST_ID');return cfg,digest,job,{'qualified_function_arn':arn,'function_version':version,'package_sha256':package,'request_id':request_id,'python_version':platform.python_version(),'runtime':os.environ.get('AWS_EXECUTION_ENV'),'memory_mb':1024,'architecture':platform.machine()}

def make_client():
 import boto3,botocore
 from botocore.config import Config
 return boto3.client('s3',region_name=REGION,config=Config(retries={'total_max_attempts':1},connect_timeout=5,read_timeout=90)),{'boto3':boto3.__version__,'botocore':botocore.__version__}
def response_identity(response,status):
 m=response.get('ResponseMetadata',{});need(m.get('HTTPStatusCode')==status and bool(m.get('RequestId'))and m.get('RetryAttempts',0)==0,'RESPONSE_STATUS_REQUEST_RETRY');return {'http_status':status,'request_id':m['RequestId'],'etag':response.get('ETag'),'version_id':response.get('VersionId'),'content_length':response.get('ContentLength')}
def head_identity(value):
 response_identity(value,200);need(value.get('ContentLength')==ARCHIVE_BYTES and value.get('ETag')==ETAG and value.get('Metadata',{}).get('sha256')==ARCHIVE_SHA,'HEAD_ARCHIVE_IDENTITY');return {k:value.get(k)for k in ['ContentLength','ETag','VersionId','LastModified','Metadata','ChecksumType','ChecksumCRC32','ChecksumCRC32C','ChecksumSHA256']}
def small_get(s3,loc):
 response=s3.get_object(Bucket=BUCKET,Key=loc['key'],ExpectedBucketOwner=ACCOUNT);body=response['Body']
 try:
  identity=response_identity(response,200);need(response.get('ContentLength')==loc['bytes'],'SMALL_LENGTH');data=body.read(loc['bytes']+1);need(len(data)==loc['bytes']and body.read(1)==b''and sha(data)==loc['sha256'],'SMALL_SHA_LENGTH');return data,identity
 finally:body.close()
def archive_get(s3,path,progress,version=None):
 need(0<ARCHIVE_BYTES<=SPOOL_CAP and shutil.disk_usage(path.parent).free>=ARCHIVE_BYTES+FREE_RESERVE,'INITIAL_TMP_RESERVE')
 kwargs={'Bucket':BUCKET,'Key':ARCHIVE_KEY,'ExpectedBucketOwner':ACCOUNT,'IfMatch':ETAG,'ChecksumMode':'ENABLED'}
 if version is not None:need(isinstance(version,str)and 0<len(version)<=1024,'HEAD_VERSION_BOUND');kwargs['VersionId']=version
 response=s3.get_object(**kwargs);body=response['Body'];count=0;h=hashlib.sha256()
 try:
  identity=response_identity(response,200);need(identity['content_length']==ARCHIVE_BYTES and identity['etag']==ETAG and identity['version_id']==version,'GET_ARCHIVE_HEADERS');need(shutil.disk_usage(path.parent).free>=ARCHIVE_BYTES+FREE_RESERVE,'INITIAL_TMP_RESERVE')
  with path.open('xb')as f:
   while count<ARCHIVE_BYTES:
    block=body.read(min(BUFFER,ARCHIVE_BYTES-count));need(isinstance(block,bytes)and block and len(block)<=min(BUFFER,ARCHIVE_BYTES-count),'ARCHIVE_BODY_TRUNCATED_OR_OVERFLOW');need(shutil.disk_usage(path.parent).free>=FREE_RESERVE+len(block),'TMP_RESERVE');f.write(block);h.update(block);count+=len(block);progress['archive_bytes_received']=count;progress['archive_prefix_sha256']=h.hexdigest()
   need(body.read(1)==b'','ARCHIVE_EXTRA_BODY');f.flush();os.fsync(f.fileno())
  need(count==ARCHIVE_BYTES and h.hexdigest()==ARCHIVE_SHA and count<=SPOOL_CAP,'ARCHIVE_FULL_GET_SHA');return {**identity,'bytes':count,'sha256':h.hexdigest(),'single_full_get':True,'all_bytes_drained':True,'automatic_retries':0}
 finally:body.close()

def validate_index(raw):
 index=json.loads(raw);need(set(index)=={'schema_version','backing_chain','encoding','rows'}and index['schema_version']==1 and isinstance(index['rows'],list)and len(index['rows'])==3,'INDEX_SCHEMA');paths=set();hashes=set()
 for row in index['rows']:
  need(set(row)=={'path','bytes','mode','sha256','original_stat'}and isinstance(row['path'],str)and len(row['path'])<=1024 and not row['path'].startswith('/')and '\\'not in row['path']and all(x not in ('','..','.')for x in row['path'].split('/')),'INDEX_PATH');need(row['path']not in paths and re.fullmatch('[0-9a-f]{64}',row['sha256'])and row['sha256']not in hashes and type(row['bytes'])is int and row['bytes']>0 and type(row['mode'])is int and 0<=row['mode']<=0o777,'INDEX_ROW');paths.add(row['path']);hashes.add(row['sha256'])
 need(sum(x['bytes']for x in index['rows'])==DECODED_BYTES and encoded(index)==raw,'INDEX_TOTAL_CANONICAL');return index

def verify_tar(path,index):
 """Same exact index/regular member/mode/size/SHA semantics; additionally drain gzip EOF."""
 expected={r['sha256']:r for r in index['rows']};seen=set();got_index=False;decompressed=0
 def read(stream,n):
  nonlocal decompressed
  value=stream.read(n);decompressed+=len(value);need(decompressed<=DECODED_BYTES+65536,'TAR_DECODE_BOUND');return value
 def exact(stream,n):
  parts=[];left=n
  while left:
   b=read(stream,min(left,BUFFER));need(b,'TAR_TRUNCATED');parts.append(b);left-=len(b)
  return b''.join(parts)
 with gzip.open(path,'rb')as stream:
  while True:
   block=exact(stream,512)
   if block==b'\0'*512:
    need(exact(stream,512)==b'\0'*512,'TAR_END_MARKERS')
    for tail in iter(lambda:read(stream,BUFFER),b''):need(not tail.strip(b'\0'),'TAR_NONZERO_TRAILING')
    break
   member=tarfile.TarInfo.frombuf(block,'utf-8','strict');need(member.isfile()and member.name and not member.name.startswith('/')and '..'not in member.name.split('/')and '\\'not in member.name,'TAR_REGULAR_PATH')
   if member.name=='index.json':need(not got_index and member.size==len(encoded(index))and exact(stream,member.size)==encoded(index),'TAR_EXACT_INDEX');got_index=True
   else:
    need(member.name.startswith('objects/'),'TAR_MEMBER_PATH');key=member.name[8:];need(key in expected and key not in seen,'TAR_MEMBER_SET');row=expected[key];need(member.size==row['bytes']and member.mode==0o444,'TAR_MEMBER_METADATA');h=hashlib.sha256();left=member.size
    while left:b=exact(stream,min(left,BUFFER));h.update(b);left-=len(b)
    need(h.hexdigest()==key,'TAR_MEMBER_SHA');seen.add(key)
   padding=(-member.size)%512
   if padding:need(exact(stream,padding)==b'\0'*padding,'TAR_PADDING')
 need(got_index and seen==set(expected),'TAR_MISSING_MEMBER');return {'decoded_original_count':len(index['rows']),'decoded_original_bytes':DECODED_BYTES,'exact_index_members_modes_sizes_sha':True,'gzip_fully_drained_eof':True,'filesystem_extraction':False}

def virtual_restore(path,raw):
 manifest=json.loads(raw);need(set(manifest)=={'schema_version','archive_sha256','archive_bytes','plans'}and manifest['schema_version']==1 and manifest['archive_sha256']==ARCHIVE_SHA and manifest['archive_bytes']==ARCHIVE_BYTES and isinstance(manifest['plans'],list)and 1<=len(manifest['plans'])<=3,'RESTORE_MANIFEST');need(sum(x['logical_bytes']for x in manifest['plans'])<=4500000000,'RESTORE_WORK_BOUND');results=[];ids=set()
 with path.open('rb')as source:
  for plan in manifest['plans']:
   need(set(plan)=={'schema_version','plan_id','logical_bytes','sha256','ranges','zero_gaps'}and plan['schema_version']==1 and isinstance(plan['plan_id'],str)and re.fullmatch('[A-Za-z0-9_-]{1,64}',plan['plan_id'])and plan['plan_id']not in ids and type(plan['logical_bytes'])is int and 0<plan['logical_bytes']<=ARCHIVE_BYTES and re.fullmatch('[0-9a-f]{64}',plan['sha256']),'RESTORE_PLAN');ids.add(plan['plan_id']);segments=[]
   need(isinstance(plan['ranges'],list)and isinstance(plan['zero_gaps'],list)and len(plan['ranges'])+len(plan['zero_gaps'])<=256,'RESTORE_SEGMENT_BOUND')
   for row in plan['ranges']:
    need(set(row)=={'source_offset','destination_offset','bytes','sha256'}and all(type(row[x])is int for x in ['source_offset','destination_offset','bytes'])and row['source_offset']>=0 and row['destination_offset']>=0 and row['bytes']>0 and row['source_offset']+row['bytes']<=ARCHIVE_BYTES and re.fullmatch('[0-9a-f]{64}',row['sha256']),'RESTORE_RANGE');segments.append((row['destination_offset'],row['bytes'],row))
   for row in plan['zero_gaps']:
    need(set(row)=={'offset','bytes'}and type(row['offset'])is int and type(row['bytes'])is int and row['offset']>=0 and row['bytes']>0,'RESTORE_ZERO');segments.append((row['offset'],row['bytes'],None))
   cursor=0;whole=hashlib.sha256()
   for offset,n,row in sorted(segments,key=lambda x:x[0]):
    need(offset==cursor and cursor+n<=plan['logical_bytes'],'RESTORE_EXACT_COVERAGE');h=hashlib.sha256();left=n
    if row:source.seek(row['source_offset'])
    while left:
     size=min(left,BUFFER);block=source.read(size)if row else bytes(size);need(len(block)==size,'RESTORE_SLICE_TRUNCATED');h.update(block);whole.update(block);left-=size
    if row:need(h.hexdigest()==row['sha256'],'RESTORE_SLICE_SHA')
    cursor+=n
   need(cursor==plan['logical_bytes']and whole.hexdigest()==plan['sha256'],'RESTORE_WHOLE_SHA');results.append({'plan_id':plan['plan_id'],'logical_bytes':cursor,'sha256':whole.hexdigest(),'range_count':len(plan['ranges']),'zero_gap_count':len(plan['zero_gaps']),'recreated_file_written':False})
 return {'manifest_sha256':sha(raw),'plans':results,'count':len(results),'total_logical_bytes_verified':sum(x['logical_bytes']for x in results)}

def error_code(error):
 value=str(error)if isinstance(error,ValueError)else type(error).__name__;return value if re.fullmatch('[A-Z0-9_]{1,96}',value)else type(error).__name__[:96]
def publish(s3,prefix,name,value):
 raw=encoded(value);need(len(raw)<=SMALL,'PROOF_BOUND');response=s3.put_object(Bucket=BUCKET,Key=prefix+'/'+name,Body=raw,ContentLength=len(raw),IfNoneMatch='*',ExpectedBucketOwner=ACCOUNT,Metadata={'sha256':sha(raw)});m=response.get('ResponseMetadata',{});need(m.get('HTTPStatusCode')==200 and bool(m.get('RequestId'))and m.get('RetryAttempts',0)==0,'PROOF_PUT_RESPONSE');return {'bucket':BUCKET,'key':prefix+'/'+name,'bytes':len(raw),'sha256':sha(raw),'version_id':response.get('VersionId'),'etag':response.get('ETag'),'put_request_id':m['RequestId']}
def lambda_handler(event,context):
 cfg=None;s3=None;progress={};tmp=None;started=time.time_ns()
 try:
  cfg,config_sha,job,identity=config(event,context);s3,sdk=make_client();identity['sdk_versions']=sdk;raw,index_get=small_get(s3,cfg['index']);index=validate_index(raw);restore_raw=None;restore_get=None
  if 'restore_manifest_ref'in cfg:restore_raw,restore_get=small_get(s3,cfg['restore_manifest_ref'])
  before=s3.head_object(Bucket=BUCKET,Key=ARCHIVE_KEY,ExpectedBucketOwner=ACCOUNT,ChecksumMode='ENABLED');head_before=head_identity(before);tmp=Path(tempfile.mkdtemp(prefix='vm-archive-'+job+'-'));archive=tmp/'archive.tar.gz';full=archive_get(s3,archive,progress,head_before['VersionId']);decode=verify_tar(archive,index);restoration=virtual_restore(archive,restore_raw)if restore_raw is not None else None;after=s3.head_object(Bucket=BUCKET,Key=ARCHIVE_KEY,ExpectedBucketOwner=ACCOUNT,ChecksumMode='ENABLED');head_after=head_identity(after);need(head_after==head_before,'FINAL_HEAD_CHANGED');proof={'schema_version':1,'status':SUCCESS,'job_id':job,'config_sha256':config_sha,'identity':identity,'archive':cfg['archive'],'index_ref':cfg['index'],'index_get':index_get,'full_get':full,'before_head_identity':head_before,'after_head_identity':head_after,'decode':decode,'restore_manifest_ref':cfg.get('restore_manifest_ref'),'restore_manifest_get':restore_get,'virtual_restoration':restoration,'originals_or_local_cache_modified':False,'unlink_authorized':False,'query_invocations':0,'verification_started_utc_ns':started,'verification_completed_utc_ns':time.time_ns()};receipt=publish(s3,cfg['proof_prefix'],'proof.json',proof);return {'schema_version':1,'status':SUCCESS,'job_id':job,'config_sha256':config_sha,'identity':identity,'proof_ref':receipt,'decode':decode,'virtual_restoration':restoration,'unlink_authorized':False}
 except BaseException as error:
  failure={'schema_version':1,'status':'REMOTE_IN_REGION_VERIFICATION_FAILED_NOT_UNLINK','error_code':error_code(error),'progress':progress,'query_invocations':0,'unlink_authorized':False};failure_ref=None
  if cfg is not None and s3 is not None:
   try:failure_ref=publish(s3,cfg['proof_prefix'],'failure.json',failure)
   except BaseException:failure['failure_publication']='FAILED_OR_AMBIGUOUS_NO_RETRY'
  return {**failure,'failure_ref':failure_ref}
 finally:
  if tmp is not None:shutil.rmtree(tmp)
