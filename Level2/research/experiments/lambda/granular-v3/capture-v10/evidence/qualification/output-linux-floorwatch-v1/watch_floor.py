"""Observe disk headroom while running the existing, unchanged owned VM guard."""
from pathlib import Path
import argparse,hashlib,importlib.util,json,os,shutil,signal,subprocess,threading,time
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
WORK=ROOT/'evidence/qualification/output-linux-functional-v1/guest-run-r1'
MANIFEST_SHA='1eb5a4750228c3f38863b7d2f4a12312a574d51be20249af288e5df2cb342ba1'
REVIEW_SHA='28bcd03f7e91449ca5538243c217a44241af05f88dd2784f46027aff380ae8c1'
GUARD=ROOT/'evidence/qualification/platform-group-allocation-v1/al2023-analysis/pressure-run012-work/tools/vm_guard.py'
GUARD_SHA='f9e90f4c8cdfc035c4a10227dbd26f2a943fd71fe0757a6c403ef351c687d2f7'
FLOOR=48*1024**3
MARGIN=1024**3
INTERVAL=0.1
def need(ok,code):
 if not ok:raise ValueError(code)
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def free():return shutil.disk_usage(WORK).free
def save(p,value):
 with Path(p).open('x')as f:json.dump(value,f,sort_keys=True,indent=2);f.write('\n');f.flush();os.fsync(f.fileno())
def validate():
 need(sha(WORK/'preparation-manifest.json')==MANIFEST_SHA and sha(WORK/'root-generated-review.json')==REVIEW_SHA,'PREPARED_REVIEW_CHANGED')
 m=json.loads((WORK/'preparation-manifest.json').read_bytes());need(m['status']=='PREPARED_NOT_LAUNCHED' and m['qemu_started']is False,'PREPARED_STATUS')
 for rel,row in m['generated_files'].items():
  p=WORK/rel;need(not p.is_symlink()and p.stat().st_size==row['bytes']and sha(p)==row['sha256'],'GENERATED_BYTES_CHANGED:'+rel)
 need(sha(GUARD)==GUARD_SHA,'DEADLINE_GUARD_CHANGED')
 need(not Path(m['qmp_socket']).exists(),'QMP_SOCKET_ALREADY_PRESENT')
 need(not (WORK/'host-guard-output-linux-fixture.json').exists(),'VM_ALREADY_STARTED')
 return m

def stop_owned(proc,qmp,guard):
 result={}
 def attempt():
  try:result['qmp']=guard.qmp_command(qmp,'quit')
  except BaseException as e:result['qmp_error_class']=type(e).__name__
 thread=threading.Thread(target=attempt,daemon=True);thread.start();thread.join(1.0)
 result['qmp_completed_within_one_second']=not thread.is_alive()
 try:proc.wait(timeout=1.0)
 except subprocess.TimeoutExpired:
  # This session/process group was created by this wrapper and contains only
  # its original deadline guard and QEMU child. Never signal a discovered PID.
  result['owned_process_group_killed']=True
  try:os.killpg(proc.pid,signal.SIGKILL)
  except ProcessLookupError:pass
  proc.wait(timeout=5)
 return result

def monitor(proc,qmp,guard,read_free=free,sleep=time.sleep):
 samples=0;minimum=None;stopped=False;termination=None
 try:
  while proc.poll()is None:
   available=read_free();samples+=1;minimum=available if minimum is None else min(minimum,available)
   if available<FLOOR+MARGIN:
    stopped=True;termination=stop_owned(proc,qmp,guard);break
   sleep(INTERVAL)
  code=proc.wait()
 except BaseException:
  if proc.poll()is None:stop_owned(proc,qmp,guard)
  raise
 return {'status':'STOPPED_DISK_HEADROOM'if stopped else'OWNED_GUARD_EXITED_NOT_GUEST_RESULT','returncode':code,'samples':samples,'minimum_observed_free_bytes':minimum,'floor_bytes':FLOOR,'stop_threshold_bytes':FLOOR+MARGIN,'poll_seconds':INTERVAL,'termination':termination,'scope':'Observed shared-filesystem free space; polling and bounded shutdown cannot guarantee zero threshold overshoot or control unrelated writers.'}

def main():
 p=argparse.ArgumentParser();p.add_argument('--script-sha',required=True);p.add_argument('--apply',action='store_true');a=p.parse_args();need(sha(Path(__file__))==a.script_sha,'WATCHER_CHANGED')
 m=validate();available=free();need(available>=FLOOR+MARGIN,'INSUFFICIENT_STARTING_MARGIN')
 out=WORK/'floorwatch-r1';need(not out.exists(),'WATCHER_OUTPUT_EXISTS')
 if not a.apply:print(json.dumps({'status':'PREFLIGHT_NO_VM','free_bytes':available,'threshold_bytes':FLOOR+MARGIN,'vm_started':False}));return 0
 out.mkdir();save(out/'started.json',{'manifest_sha256':MANIFEST_SHA,'root_review_sha256':REVIEW_SHA,'script_sha256':a.script_sha,'free_bytes_before':available,'command':['bash',str(WORK/'launch-through-guard.sh')],'qmp_socket':m['qmp_socket']})
 spec=importlib.util.spec_from_file_location('pinned_original_vm_guard',GUARD);guard=importlib.util.module_from_spec(spec);spec.loader.exec_module(guard)
 proc=None
 try:
  with (out/'stdout.log').open('xb')as stdout,(out/'stderr.log').open('xb')as stderr:
   proc=subprocess.Popen(['bash',str(WORK/'launch-through-guard.sh')],cwd=WORK,stdout=stdout,stderr=stderr,start_new_session=True)
   result=monitor(proc,m['qmp_socket'],guard)
  result.update(vm_guard_pid=proc.pid,lambda_invocations=0,guest_pass_inferred=False)
  save(out/'terminal.json',result);print(json.dumps(result,sort_keys=True));return 0 if result['status']=='OWNED_GUARD_EXITED_NOT_GUEST_RESULT'and result['returncode']==0 else 2
 except BaseException as e:
  if proc is not None and proc.poll()is None:stop_owned(proc,m['qmp_socket'],guard)
  save(out/'failure.json',{'status':'WATCH_FAILED','error_class':type(e).__name__,'guest_pass_inferred':False});raise
if __name__=='__main__':raise SystemExit(main())
