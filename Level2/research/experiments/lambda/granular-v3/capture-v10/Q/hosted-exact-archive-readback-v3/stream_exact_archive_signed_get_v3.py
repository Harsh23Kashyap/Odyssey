#!/usr/bin/env python3
"""Read one explicitly reviewed S3 object by presigned GET and verify every tar member."""
from __future__ import annotations
import argparse, datetime as dt, hashlib, importlib.util, json, os, signal, ssl, stat, subprocess, sys, time, urllib.error, urllib.parse, urllib.request
from pathlib import Path, PurePosixPath

CAP=Path(__file__).resolve().parents[2]; REPO=CAP.parents[5]; HERE=Path(__file__).resolve().parent
POLICY_REL='Q/hosted-exact-archive-readback-v3/candidate-policy-v3.json'
REVIEW_PREFIX='Q/hosted-exact-archive-readback-v3/reviews/'
READER_REL='Q/hosted-exact-archive-readback-v3/stream_exact_archive_signed_get_v3.py'
TEST_REL='Q/hosted-exact-archive-readback-v3/test_stream_exact_archive_signed_get_v3.py'
WORKFLOW_BODY_REL='Q/hosted-exact-archive-readback-v3/workflow_hosted_exact_archive_candidate_v3.yml'
WORKFLOW_REL='.github/workflows/edinburgh-granular-v3-native-package-retention.yml'
BEFOREIMAGE_REL='Q/hosted-exact-archive-readback-v2/registered-workflow-beforeimage-v1.yml'
BEFOREIMAGE_SHA='db7f7f063adffb79a5f891e699d10d818745ef3e4ebb80dd131254670ba2f8d4'
VERIFIER_REL='Q/retired-build-cache-retention-v1/v2/verify_full_get_v2.py'
VERIFIER_SHA='a7791cef0fbe8427f4ba887906c02542b08fe23fc7f666c3a674ebf8f86aa639'
ACCOUNT='356764711652'; BUCKET='harsh-lambda-full-v1-356764711652'; REGION='us-west-1'; KEY_PREFIX='campaigns/lambda-granular-v3-capture-r10/'
CHUNK=1024*1024; MAX_ARCHIVE=2*1024*1024*1024; MAX_JSON=16*1024*1024; MAX_PROOF=8*1024*1024
SOCKET_TIMEOUT=60; HARD_DEADLINE=1200; URL_MAX_AGE=300; URL_MAX_EXPIRY=900; PROGRESS_BYTES=32*1024*1024
TARGET_PREFIX='Q/hosted-exact-archive-readback-v3/targets/'

class Refusal(RuntimeError):
 def __init__(self,code,status=None,request_id=None): super().__init__(code); self.code=code; self.status=status; self.request_id=request_id
class HardDeadline(Refusal): pass
def need(ok,code):
 if not ok: raise Refusal(code)
def sha(raw): return hashlib.sha256(raw).hexdigest()
def canonical(obj): return (json.dumps(obj,sort_keys=True,indent=2)+'\n').encode()
def safe_rel(rel):
 need(isinstance(rel,str) and rel and '\\' not in rel,'PATH_TYPE'); q=PurePosixPath(rel)
 need(not q.is_absolute() and q.as_posix()==rel and all(x not in ('','.','..') for x in q.parts),'PATH_INVALID')
 return rel
def safe_file(root,rel,cap):
 rel=safe_rel(rel); p=root; parts=PurePosixPath(rel).parts
 for i,part in enumerate(parts):
  p=p/part
  try: st=p.lstat()
  except OSError: raise Refusal('PATH_FILE_UNAVAILABLE') from None
  need(not stat.S_ISLNK(st.st_mode) and (i==len(parts)-1 or stat.S_ISDIR(st.st_mode)),'PATH_SYMLINK_OR_TYPE')
 need(stat.S_ISREG(st.st_mode) and st.st_size<=cap,'FILE_TYPE_OR_CAP')
 try: raw=p.read_bytes(); st2=p.stat()
 except OSError: raise Refusal('FILE_READ_FAILURE') from None
 need(len(raw)==st.st_size and (st2.st_dev,st2.st_ino,st2.st_mtime_ns)==(st.st_dev,st.st_ino,st.st_mtime_ns),'FILE_CHANGED')
 return p,raw
