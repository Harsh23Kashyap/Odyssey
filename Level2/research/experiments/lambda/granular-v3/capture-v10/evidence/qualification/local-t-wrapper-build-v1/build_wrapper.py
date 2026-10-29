"""Bounded standalone x86 Linux wrapper build, never VM/AWS/production source mutation."""
import sys
sys.dont_write_bytecode=True
import argparse,hashlib,importlib.util,json,os,shutil,signal,subprocess,time
from pathlib import Path
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
RELEASE=ROOT/'evidence/qualification/output-only-deployment-v2/output-digest-windowing-v1/run_release_build.py'
RELEASE_SHA='c22ca9c50f68ac6f82133d0550f4ab5a5de55750c6c21ba375756ac882240d41'
WRAPPER=ROOT/'evidence/qualification/local-t-stream-wrapper-v3/prepared-r1'
PREPARER=WRAPPER.parent/'prepare_wrapper.py'
PREPARER_SHA='90ffebfcffa5ba192e6c30e05cc715fb11fdb2f013bb8d14a570f0bdff408336'
WRAPPER_PINS={'Cargo.toml': '0e924601b3b8f56901579792bd5f65e5ae31a5975482e86f4baaaa7f754aecf5', 'Cargo.lock': '23555099be344cd4da23ce4d33ea0ece8ff7e13bfa720a4c843d320bb6c0b1f3', 'src/main.rs': '4c14f6b9ae673a621c6ea65657b57d86bb815a6a15f1f77e8c60d2c8964ba76d', 'preparation.json': 'c5a0fb1f1900cb7f2f4dc2fb30e4fb77cf12ce5139a3d5805fc598718c8f791b'}
FLOOR=32*1024**3
MARGIN=1024**3
NAME='synthetic-local-t-stream-witness'
def need(ok,code):
 if not ok:raise ValueError(code)
def sha(p):
 h=hashlib.sha256()
 with Path(p).open('rb') as f:
  for b in iter(lambda:f.read(1048576),b''):h.update(b)
 return h.hexdigest()
def load(p,pin,name):
 need(sha(p)==pin,'MODULE_PIN_CHANGED');spec=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
def snapshot():return {str(p.relative_to(WRAPPER)):sha(p) for p in [WRAPPER/'Cargo.toml',WRAPPER/'Cargo.lock',WRAPPER/'src/main.rs',WRAPPER/'preparation.json']}
def stop(proc):
 if proc.poll() is None:
  os.killpg(proc.pid,signal.SIGTERM)
  try:proc.wait(timeout=5)
  except subprocess.TimeoutExpired:os.killpg(proc.pid,signal.SIGKILL);proc.wait(timeout=5)
def watch(proc,free,sleep=time.sleep):
 minimum=free();stopped=False
 try:
  while proc.poll() is None:
   value=free();minimum=min(minimum,value)
   if value<FLOOR+MARGIN:stopped=True;stop(proc);break
   sleep(0.2)
  return proc.wait(),minimum,stopped
 except BaseException:stop(proc);raise

def execute(output):
 need(output.parent==HERE and not output.exists() and not output.is_symlink(),'FRESH_OUTPUT_REQUIRED')
 processes=subprocess.run(['ps','-axo','comm'],capture_output=True,text=True,check=True).stdout.splitlines()
 need(not any(Path(p.strip()).name in ('qemu-system-x86_64','cargo','rustc','cargo-lambda','zig') for p in processes),'VM_OR_COMPILER_LIVE')
 config=ROOT/'config/campaign.json';need(sha(config)=='68d26e8c6a005fe9054bf40c4bb4b0dccb923c082979c867f2401735563e43da' and json.loads(config.read_bytes())['local_archive_cache']['min_free_bytes']==48*1024**3,'AWS_CONFIG_FLOOR_CHANGED')
 release=load(RELEASE,RELEASE_SHA,'pinned_wrapper_release');prep=load(PREPARER,PREPARER_SHA,'pinned_wrapper_preparer');before=snapshot();need(before==WRAPPER_PINS,'PREPARED_WRAPPER_CHANGED');source=release.DEFAULT_CANDIDATE;prep.lock_subset(source/'Cargo.lock',WRAPPER/'Cargo.lock');release.verify_candidate_and_native_receipt();release.verify_freeze();cargo,env,toolchain=release.toolchain()
 need(shutil.disk_usage(ROOT).free>=FLOOR+MARGIN,'LOCAL_BUILD_HEADROOM');need(snapshot()==before,'WRAPPER_CHANGED_BEFORE_BUILD')
 output.mkdir();command=[str(cargo),'lambda','build','--release','--locked','--offline','--x86-64','--manifest-path',str(WRAPPER/'Cargo.toml'),'--bin',NAME,'--lambda-dir',str(output/'lambda'),'--output-format','binary','-j','4']
 plan={'status':'STARTED','command':command,'cwd':str(WRAPPER),'target_dir':env['CARGO_TARGET_DIR'],'wrapper_pins':before,'release_runner_sha256':RELEASE_SHA,'toolchain':toolchain,'local_floor_bytes':FLOOR,'aws_floor_bytes':48*1024**3,'aws_calls':0,'vm_launches':0,'production_source_changed':False}
 def save(name,value):
  with (output/name).open('x') as f:json.dump(value,f,sort_keys=True,indent=2);f.flush();os.fsync(f.fileno())
 save('started.json',plan)
 try:
  with (output/'stdout.log').open('xb') as out,(output/'stderr.log').open('xb') as err:
   proc=subprocess.Popen(command,cwd=WRAPPER,env=env,stdout=out,stderr=err,start_new_session=True);code,minimum,stopped=watch(proc,lambda:shutil.disk_usage(ROOT).free)
  need(snapshot()==before,'WRAPPER_CHANGED_DURING_BUILD');prep.lock_subset(source/'Cargo.lock',WRAPPER/'Cargo.lock');release.verify_candidate_and_native_receipt()
  binary=output/'lambda'/NAME/'bootstrap';binary_info=None
  if binary.is_file():need(release.elf_architecture(binary)=='x86_64','WRAPPER_NOT_X86');binary_info={'path':str(binary),'sha256':sha(binary),'bytes':binary.stat().st_size}
  result={'status':'STOPPED_LOCAL_DISK_FLOOR' if stopped else 'BUILD_EXITED','returncode':code,'minimum_free_bytes':minimum,'binary':binary_info,'aws_calls':0,'vm_launches':0,'witness_executed':False,'qualification_claim':False,'target_reused':True};save('result.json',result);return result
 except BaseException as error:save('failure.json',{'status':'BUILD_FAILED','error_class':type(error).__name__,'message':str(error),'aws_calls':0});raise

def main():
 p=argparse.ArgumentParser();p.add_argument('--output',type=Path,required=True);p.add_argument('--execute',action='store_true');a=p.parse_args()
 if not a.execute:print(json.dumps({'status':'CODE_ONLY_PLAN','root_execute_required':True,'no_build_started':True}));return
 result=execute(a.output.absolute());print(json.dumps(result,sort_keys=True));raise SystemExit(0 if result['returncode']==0 and result['binary'] is not None and result['status']=='BUILD_EXITED' else 2)
if __name__=='__main__':main()
