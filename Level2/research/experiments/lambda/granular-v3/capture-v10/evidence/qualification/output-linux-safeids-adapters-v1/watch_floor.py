"""Observe disk headroom while running the existing, unchanged owned VM guard."""
from pathlib import Path
import sys
sys.dont_write_bytecode=True
import argparse,hashlib,importlib.util,json,os,shutil,signal,subprocess,threading,time
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
WORK=ROOT/'evidence/qualification/output-linux-renewal-safeids-v1/guest-run-r1'
MANIFEST_SHA='7fcede762eda84a2449bd3ac5cc2a113eca047140cb5d7083f4a3ab4163862f5'
REVIEW_SOURCE_SHA='5aba3a989ca1f8a35e38b5bb82b1b1858572e1117b4c7919d850b937481c2180'
GUARD=ROOT/'evidence/qualification/memory-probe/full-system-x86-v1/vm_guard.py'
GUARD_SHA='f9e90f4c8cdfc035c4a10227dbd26f2a943fd71fe0757a6c403ef351c687d2f7'
FLOOR=32*1024**3
MARGIN=1024**3
INTERVAL=0.1
def need(ok,code):
 if not ok:raise ValueError(code)
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def free():return shutil.disk_usage(WORK).free
def save(p,value):
 with Path(p).open('x')as f:json.dump(value,f,sort_keys=True,indent=2);f.write('\n');f.flush();os.fsync(f.fileno())
def validate(review_sha):
 need(isinstance(review_sha,str) and len(review_sha)==64 and all(c in "0123456789abcdef" for c in review_sha),"REVIEW_SHA_REQUIRED")
 config=ROOT/'config/campaign.json'
 need(sha(config)=='68d26e8c6a005fe9054bf40c4bb4b0dccb923c082979c867f2401735563e43da' and json.loads(config.read_bytes())['local_archive_cache']['min_free_bytes']==48*1024**3,'AWS_48_GIB_GUARD_CHANGED')
 need(sha(WORK/'preparation-manifest.json')==MANIFEST_SHA and sha(WORK/'root-generated-review.json')==review_sha,'PREPARED_REVIEW_CHANGED')
 review=json.loads((WORK/'root-generated-review.json').read_bytes());need(review.get('review_source_sha256')==REVIEW_SOURCE_SHA and review.get('preparation_manifest_sha256')==MANIFEST_SHA and review.get('qemu_started')is False,'REVIEW_CONTEXT_CHANGED')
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
 p=argparse.ArgumentParser();p.add_argument('--script-sha',required=True);p.add_argument('--review-sha',required=True);p.add_argument('--apply',action='store_true');a=p.parse_args();need(sha(Path(__file__))==a.script_sha,'WATCHER_CHANGED')
 m=validate(a.review_sha);available=free();need(available>=FLOOR+MARGIN,'INSUFFICIENT_STARTING_MARGIN')
 out=WORK/'floorwatch-r1';need(not out.exists(),'WATCHER_OUTPUT_EXISTS')
 if not a.apply:print(json.dumps({'status':'PREFLIGHT_NO_VM','free_bytes':available,'threshold_bytes':FLOOR+MARGIN,'vm_started':False}));return 0
 out.mkdir();save(out/'started.json',{'manifest_sha256':MANIFEST_SHA,'root_review_sha256':a.review_sha,'script_sha256':a.script_sha,'free_bytes_before':available,'command':['bash',str(WORK/'launch-through-guard.sh')],'qmp_socket':m['qmp_socket']})
 spec=importlib.util.spec_from_file_location('pinned_original_vm_guard',GUARD);guard=importlib.util.module_from_spec(spec);spec.loader.exec_module(guard)
 proc=None
 try:
  with (out/'stdout.log').open('xb')as stdout,(out/'stderr.log').open('xb')as stderr:
   proc=subprocess.Popen(['bash',str(WORK/'launch-through-guard.sh')],cwd=WORK,stdout=stdout,stderr=stderr,start_new_session=True)
   result=monitor(proc,m['qmp_socket'],guard)
  result.update(vm_guard_pid=proc.pid,lambda_invocations=0,guest_pass_inferred=False,policy_scope='LOCAL_VM_ONLY',aws_pre_dispatch_floor_unchanged=48*1024**3)
  save(out/'terminal.json',result);print(json.dumps(result,sort_keys=True));return 0 if result['status']=='OWNED_GUARD_EXITED_NOT_GUEST_RESULT'and result['returncode']==0 else 2
 except BaseException as e:
  if proc is not None and proc.poll()is None:stop_owned(proc,m['qmp_socket'],guard)
  save(out/'failure.json',{'status':'WATCH_FAILED','error_class':type(e).__name__,'guest_pass_inferred':False});raise
if __name__=='__main__':raise SystemExit(main())