def read_ref(root,refrow,cap=MAX_JSON):
 need(isinstance(refrow,dict) and set(refrow)=={'path','bytes','sha256'},'REF_SHAPE'); p,raw=safe_file(root,refrow['path'],cap)
 need(len(raw)==refrow['bytes'] and sha(raw)==refrow['sha256'],'REF_IDENTITY'); return p,raw
def parse(raw,code):
 try: obj=json.loads(raw)
 except (UnicodeDecodeError,json.JSONDecodeError): raise Refusal('JSON_INVALID:'+code) from None
 need(isinstance(obj,dict),'JSON_OBJECT:'+code); return obj
def expected_host(target): return f"{target['bucket']}.s3.{target['region']}.amazonaws.com"
def validate_object_scope(obj,policy):
 scope=policy.get('fixed_scope',{}); host=expected_host(obj)
 need(obj.get('bucket')==scope.get('bucket')==BUCKET and obj.get('region')==scope.get('region')==REGION and obj.get('expected_bucket_owner')==scope.get('expected_bucket_owner')==ACCOUNT,'TARGET_AWS_SCOPE')
 key=obj.get('key'); need(isinstance(key,str) and key.startswith(scope.get('campaign_key_prefix')==KEY_PREFIX and KEY_PREFIX) and '\\' not in key and '//' not in key and all(x not in ('.','..') for x in key.split('/')),'TARGET_KEY_SCOPE')
 need(obj.get('bytes') is not None and isinstance(obj['bytes'],int) and 0<obj['bytes']<=MAX_ARCHIVE,'TARGET_COMPRESSED_CAP')
 need(isinstance(obj.get('sha256'),str) and len(obj['sha256'])==64 and all(c in '0123456789abcdef' for c in obj['sha256']),'TARGET_SHA')
 need(isinstance(obj.get('etag'),str) and len(obj['etag'])<=256 and obj.get('etag') and obj.get('version_id') is None,'TARGET_ETAG_OR_VERSION')
 need(obj.get('presigned_host')==host and host==BUCKET+'.s3.us-west-1.amazonaws.com','TARGET_HOST')
 return obj
def load_pure_verifier(root,policy):
 vref=policy.get('pure_verifier_ref'); p,raw=read_ref(root,vref,32*MAX_JSON); need(vref=={'path':VERIFIER_REL,'bytes':21814,'sha256':VERIFIER_SHA} and sha(raw)==VERIFIER_SHA,'PURE_VERIFIER_PIN')
 spec=importlib.util.spec_from_loader('exact_archive_pinned_pure_v2',loader=None); module=importlib.util.module_from_spec(spec); module.__file__=str(p); exec(compile(raw,str(p),'exec'),module.__dict__)
 need(callable(getattr(module,'verify_archive_stream',None)),'PURE_VERIFIER_API'); return module
