"""Prototype: parallel digest leaves only, deterministic original-order failures."""
import ast,hashlib,threading
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import pinned_sequential
HERE=Path(__file__).resolve().parent
SEQUENTIAL_SHA='7920d227f7300d46622864529a6229b32c38519951b77e082404608845e8ae5e'
LOOP="""for row in record['artifacts']:
        for key in ('path', 'archived_path'):
            path = contained(root, row[key])
            if path.stat().st_size != row['bytes'] or digest(path) != row['sha256']:
                raise ValueError('FROZEN_SOURCE_CHANGED: ' + row[key])"""
def need(v,c):
 if not v:raise ValueError(c)
def require_control_thread():
 need(threading.current_thread() is threading.main_thread(),'SERIAL_MAIN_CONTROL_THREAD_REQUIRED')
def digest_loop(root,record,contained,digest,workers=4,window=8,stats=None):
 require_control_thread()
 need(type(workers)is int and 1<=workers<=4 and type(window)is int and workers<=window<=8,'PARALLEL_WORK_BOUNDS')
 # A new queue/pool is created every call; no result is retained or reused.
 main_thread=threading.get_ident();pending=deque();first_error=None;lock=threading.Lock();active=0
 measured={'workers':workers,'window':window,'submitted':0,'consumed':0,'precheck_failures':0,'digest_failures':0,'peak_pending':0,'peak_active_digest':0,'failure_samples':[],'cache_used':False}
 def job(path):
  nonlocal active
  # Pure pinned digest: no inventory/containment/policy/generation call in a worker.
  with lock:active+=1;measured['peak_active_digest']=max(measured['peak_active_digest'],active)
  try:return digest(path)
  finally:
   with lock:active-=1
 def consume():
  nonlocal first_error
  index,label,row,future,error=pending.popleft()
  if future is not None:
   try:
    actual=future.result()
    if actual!=row['sha256']:error=ValueError('FROZEN_SOURCE_CHANGED: '+label)
   except BaseException as e:error=e
   measured['consumed']+=1
   if error is not None:measured['digest_failures']+=1
  if error is not None:
   if first_error is None:first_error=error
   if len(measured['failure_samples'])<8:measured['failure_samples'].append({'index':index,'path':label,'error_class':type(error).__name__})
 with ThreadPoolExecutor(max_workers=workers,thread_name_prefix='source-digest-only')as pool:
  index=0
  for row in record['artifacts']:
   for key in ('path','archived_path'):
    need(threading.get_ident()==main_thread,'CONTROL_THREAD_CHANGED');label='<invalid-record>';future=None;error=None
    try:
     label=row[key];path=contained(root,label)
     if path.stat().st_size!=row['bytes']:raise ValueError('FROZEN_SOURCE_CHANGED: '+label)
     future=pool.submit(job,path);measured['submitted']+=1
    except BaseException as e:error=e;measured['precheck_failures']+=1
    pending.append((index,label,row,future,error));index+=1;measured['peak_pending']=max(measured['peak_pending'],len(pending))
    if len(pending)>=window:consume()
  while pending:consume()
 measured['active_digest_at_exit']=active
 if stats is not None:stats.clear();stats.update(measured)
 if first_error is not None:raise first_error

def build_verifier(root,archive,campaign,actions,workers=4,window=None,stats=None):
 require_control_thread()
 need(not(HERE/'pinned_sequential.py').is_symlink() and Path(pinned_sequential.__file__).resolve()==HERE/'pinned_sequential.py' and hashlib.sha256((HERE/'pinned_sequential.py').read_bytes()).hexdigest()==SEQUENTIAL_SHA,'PINNED_SEQUENTIAL_HELPER_CHANGED')
 window=workers*2 if window is None else window
 need(type(workers)is int and 1<=workers<=4 and type(window)is int and workers<=window<=8,'PARALLEL_WORK_BOUNDS')
 sequential=pinned_sequential.build_verifier(root,archive,campaign,actions)
 # The hardened constructor above attests live objects against compiled pinned bytes.
 raw=(Path(root)/'python/archive.py').read_bytes();need(hashlib.sha256(raw).hexdigest()==pinned_sequential.PINS['archive'],'ARCHIVE_SOURCE_CHANGED_AFTER_ATTESTATION');text=raw.decode();node=next(n for n in ast.parse(text).body if isinstance(n,ast.FunctionDef)and n.name=='verify_sources');source=ast.get_source_segment(text,node)+'\n'
 need(source.count(LOOP)==1 and source.count('from campaign import source_identity')==1,'PARALLEL_LOOP_SEAM_CHANGED')
 need(source.count('root = Path(root).resolve()')==1,'CONTROL_ENTRY_SEAM_CHANGED')
 source=source.replace('root = Path(root).resolve()','_require_control_thread()\n    root = Path(root).resolve()',1)
 source=source.replace('from campaign import source_identity','source_identity = _approval_identity',1).replace(LOOP,'_digest_loop(root, record, contained, digest, _workers, _window, _stats)',1)
 namespace=dict(sequential.__globals__);namespace.update(_require_control_thread=require_control_thread,_digest_loop=digest_loop,_workers=workers,_window=window,_stats=stats)
 exec(compile(source,'<pinned-parallel-digest-verifier>','exec'),namespace)
 return namespace['verify_sources']
