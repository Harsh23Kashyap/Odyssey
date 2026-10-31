"""Exact root-reviewed local pre-send resolution verification; no SDK or cache authority."""
import hashlib,json
from pathlib import Path
SUBJECT_PATH='evidence/qualification/credential-presend-recovery-candidate-v2/subject.json'
SUBJECT_SHA='8ee80a4f1420ba1265df11d9ae1586f17b0711fcca67a43745c1d2181673168e'
TOOL_SHA='7974ad0715d07f4174eac89f3db89613f8e3695ff62603374801582ee2929f8a'
OFFLINE={'/Users/harshkashyap/.cache/uv/archive-v0/u_W64Ema_C3F3Rvz/lib/python3.14/site-packages/botocore/endpoint.py': {'bytes': 17469, 'path': 'evidence/qualification/typed-presend-consumer-candidate-v1/archived-sdk/0ce924a118e3ad98a2c71293541508efc1b3e0f84fb1b80272394829ba656262', 'sha256': '0ce924a118e3ad98a2c71293541508efc1b3e0f84fb1b80272394829ba656262'}, '/Users/harshkashyap/.cache/uv/archive-v0/u_W64Ema_C3F3Rvz/lib/python3.14/site-packages/botocore/signers.py': {'bytes': 34984, 'path': 'evidence/qualification/typed-presend-consumer-candidate-v1/archived-sdk/3340dfd41a217eea8a8418eabeab1a00c68a21057b75c3b094c0fc33d2e1f17e', 'sha256': '3340dfd41a217eea8a8418eabeab1a00c68a21057b75c3b094c0fc33d2e1f17e'}, '/Users/harshkashyap/.cache/uv/archive-v0/u_W64Ema_C3F3Rvz/lib/python3.14/site-packages/botocore/credentials.py': {'bytes': 101908, 'path': 'evidence/qualification/typed-presend-consumer-candidate-v1/archived-sdk/38f95561c553c7e76d9da6d23d30a779dcfb0403a254cb98562e92e12cc0b0e8', 'sha256': '38f95561c553c7e76d9da6d23d30a779dcfb0403a254cb98562e92e12cc0b0e8'}, '/Users/harshkashyap/.cache/uv/archive-v0/u_W64Ema_C3F3Rvz/lib/python3.14/site-packages/botocore/client.py': {'bytes': 54779, 'path': 'evidence/qualification/typed-presend-consumer-candidate-v1/archived-sdk/0e7b790ccb6aa2ca34803c6878aaead7db9108eee4e3fba0aa66008b647967f9', 'sha256': '0e7b790ccb6aa2ca34803c6878aaead7db9108eee4e3fba0aa66008b647967f9'}, '/Users/harshkashyap/.cache/uv/archive-v0/u_W64Ema_C3F3Rvz/lib/python3.14/site-packages/botocore-1.43.103.dist-info/METADATA': {'bytes': 5570, 'path': 'evidence/qualification/typed-presend-consumer-candidate-v1/archived-sdk/ce0b1a834589d6d8a9860b3d299bc34f6538cfd63cd641abd56ac9e35805de57', 'sha256': 'ce0b1a834589d6d8a9860b3d299bc34f6538cfd63cd641abd56ac9e35805de57'}}
def need(ok,msg):
 if not ok:raise ValueError(msg)
def encoded(x):return (json.dumps(x,sort_keys=True,separators=(',',':'))+'\n').encode()
def sha(b):return hashlib.sha256(b).hexdigest()
def safe(root,name):
 p=Path(name);need(not p.is_absolute()and '..'not in p.parts,'PRESEND_PATH');p=root/p
 for a in [p,*p.parents]:
  if a==root.parent:break
  need(not a.is_symlink(),'PRESEND_SYMLINK')
 return p
def checked(root,ref):
 mapped=OFFLINE.get(ref['path'],ref);need(mapped['sha256']==ref['sha256']and mapped['bytes']==ref['bytes'],'PRESEND_MAP');b=safe(root,mapped['path']).read_bytes();need(len(b)==ref['bytes']and sha(b)==ref['sha256'],'PRESEND_REF_CHANGED');return b