def validate_target(root,policy,target_rel,target_sha):
 target_rel=safe_rel(target_rel); need(target_rel.startswith(policy['target_manifest_prefix']) and target_rel.startswith(TARGET_PREFIX),'TARGET_PATH_PREFIX')
 _,traw=safe_file(root,target_rel,MAX_JSON); need(len(target_sha)==64 and sha(traw)==target_sha,'TARGET_MANIFEST_SHA'); target=parse(traw,'target-manifest')
 need(target.get('schema')=='hosted-exact-archive-target-v1' and target.get('status')=='TARGET_BYTES_PINNED_PENDING_ROOT_REVIEW' and target.get('campaign_id')=='lambda-granular-v3-capture-r10','TARGET_MANIFEST_STATE')
 obj=validate_object_scope(target.get('object',{}),policy)
 mr=target.get('member_manifest_ref'); _,mraw=read_ref(root,mr,MAX_JSON); members=parse(mraw,'member-manifest').get('members')
 need(isinstance(members,list) and len(members)==target.get('member_count') and len(members)<=100000,'MEMBER_MANIFEST_COUNT')
 paths=set(); total=0
 for row in members:
  need(isinstance(row,dict) and {'path','bytes','sha256','mode','uid','gid','mtime_ns'}.issubset(row),'MEMBER_ROW_SHAPE')
  path=safe_rel(row['path']); need(path not in paths,'MEMBER_DUPLICATE'); paths.add(path)
  need(isinstance(row['bytes'],int) and 0<=row['bytes']<=MAX_ARCHIVE and isinstance(row['sha256'],str) and len(row['sha256'])==64,'MEMBER_ROW_IDENTITY')
  need(isinstance(row['mode'],int) and 0<=row['mode']<=0o7777 and all(isinstance(row[k],int) and row[k]>=0 for k in ('uid','gid','mtime_ns')),'MEMBER_ROW_METADATA')
  total+=row['bytes']
 need(total==target.get('logical_bytes') and total<=policy.get('limits',{}).get('logical_bytes_max',0),'MEMBER_LOGICAL_CAP')
 evidence=target.get('upload_evidence_refs'); need(isinstance(evidence,list) and 1<=len(evidence)<=16,'UPLOAD_EVIDENCE_LIST')
 for r in evidence: read_ref(root,r,MAX_JSON)
 return {'target':target,'target_ref':{'path':target_rel,'bytes':len(traw),'sha256':sha(traw)},'member_manifest':parse(mraw,'member-manifest'),'member_manifest_ref':mr,'upload_evidence_refs':evidence}
def validate_review_path(review_rel):
 safe_rel(review_rel); need(review_rel.startswith(REVIEW_PREFIX) and review_rel.endswith('.json'),'ROOT_REVIEW_PATH_PREFIX'); return review_rel
