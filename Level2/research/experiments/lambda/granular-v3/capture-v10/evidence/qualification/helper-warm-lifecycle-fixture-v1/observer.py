"""Bounded local process evidence; no launch, network or mutation API."""
import hashlib,json,os,threading,time
from pathlib import Path
class Observer:
 def __init__(self,output,proc=Path('/proc'),maximum=512):
  self.output=Path(output);self.proc=Path(proc);self.maximum=maximum;self.count=0;self.pid=None;self.identity=None;self.lock=threading.Lock();self.seen=set()
 def bind(self,pid):
  self.pid=int(pid);self.identity=self._identity();self.snapshot('HELPER_PROCESS_STARTED','startup')
 def _identity(self):
  raw=(self.proc/str(self.pid)/'stat').read_text();return raw.rsplit(')',1)[1].split()[19]
 def snapshot(self,phase,request):
  with self.lock:
   if self.count>=self.maximum:raise RuntimeError('OBSERVER_CHECKPOINT_BOUND')
   if self._identity()!=self.identity:raise RuntimeError('HELPER_PID_REUSED')
   base=self.proc/str(self.pid);status=(base/'status').read_bytes();maps=(base/'maps').read_bytes();tasks=sorted(int(p.name)for p in (base/'task').iterdir()if p.name.isdigit())
   if len(status)>65536 or len(maps)>262144 or len(tasks)>128:raise RuntimeError('PROC_EVIDENCE_BOUND')
   if self._identity()!=self.identity:raise RuntimeError('HELPER_PID_REUSED')
   stem=f'{self.count:04d}';self.count+=1
   for name,raw in [('status',status),('maps',maps)]:
    with (self.output/(stem+'.'+name)).open('xb')as stream:stream.write(raw);stream.flush();os.fsync(stream.fileno())
   row={'checkpoint':stem,'phase':phase,'request_id':request,'pid':self.pid,'start_ticks':self.identity,'monotonic_ns':time.monotonic_ns(),'task_ids':tasks,'status_sha256':hashlib.sha256(status).hexdigest(),'maps_sha256':hashlib.sha256(maps).hexdigest(),'ready_witness_is_exact_begin_timestamp':False}
   with (self.output/'checkpoints.jsonl').open('a')as stream:stream.write(json.dumps(row,sort_keys=True)+'\n');stream.flush();os.fsync(stream.fileno())
 def trace_put(self,request):
  with self.lock:
   if request in self.seen:return
   self.seen.add(request)
  self.snapshot('FIRST_GTRACE_PUT_READY_WITNESS_LATE',request)