def validate(root,row,dispatch=None):
 root=Path(root).resolve();need(row.get('record_type')=='RESOLUTION'and row.get('outcome')=='PROVEN_NONEXECUTION_BEFORE_SEND','PRESEND_TYPE');need(row.get('attempt_cap_refunded')is False and row.get('cohort')=='excluded'and row.get('qualification')=={'benchmark_eligible':False}and 'observation'not in row and not any(k in row for k in ('stages_ns','timing_values','duration_ns')),'PRESEND_NO_TIMING_OR_REFUND')
 subject=json.loads(safe(root,SUBJECT_PATH).read_bytes());need(sha(encoded(subject))==SUBJECT_SHA,'PRESEND_SUBJECT_CHANGED')
 for ref in subject['refs']:checked(root,ref)
 need(sha(safe(root,'evidence/qualification/credential-presend-recovery-candidate-v2/recover.py').read_bytes())==TOOL_SHA,'PRESEND_TOOL_CHANGED')
 base=safe(root,subject['attempt_directory']);actual=sorted(str(x.relative_to(base))for x in base.rglob('*'));need(actual==sorted(x['path']for x in subject['attempt_namespace']),'PRESEND_CONTRADICTORY_NAMESPACE')
 for item in subject['attempt_namespace']:
  f=safe(root,subject['attempt_directory']+'/'+item['path']);st=f.lstat();need(('directory'if f.is_dir()else 'file')==item['type']and st.st_mode==item['mode'],'PRESEND_NAMESPACE_TYPE')
  if item['type']=='file':
   need(st.st_size==item['size'],'PRESEND_NAMESPACE_SIZE')
   if 'sha256'in item:need(sha(f.read_bytes())==item['sha256'],'PRESEND_NAMESPACE_BYTES')
 ledger=safe(root,subject['ledger_ref']['path']).read_bytes();n=subject['ledger_ref']['bytes'];prefix=ledger[:n];need(len(prefix)==n and sha(prefix)==subject['ledger_ref']['sha256'],'PRESEND_PREFIX');records=[json.loads(x)for x in prefix.splitlines()];ds=[x for x in records if x.get('record_type')=='DISPATCH'and x.get('attempt_id')==subject['attempt_id']];need(len(ds)==1,'PRESEND_DISPATCH_UNIQUE');d=ds[0];need(dispatch is None or dispatch==d,'PRESEND_DISPATCH_CHANGED');need(not any(x.get('record_type')in ('OUTCOME','RESOLUTION')and x.get('attempt_id')==d['attempt_id']for x in records),'PRESEND_PREFIX_NOT_PENDING')
 need(all(row.get(k)==d[k]==subject[k]for k in ('attempt_id','cell_id'))and row.get('block')==d['block']=='calibration','PRESEND_IDENTITY');req=safe(root,d['request_path']).read_bytes();need(sha(req)==d['request_sha256']==subject['request_sha256'],'PRESEND_REQUEST');request=json.loads(req);need(all(request[k]==d[k]for k in ('attempt_id','cell_id','block')),'PRESEND_REQUEST_IDENTITY')
 tx=safe(root,'evidence/qualification/credential-presend-recovery-actual-v2');intent=json.loads((tx/'intent.json').read_bytes());terminal=json.loads((tx/'terminal.json').read_bytes());review=intent['review'];need(review.get('status')=='ROOT_APPROVED_EXACT_LOCAL_PRESEND_RESOLUTION'and review.get('subject_sha256')==SUBJECT_SHA and review.get('tool_sha256')==TOOL_SHA and intent.get('subject_sha256')==SUBJECT_SHA and intent.get('resolution')==row,'PRESEND_ROOT_REVIEW_OR_INTENT');need(terminal.get('status')=='EXACT_LOCAL_PRESEND_RESOLUTION_APPENDED_NO_REFUND'and terminal.get('subject_sha256')==SUBJECT_SHA and terminal.get('attempt_id')==d['attempt_id']and terminal.get('resolution_sha256')==sha(encoded(row))and terminal.get('ledger_sha256')==sha(prefix+encoded(row)),'PRESEND_TERMINAL')
 need(ledger.startswith(prefix+encoded(row)),'PRESEND_RESOLUTION_APPEND');allrows=[json.loads(x)for x in ledger.splitlines()];need(sum(x.get('record_type')in ('RESOLUTION','OUTCOME')and x.get('attempt_id')==d['attempt_id']for x in allrows)==1,'PRESEND_TERMINAL_UNIQUE');p=row['provenance'];need(p.get('subject_sha256')==SUBJECT_SHA and p.get('source_refs')==subject['refs']and p.get('trace_ref')==subject['trace_ref']and p.get('error_ref')==subject['error_ref']and p.get('request_sha256')==d['request_sha256']and p.get('original_record_hashes')==[sha(encoded(x))for x in records],'PRESEND_PROVENANCE')
 return {'kind':'PROVEN_NONEXECUTION_BEFORE_SEND','origin':'LOCAL_CREDENTIAL_PROVIDER','lambda_http_response_observed':False,'attempt_charged':True,'subject_sha256':SUBJECT_SHA}