def validate_review(root,review_sha,target_rel,target_sha,review_rel):
 validate_review_path(review_rel)
 policy_path,policy_raw=safe_file(root,POLICY_REL,MAX_JSON); policy=parse(policy_raw,'policy')
 need(policy.get('schema')=='hosted-exact-archive-readback-policy-v3' and policy.get('status')=='CANDIDATE_ROOT_REVIEW_PENDING' and policy.get('campaign_id')=='lambda-granular-v3-capture-r10','POLICY_STATE')
 need(policy.get('repository')=='Harsh23Kashyap/Odyssey' and policy.get('branch')=='codex/lambda-granular-v3-r10' and policy.get('workflow_id')==408424526 and policy.get('workflow_path')==WORKFLOW_REL and policy.get('reader_path')==READER_REL and policy.get('tests_path')==TEST_REL and policy.get('workflow_candidate_path')==WORKFLOW_BODY_REL and policy.get('secret_name')=='HOSTED_EXACT_ARCHIVE_PRESIGNED_GET_URL' and policy.get('target_manifest_prefix')==TARGET_PREFIX and policy.get('root_review_path_prefix')==REVIEW_PREFIX,'POLICY_REPOSITORY_OR_PATHS')
 need(policy.get('registered_workflow_beforeimage_ref')=={'path':BEFOREIMAGE_REL,'bytes':2687,'sha256':BEFOREIMAGE_SHA},'POLICY_BEFOREIMAGE_PIN')
 need(policy.get('pure_verifier_ref')=={'path':VERIFIER_REL,'bytes':21814,'sha256':VERIFIER_SHA},'POLICY_VERIFIER_PIN')
 fixed=policy.get('fixed_scope',{}); need(fixed=={'bucket':BUCKET,'region':REGION,'expected_bucket_owner':ACCOUNT,'campaign_key_prefix':KEY_PREFIX,'presigned_host_suffix':'.s3.us-west-1.amazonaws.com'},'POLICY_SCOPE')
 expected_limits={'get_attempts_max':1,'compressed_bytes_max':MAX_ARCHIVE,'member_manifest_bytes_max':MAX_JSON,'evidence_ref_bytes_max':MAX_JSON,'logical_bytes_max':8*1024*1024*1024,'proof_bytes_max':MAX_PROOF,'stream_chunk_bytes':CHUNK,'socket_timeout_seconds':SOCKET_TIMEOUT,'hard_deadline_seconds':HARD_DEADLINE,'max_url_age_seconds':URL_MAX_AGE,'max_url_expiry_seconds':URL_MAX_EXPIRY,'redirects_followed':False,'local_archive_written':False,'member_extraction_to_disk':False,'aws_credentials_used':False,'head':False,'put':False,'delete':False,'lambda_invocation':False,'query_invoked':False,'reserve_access':False}
 need(policy.get('limits')==expected_limits,'POLICY_LIMITS')
 target=validate_target(root,policy,target_rel,target_sha); review_path,review_raw=safe_file(root,review_rel,MAX_PROOF); need(len(review_sha)==64 and sha(review_raw)==review_sha,'ROOT_REVIEW_SHA')
 review=parse(review_raw,'root-review'); need(review.get('schema')=='hosted-exact-archive-readback-root-review-v3' and review.get('status')=='ROOT_APPROVED_HOSTED_EXACT_ARCHIVE_READBACK_V3','ROOT_REVIEW_STATUS')
 need(review.get('campaign_id')==policy['campaign_id'] and review.get('repository')=='Harsh23Kashyap/Odyssey' and review.get('branch')=='codex/lambda-granular-v3-r10' and review.get('workflow_id')==408424526,'ROOT_REVIEW_REPO')
 need(review.get('policy_ref')=={'path':POLICY_REL,'bytes':len(policy_raw),'sha256':sha(policy_raw)} and review.get('target_manifest_ref')==target['target_ref'] and review.get('target_object')==target['target']['object'] and review.get('member_manifest_ref')==target['member_manifest_ref'] and review.get('upload_evidence_refs')==target['upload_evidence_refs'],'ROOT_REVIEW_TARGET_BINDING')
 need(review.get('get_only_authorized') is True and all(review.get(k) is False for k in ('local_removal','campaign_admission','deployment_authorized','query_invoked','aws_credentials_used','head_authorized','put_authorized','delete_authorized','lambda_invocation','reserve_access')),'ROOT_REVIEW_SCOPE')
 refs=review.get('reviewed_files'); expected={'reader':READER_REL,'tests':TEST_REL,'workflow_candidate':WORKFLOW_BODY_REL,'registered_workflow':WORKFLOW_REL,'registered_workflow_beforeimage':BEFOREIMAGE_REL,'pure_verifier':VERIFIER_REL}
 need(isinstance(refs,dict) and set(refs)==set(expected),'REVIEWED_FILE_SET')
 for role,path in expected.items():
  base=REPO if role=='registered_workflow' else root; ref,raw=refs[role],None; _,raw=read_ref(base,ref,32*MAX_JSON)
  need(ref.get('path')==path,'REVIEWED_FILE_PATH:'+role)
  if role=='registered_workflow':
   _,body=read_ref(root,refs['workflow_candidate'],MAX_PROOF); need(raw==body,'REGISTERED_WORKFLOW_SELFHASH')
  if role=='registered_workflow_beforeimage': need(ref.get('sha256')==BEFOREIMAGE_SHA,'WORKFLOW_BEFOREIMAGE_PIN')
 need(policy.get('pure_verifier_ref')==refs['pure_verifier'],'PURE_VERIFIER_REVIEW_JOIN')
 return policy,target,review,sha(policy_raw)
