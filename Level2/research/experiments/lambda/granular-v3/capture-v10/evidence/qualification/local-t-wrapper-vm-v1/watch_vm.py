import sys
sys.dont_write_bytecode=True
import argparse,hashlib,importlib.util,json,os,shutil,signal,subprocess,threading,time
from pathlib import Path
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
FLOOR=32*1024**3
MARGIN=1024**3
INTERVAL=0.1
def need(ok,code):
 if not ok:raise ValueError(code)
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def free():return shutil.disk_usage(ROOT).free
def save(p,v):
 with p.open('x') as f:json.dump(v,f,sort_keys=True,indent=2);f.flush();os.fsync(f.fileno())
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
 p=argparse.ArgumentParser();p.add_argument('--work',type=Path,required=True);p.add_argument('--preparation-sha',required=True);p.add_argument('--apply',action='store_true');a=p.parse_args();work=a.work.absolute();need(work.parent==HERE and not work.is_symlink(),'WORK_SCOPE');manifest=work/'preparation.json';need(sha(manifest)==a.preparation_sha,'PREPARATION_CHANGED');m=json.loads(manifest.read_bytes());need(m['status']=='PREPARED_NOT_LAUNCHED' and m['vm_started'] is False and m['scope']=='SYNTHETIC_LOCAL_OPERATOR_CODEPATH_WITNESS','PREPARATION_SCOPE')
 for rel,h in m['generated_files'].items():
  path=Path(rel);need(not path.is_absolute() and '..' not in path.parts,'GENERATED_SCOPE');q=work
  for part in path.parts:q/=part;need(not q.is_symlink(),'GENERATED_SYMLINK')
  need(sha(q)==h,'GENERATED_CHANGED')
 config=ROOT/'config/campaign.json';need(sha(config)=='68d26e8c6a005fe9054bf40c4bb4b0dccb923c082979c867f2401735563e43da' and json.loads(config.read_bytes())['local_archive_cache']['min_free_bytes']==48*1024**3,'AWS_FLOOR_CHANGED');guardpath=ROOT/'evidence/qualification/memory-probe/full-system-x86-v1/vm_guard.py';need(sha(guardpath)==m['input_pins']['guard'],'GUARD_CHANGED');need(not Path(m['qmp_socket']).exists(),'QMP_ALREADY_LIVE');need(free()>=FLOOR+MARGIN,'HEADROOM');out=work/'floorwatch';need(not out.exists(),'ALREADY_STARTED')
 if not a.apply:print(json.dumps({'status':'PREFLIGHT_NO_VM','aws_calls':0}));return
 spec=importlib.util.spec_from_file_location('pinned_t_guard',guardpath);guard=importlib.util.module_from_spec(spec);spec.loader.exec_module(guard);guard.qmp_socket_path(work.resolve(),(work/'qmp-path.txt').resolve());out.mkdir();save(out/'started.json',{'preparation_sha256':a.preparation_sha,'qmp_socket':m['qmp_socket'],'aws_calls':0});proc=None
 try:
  with (out/'stdout.log').open('xb') as stdout,(out/'stderr.log').open('xb') as stderr:
   proc=subprocess.Popen(['bash',str(work/'launch-through-guard.sh')],cwd=work,stdout=stdout,stderr=stderr,start_new_session=True);result=monitor(proc,m['qmp_socket'],guard)
  result.update(aws_calls=0,guest_pass_inferred=False);save(out/'terminal.json',result);print(json.dumps(result,sort_keys=True));raise SystemExit(0 if result['returncode']==0 and result['status']=='OWNED_GUARD_EXITED_NOT_GUEST_RESULT' else 2)
 except BaseException as error:
  if proc is not None and proc.poll() is None:stop_owned(proc,m['qmp_socket'],guard)
  if not isinstance(error,SystemExit):save(out/'failure.json',{'error_class':type(error).__name__,'aws_calls':0})
  raise
if __name__=='__main__':main()
