"""Bounded S3-only proof reader, invoked only after an admitted fault slice settles."""
import hashlib,json,pathlib,uuid,time
from fault_contract import need,validate_session_wire
MAX_OBJECT=16*1024*1024
MAX_TOTAL=128*1024*1024

def audit(root,output,s3,binding,analysis,assignments,requests,outcomes,client):
 root=pathlib.Path(root).resolve();output=pathlib.Path(output);need(not output.exists(),'ARCHIVE_PROOF_OUTPUT_EXISTS');output.mkdir(parents=True)
 ds={r['attempt_id']:r for r in analysis if r.get('record_type')=='DISPATCH'};ts={r.get('session_id',r.get('attempt_id')):r for r in analysis if r.get('record_type')=='OUTCOME'}
 need(set(ds)==set(ts)and 1<=len(ds)<=2,'FAULT_ANALYSIS_NOT_EXACTLY_SETTLED')
 total=0;proofs=[];covered=set();deadline=time.monotonic()+120
 for sid,d in ds.items():
  need(str(uuid.UUID(sid))==sid,'SESSION_ID_NOT_UUID')
  t=ts[sid];evidence=root/t['evidence_path'];need(evidence.is_file()and evidence.resolve().is_relative_to(root)and not evidence.is_symlink()and hashlib.sha256(evidence.read_bytes()).hexdigest()==t['evidence_sha256'],'TERMINAL_EVIDENCE_INVALID');e=json.loads(evidence.read_bytes())
  need(t.get('dispatch_sha256')==hashlib.sha256(json.dumps(d,sort_keys=True,separators=(',',':')).encode()+b'\n').hexdigest(),'TERMINAL_DISPATCH_HASH')
  jobs=sorted([x for x in assignments if x.get('session_id')==sid],key=lambda x:x['job_number']);docs={};prefix=binding['session_prefix'].rstrip('/')+'/'+sid
  roles=[('START','START.json'),*[(r,f'{folder}/job-{n:08d}.json')for n in range(len(jobs))for r,folder in((f'job{n}','jobs'),(f'result{n}','results'))],('END','END.json'),('CLOSE','CLOSE.json')]
  for role,suffix in roles:
   need(time.monotonic()<deadline,'FAULT_AUDIT_DEADLINE')
   key=prefix+'/'+suffix;expected=e.get({'START':'start_full_get','END':'end_full_get','CLOSE':'close_full_get'}.get(role,''))or{}
   if role in('START','END','CLOSE'):need(bool(expected.get('sha256'))and type(expected.get('bytes'))is int and expected.get('etag'),'TERMINAL_FULLGET_IDENTITY_MISSING')
   args={'Bucket':binding['bucket'],'Key':key}
   if expected.get('version_id'):args['VersionId']=expected['version_id']
   elif expected.get('etag'):args['IfMatch']=expected['etag']
   response=s3.get_object(**args);body=response['Body'];raw=bytearray()
   try:
    need(type(response.get('ContentLength'))is int and 0<response['ContentLength']<=MAX_OBJECT,'ARCHIVE_OBJECT_CAP')
    while data:=body.read(65536):
     raw.extend(data);total+=len(data);need(time.monotonic()<deadline,'FAULT_AUDIT_DEADLINE');need(len(raw)<=MAX_OBJECT and total<=MAX_TOTAL,'ARCHIVE_BYTE_CAP')
   finally:body.close()
   need(len(raw)==response['ContentLength'],'ARCHIVE_TRUNCATED');h=hashlib.sha256(raw).hexdigest()
   if expected:need(h==expected.get('sha256')and len(raw)==expected.get('bytes')and response.get('ETag')==expected.get('etag')and response.get('VersionId')==expected.get('version_id'),'ARCHIVE_TERMINAL_PROOF_CHANGED')
   path=output/(sid+'-'+role+'.json');path.write_bytes(raw);docs[role]=json.loads(raw);proofs.append({'session_id':sid,'role':role,'key':key,'bucket':binding['bucket'],'path':str(path.relative_to(root)),'bytes':len(raw),'sha256':h,'etag':response.get('ETag'),'version_id':response.get('VersionId'),'verification':'DOWNLOADED_FULL_OBJECT_SHA256'})
  covered|=validate_session_wire(sid,d,t,jobs,docs,binding,requests,outcomes,client)
 need(covered==set(requests),'FAULT_ARCHIVE_QUERY_SET');result={'status':'FAULT_AVAILABLE_EVIDENCE_FULLGET_VERIFIED','query_ids':sorted(covered),'objects':proofs,'bytes':total,'ledger_writes':0,'worker_invocations':0,'lambda_invocations':0};(output/'proof.json').write_text(json.dumps(result,sort_keys=True,indent=2)+'\n');return result