def validate_runner():
 e=os.environ; need(e.get('GITHUB_EVENT_NAME')=='workflow_dispatch','WORKFLOW_MANUAL_ONLY'); need(e.get('GITHUB_REPOSITORY')=='Harsh23Kashyap/Odyssey','RUN_REPOSITORY'); need(e.get('GITHUB_REF')=='refs/heads/codex/lambda-granular-v3-r10','RUN_BRANCH')
 wf=f"Harsh23Kashyap/Odyssey/{WORKFLOW_REL}@refs/heads/codex/lambda-granular-v3-r10"; need(e.get('GITHUB_WORKFLOW_REF')==wf,'RUN_WORKFLOW_REF'); head=e.get('GITHUB_SHA','')
 need(len(head)==40 and all(c in '0123456789abcdef' for c in head),'RUN_HEAD_SHA'); cp=subprocess.run(['git','-C',str(REPO),'rev-parse','HEAD'],capture_output=True,text=True,timeout=5,check=False); need(cp.returncode==0 and cp.stdout.strip()==head,'CHECKOUT_HEAD_MISMATCH')
 run=e.get('GITHUB_RUN_ID',''); need(run.isdigit(),'RUN_ID'); return {'repository':e['GITHUB_REPOSITORY'],'ref':e['GITHUB_REF'],'workflow_ref':wf,'head_sha':head,'run_id':run,'run_attempt':e.get('GITHUB_RUN_ATTEMPT','1')}
def validate_url(url,target,now=None):
 need(isinstance(url,str) and 0<len(url)<=8192 and '\n' not in url and '\r' not in url,'PRESIGNED_URL_SHAPE')
 try: parts=urllib.parse.urlsplit(url); query=urllib.parse.parse_qs(parts.query,keep_blank_values=True,strict_parsing=True)
 except Exception: raise Refusal('PRESIGNED_URL_PARSE') from None
 host=expected_host(target['object']); key=target['object']['key']; need(parts.scheme=='https' and parts.hostname==host and parts.port is None and not parts.username and not parts.password and not parts.fragment,'PRESIGNED_URL_ORIGIN')
 need(parts.path=='/'+urllib.parse.quote(key,safe='/-._~'),'PRESIGNED_URL_KEY'); need(len(query)<=24 and all(isinstance(v,list) and len(v)==1 for v in query.values()),'PRESIGNED_URL_QUERY')
 def one(k):
  vals=query.get(k); need(isinstance(vals,list) and len(vals)==1 and vals[0]!='','PRESIGNED_URL_FIELD'); return vals[0]
 need(one('response-content-encoding')=='identity' and one('X-Amz-Algorithm')=='AWS4-HMAC-SHA256','PRESIGNED_URL_ALGORITHM_OR_ENCODING')
 cred=one('X-Amz-Credential').split('/'); date=one('X-Amz-Date'); expiry=one('X-Amz-Expires'); signature=one('X-Amz-Signature')
 need(len(cred)==5 and cred[0].startswith('ASIA') and cred[1]==date[:8] and cred[2:]==[REGION,'s3','aws4_request'],'PRESIGNED_URL_CREDENTIAL_SCOPE')
 need(len(date)==16 and date.endswith('Z') and expiry.isdigit() and 1<=int(expiry)<=URL_MAX_EXPIRY and len(signature)==64 and all(c in '0123456789abcdefABCDEF' for c in signature),'PRESIGNED_URL_SIGNATURE_OR_TIME')
 need(one('X-Amz-SignedHeaders')=='host;if-match;x-amz-expected-bucket-owner','PRESIGNED_URL_SIGNED_HEADERS')
 try: issued=dt.datetime.strptime(date,'%Y%m%dT%H%M%SZ').replace(tzinfo=dt.timezone.utc).timestamp()
 except ValueError: raise Refusal('PRESIGNED_URL_DATE') from None
 now=time.time() if now is None else now; age=now-issued; need(-60<=age<=URL_MAX_AGE and now<=issued+int(expiry),'PRESIGNED_URL_STALE_OR_EXPIRED')
 return {'host':host,'region':REGION,'url_age_seconds':int(max(0,age)),'expiry_seconds':int(expiry),'signature_checked_by':'S3_ON_GET'}
