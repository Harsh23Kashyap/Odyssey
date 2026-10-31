"""Exact one-attempt local recovery proposal; no SDK. Execute requires root review."""
import argparse,contextlib,hashlib,json,os,sys
from pathlib import Path
H=Path(__file__).resolve().parent;ROOT=H.parents[2]
ATTEMPT='3af82a01-85e5-4f77-bb33-972a9ce63214';CELL='Q6-sf2-m6144-n1'
def need(ok,msg):
 if not ok:raise ValueError(msg)
def encoded(x):return (json.dumps(x,sort_keys=True,separators=(',',':'))+'\n').encode()
def sha(b):return hashlib.sha256(b).hexdigest()
def safe(root,name):
 p=Path(name);need(not p.is_absolute()and '..'not in p.parts,'PATH');p=root/p
 for a in [p,*p.parents]:
  if a==root.parent:break
  need(not a.is_symlink(),'SYMLINK')
 need(p.resolve().is_relative_to(root.resolve()),'PATH');return p
def checkref(root,ref):
 p=Path(ref['path']);p=safe(root,ref['path'])if not p.is_absolute()else p
 if p.is_absolute():
  for a in [p,*p.parents]:need(not a.is_symlink(),'SOURCE_SYMLINK')
 b=p.read_bytes();need(len(b)==ref['bytes']and sha(b)==ref['sha256'],'REF_CHANGED');return b
def create(p,b):
 p.parent.mkdir(parents=True,exist_ok=True)
 with p.open('xb')as f:f.write(b);f.flush();os.fsync(f.fileno())
 fd=os.open(p.parent,os.O_RDONLY);os.fsync(fd);os.close(fd)
def namespace(root,name):
 base=safe(root,name);need(base.is_dir(),'ATTEMPT_DIRECTORY_MISSING');result=[]
 for p in sorted(base.rglob('*')):
  need(not p.is_symlink(),'ATTEMPT_NAMESPACE_SYMLINK');st=p.lstat();relative=str(p.relative_to(base));need(len(result)<256,'ATTEMPT_NAMESPACE_BOUND');need(p.is_dir()or p.is_file(),'ATTEMPT_NAMESPACE_TYPE')
  row=dict(path=relative,type='directory'if p.is_dir()else 'file',mode=st.st_mode,size=st.st_size,mtime_ns=st.st_mtime_ns,inode=st.st_ino)
  if p.is_file():
   need(st.st_size<=1024*1024,'ATTEMPT_FILE_BOUND')
   # Ordinary timing completion marker: metadata only, never open its body.
   if p.name!='sealed.json':row['sha256']=sha(p.read_bytes())
  result.append(row)
 return result
def derive(root,subject,raw):
 need(subject['attempt_id']==ATTEMPT and subject['cell_id']==CELL,'EXACT_ATTEMPT')
 for ref in subject['refs']:checkref(root,ref)
 need(len(raw)==subject['ledger_ref']['bytes']and sha(raw)==subject['ledger_ref']['sha256'],'EXPECTED_LEDGER_PREFIX_CHANGED')
 need(raw.endswith(b'\n'),'TORN_LEDGER');rows=[json.loads(x)for x in raw.splitlines()];ds=[x for x in rows if x.get('record_type')=='DISPATCH'and x.get('attempt_id')==ATTEMPT];need(len(ds)==1,'DISPATCH_UNIQUE');d=ds[0]
 need(d['cell_id']==CELL and d['block']=='calibration','IDENTITY');need(not any(x.get('record_type')in('OUTCOME','RESOLUTION')and x.get('attempt_id')==ATTEMPT for x in rows),'NOT_PENDING')
 need(str(Path(d['request_path']).parent)==subject['attempt_directory'],'ATTEMPT_NAMESPACE_JOIN');need(namespace(root,subject['attempt_directory'])==subject['attempt_namespace'],'CONTRADICTORY_OR_CHANGED_ATTEMPT_NAMESPACE');req=safe(root,d['request_path']).read_bytes();need(sha(req)==d['request_sha256']==subject['request_sha256'],'REQUEST_CHANGED');request=json.loads(req);need(all(request[k]==v for k,v in dict(attempt_id=ATTEMPT,cell_id=CELL,block='calibration').items()),'REQUEST_IDENTITY')
 trace=checkref(root,subject['trace_ref']).decode();need(all(x in trace for x in ['endpoint.py", line 198','request = self.create_request(request_dict, operation_model)','credentials.py", line 2643','raise LoginRefreshRequired() from e','controller.py", line 2303','CreateOAuth2Token operation: The refresh token has expired.']),'EXACT_TRACE_REQUIRED')
 error=json.loads(checkref(root,subject['error_ref']));need(error.get('attempt_id')==ATTEMPT and error.get('type')=='LoginRefreshRequired'and error.get('pending')is True,'ERROR_JOIN')
 return dict(record_type='RESOLUTION',block='calibration',cell_id=CELL,attempt_id=ATTEMPT,cohort='excluded',outcome='PROVEN_NONEXECUTION_BEFORE_SEND',qualification={'benchmark_eligible':False},attempt_cap_refunded=False,provenance={'subject_sha256':sha(encoded(subject)),'trace_ref':subject['trace_ref'],'error_ref':subject['error_ref'],'source_refs':subject['refs'],'request_sha256':d['request_sha256'],'original_record_hashes':[sha(encoded(x))for x in rows],'scope':'Exact first-create_request credential signing failure; not a remote Lambda rejection; no timing observation.'})