def write_json(path,value,exclusive=False):
 raw=canonical(value); need(len(raw)<=MAX_PROOF,'PROOF_SIZE_CAP'); path.parent.mkdir(parents=True,exist_ok=True); tmp=path.with_name(path.name+'.tmp'); fd=os.open(tmp,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
 try:
  with os.fdopen(fd,'wb') as f: f.write(raw); f.flush(); os.fsync(f.fileno())
  if exclusive: need(not path.exists() and not path.is_symlink(),'PROOF_EXISTS')
  os.replace(tmp,path)
 finally:
  try: tmp.unlink()
  except FileNotFoundError: pass
class ProgressReader:
 def __init__(self,body,state,out): self.body=body; self.state=state; self.out=out; self.last=0
 def read(self,size=-1):
  chunk=self.body.read(min(CHUNK,size if size is not None and size>=0 else CHUNK))
  if chunk:
   self.state['bytes_received']+=len(chunk); need(self.state['bytes_received']<=self.state['object']['bytes'],'RESPONSE_OVERSIZE')
   if self.state['bytes_received']-self.last>=PROGRESS_BYTES:
    self.last=self.state['bytes_received']; self.state['last_progress_utc']=dt.datetime.now(dt.timezone.utc).isoformat(); write_json(self.out/'progress.json',self.state)
  return chunk
 def readable(self): return True
 def seekable(self): return False
def verify_response(response,target,member_manifest,verifier,state,out):
 h=response.headers; status=getattr(response,'status',None) or response.getcode(); request_id=h.get('x-amz-request-id'); etag=h.get('ETag'); length=h.get('Content-Length'); encoding=h.get('Content-Encoding')
 state.update({'http_status':status,'request_id':request_id,'response_etag':etag,'response_content_length':int(length) if length and length.isdigit() else None,'response_content_encoding':encoding}); write_json(out/'progress.json',state)
 obj=target['object']; need(status==200 and request_id and etag==obj['etag'] and length==str(obj['bytes']) and encoding in (None,'identity'),'GET_RESPONSE_METADATA')
 summary=verifier.verify_archive_stream(ProgressReader(response,state,out),member_manifest,obj['bytes'],obj['sha256'])
 need(state['bytes_received']==obj['bytes'] and summary['archive_bytes']==obj['bytes'] and summary['archive_sha256']==obj['sha256'] and summary['members_verified']==target['member_count'] and summary['logical_bytes_verified']==target['logical_bytes'],'FULL_BODY_AND_MEMBERS')
 return request_id,status,etag,int(length),summary
def build_request(url,target):
 obj=target['object']; return urllib.request.Request(url,method='GET',headers={'If-Match':obj['etag'],'x-amz-expected-bucket-owner':ACCOUNT,'Accept-Encoding':'identity'})
def open_one(opener,request): return opener.open(request,timeout=SOCKET_TIMEOUT)
def output_dir(value,create):
 root=Path(os.environ.get('RUNNER_TEMP','')).resolve(); need(str(root) not in ('','.'),'RUNNER_TEMP_REQUIRED'); p=Path(value)
 if not p.is_absolute(): p=root/p
 try: p.resolve().relative_to(root)
 except ValueError: raise Refusal('OUTPUT_OUTSIDE_RUNNER_TEMP') from None
 need(not p.is_symlink(),'OUTPUT_SYMLINK')
 if create: p.mkdir(parents=True,exist_ok=True,mode=0o700)
 need(p.is_dir(),'OUTPUT_DIRECTORY'); return p
def preflight(review_sha,target_rel,target_sha,review_rel,out):
 state={'schema':'hosted-exact-archive-v3-preflight-v1','status':'STARTED','campaign_id':'lambda-granular-v3-capture-r10','network_calls':0,'secret_read':False,'archive_written':False,'started_utc':dt.datetime.now(dt.timezone.utc).isoformat()}
 try:
  policy,target,review,policy_sha=validate_review(CAP,review_sha,target_rel,target_sha,review_rel); runner=validate_runner(); load_pure_verifier(CAP,policy)
  state.update({'status':'PREFLIGHT_PASSED','runner':runner,'root_review_sha256':review_sha,'root_review_path':review_rel,'policy_sha256':policy_sha,'target_manifest_ref':target['target_ref'],'object':target['target']['object'],'member_count':target['target']['member_count'],'logical_bytes':target['target']['logical_bytes'],'preflight_utc':dt.datetime.now(dt.timezone.utc).isoformat()})
 except Refusal as e:
  state.update({'status':'PREFLIGHT_REFUSED','failure_code':e.code,'preflight_utc':dt.datetime.now(dt.timezone.utc).isoformat()}); write_json(out/'preflight.json',state); raise
 write_json(out/'preflight.json',state); return state
def execute(review_sha,target_rel,target_sha,review_rel,out):
 pf=preflight(review_sha,target_rel,target_sha,review_rel,out); policy,target,review,policy_sha=validate_review(CAP,review_sha,target_rel,target_sha,review_rel); url=os.environ.get(policy['secret_name'],''); scope=validate_url(url,target['target'])
 verifier=load_pure_verifier(CAP,policy); need(not any((out/n).exists() for n in ('STARTED.json','progress.json','terminal.json','member-audit.json')),'EXECUTION_RECEIPTS_EXIST')
 state={'schema':'hosted-exact-archive-v3-state-v1','status':'STARTED','campaign_id':policy['campaign_id'],'root_review_sha256':review_sha,'root_review_path':review_rel,'policy_sha256':policy_sha,'target_manifest_ref':target['target_ref'],'object':target['target']['object'],'member_manifest_ref':target['member_manifest_ref'],'url_scope':scope,'get_attempts':0,'bytes_received':0,'archive_file_written':False,'member_files_extracted':False,'aws_credentials_used':False,'head_attempts':0,'put_attempts':0,'delete_attempts':0,'lambda_invocations':0,'query_invoked':False,'reserve_access':False,'started_utc':dt.datetime.now(dt.timezone.utc).isoformat(),'started_monotonic_ns':time.monotonic_ns()}
 write_json(out/'STARTED.json',state,exclusive=True); state['get_attempts']=1; state['attempt_started_utc']=dt.datetime.now(dt.timezone.utc).isoformat(); write_json(out/'progress.json',state)
 request=build_request(url,target['target']); opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),urllib.request.HTTPSHandler(context=ssl.create_default_context()),type('NoRedirect',(urllib.request.HTTPRedirectHandler,),{'redirect_request':lambda *_:None})())
 old=signal.signal(signal.SIGALRM,lambda *_: (_ for _ in ()).throw(HardDeadline('HARD_DEADLINE'))); signal.alarm(HARD_DEADLINE); start=time.monotonic(); response=None
 try:
  response=open_one(opener,request); rid,status,etag,length,summary=verify_response(response,target['target'],target['member_manifest'],verifier,state,out)
  member_audit={'schema':'hosted-exact-archive-member-audit-v2','status':'ALL_MEMBERS_VERIFIED_FROM_FULL_GET','campaign_id':policy['campaign_id'],'target_manifest_ref':target['target_ref'],'object':target['target']['object'],'member_count':summary['members_verified'],'logical_bytes':summary['logical_bytes_verified'],'members':summary['members']}; mraw=canonical(member_audit); need(len(mraw)<=MAX_PROOF,'MEMBER_AUDIT_CAP'); write_json(out/'member-audit.json',member_audit,exclusive=True)
  terminal={'schema':'hosted-exact-archive-v3-terminal-v1','status':'FULL_GET_AND_ALL_MEMBERS_SHA256_VERIFIED','campaign_id':policy['campaign_id'],'root_review_sha256':review_sha,'root_review_path':review_rel,'policy_sha256':policy_sha,'target_manifest_ref':target['target_ref'],'object':target['target']['object'],'request_id':rid,'http_status':status,'response_etag':etag,'response_content_length':length,'archive_sha256':summary['archive_sha256'],'member_audit_sha256':sha(mraw),'member_audit_bytes':len(mraw),'members_verified':summary['members_verified'],'logical_bytes_verified':summary['logical_bytes_verified'],'get_attempts':1,'bytes_received':state['bytes_received'],'duration_seconds':round(time.monotonic()-start,3),'archive_file_written':False,'member_files_extracted':False,'aws_credentials_used':False,'head_attempts':0,'put_attempts':0,'delete_attempts':0,'lambda_invocations':0,'query_invoked':False,'reserve_access':False,'completed_utc':dt.datetime.now(dt.timezone.utc).isoformat()}; write_json(out/'terminal.json',terminal,exclusive=True); return terminal
 except urllib.error.HTTPError as e:
  state.update({'status':'FAILED','failure_code':'HTTP_ERROR','http_status':e.code,'request_id':e.headers.get('x-amz-request-id') if e.headers else None,'failed_utc':dt.datetime.now(dt.timezone.utc).isoformat()}); write_json(out/'terminal.json',state,exclusive=True); raise Refusal('HTTP_ERROR',e.code,state['request_id']) from None
 except Refusal as e:
  state.update({'status':'FAILED','failure_code':e.code,'http_status':e.status or state.get('http_status'),'request_id':e.request_id or state.get('request_id'),'failed_utc':dt.datetime.now(dt.timezone.utc).isoformat()}); write_json(out/'terminal.json',state,exclusive=True); raise
 except (OSError,urllib.error.URLError,TimeoutError) as e:
  state.update({'status':'FAILED','failure_code':type(e).__name__,'failed_utc':dt.datetime.now(dt.timezone.utc).isoformat()}); write_json(out/'terminal.json',state,exclusive=True); raise Refusal('NETWORK_FAILURE:'+type(e).__name__) from None
 except Exception as e:
  state.update({'status':'FAILED','failure_code':type(e).__name__,'failed_utc':dt.datetime.now(dt.timezone.utc).isoformat()}); write_json(out/'terminal.json',state,exclusive=True); raise Refusal('VERIFY_FAILURE:'+type(e).__name__) from None
 finally:
  signal.alarm(0); signal.signal(signal.SIGALRM,old)
  if response is not None: response.close()
def main():
 ap=argparse.ArgumentParser(description=__doc__); group=ap.add_mutually_exclusive_group(required=True); group.add_argument('--preflight',action='store_true'); group.add_argument('--execute',action='store_true'); ap.add_argument('--review-sha256',required=True); ap.add_argument('--review-path',required=True); ap.add_argument('--target-manifest',required=True); ap.add_argument('--target-manifest-sha256',required=True); ap.add_argument('--output-dir',required=True); a=ap.parse_args(); out=output_dir(a.output_dir,True)
 try:
  res=preflight(a.review_sha256,a.target_manifest,a.target_manifest_sha256,a.review_path,out) if a.preflight else execute(a.review_sha256,a.target_manifest,a.target_manifest_sha256,a.review_path,out)
  print(json.dumps({'status':res['status'],'target_manifest_sha256':res.get('target_manifest_ref',{}).get('sha256'),'root_review_path':a.review_path,'get_attempts':res.get('get_attempts',0),'archive_written':False},sort_keys=True)); return 0
 except Refusal as e:
  print(json.dumps({'status':'REFUSED_OR_FAILED','code':e.code,'http_status':e.status,'request_id':e.request_id,'archive_written':False},sort_keys=True),file=sys.stderr); return 2
if __name__=='__main__': raise SystemExit(main())