@contextlib.contextmanager
def barriers():
 active=[True]
 def audit(event,args):
  if not active[0]:return
  if event in ('socket.connect','socket.getaddrinfo','subprocess.Popen','os.system'):raise RuntimeError('RECOVERY_EXTERNAL_BOUNDARY_FORBIDDEN')
  if event=='open'and isinstance(args[0],(str,bytes,os.PathLike)):
   p=Path(os.fsdecode(args[0]));parts=p.parts
   need(not any(x in ('sealed-reserve','sealed-confirmation')for x in parts)and not(parts[-2:]in (('raw','reserve.jsonl'),('raw','confirmation.jsonl'))),'RECOVERY_PROTECTED_CONTENT_FORBIDDEN')
 sys.addaudithook(audit)
 try:yield
 finally:active[0]=False
def transact(root,subject,review,directory,lock):
 root=Path(root).resolve();directory=safe(root,directory)
 need(review.get('status')=='ROOT_APPROVED_EXACT_LOCAL_PRESEND_RESOLUTION'and review.get('subject_sha256')==sha(encoded(subject))and review.get('tool_sha256')==sha(Path(__file__).read_bytes()),'EXACT_ROOT_REVIEW_REQUIRED')
 with barriers(),lock(root):
  need(not(directory/'terminal.json').exists(),'TERMINAL_TRANSACTION');ledger=safe(root,subject['ledger_ref']['path']);raw=ledger.read_bytes()
  if(directory/'intent.json').exists():
   intent=json.loads((directory/'intent.json').read_bytes());need(intent['subject_sha256']==sha(encoded(subject))and intent['review']==review,'INTENT_CHANGED');line=encoded(intent['resolution']);prefix_size=subject['ledger_ref']['bytes'];prefix=raw[:prefix_size];row=derive(root,subject,prefix);need(row==intent['resolution'],'INTENT_RESOLUTION_CHANGED');need(raw in(prefix,prefix+line),'FOREIGN_LEDGER_SUFFIX')
  else:
   row=derive(root,subject,raw);line=encoded(row);prefix=raw;intent=dict(subject_sha256=sha(encoded(subject)),review=review,resolution=row);create(directory/'intent.json',encoded(intent))
  # Recheck every evidence byte after durable intent, immediately before append.
  need(derive(root,subject,prefix)==row,'EVIDENCE_CHANGED');current=ledger.read_bytes();need(current in(prefix,prefix+line),'LEDGER_CHANGED')
  if current==prefix:
   with ledger.open('ab')as f:f.write(line);f.flush();os.fsync(f.fileno())
  need(ledger.read_bytes()==prefix+line,'APPEND_VERIFY_FAILED');terminal=dict(status='EXACT_LOCAL_PRESEND_RESOLUTION_APPENDED_NO_REFUND',attempt_id=ATTEMPT,ledger_sha256=sha(prefix+line),resolution_sha256=sha(line),subject_sha256=sha(encoded(subject)));create(directory/'terminal.json',encoded(terminal));return terminal
if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--execute-root-reviewed',action='store_true');p.add_argument('--review');a=p.parse_args();need(a.execute_root_reviewed and a.review,'ROOT_EXECUTION_ONLY');subject=json.loads((H/'subject.json').read_bytes());review=json.loads(safe(ROOT,a.review).read_bytes());sys.path.insert(0,str(ROOT/'python'));from actions import campaign_lock
 print(json.dumps(transact(ROOT,subject,review,'evidence/qualification/credential-presend-recovery-actual-v2',campaign_lock),sort_keys=True))
