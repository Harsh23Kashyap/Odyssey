"""Uninstalled candidate diagnostic ONLY. Never qualification or SDK authority."""
import argparse,contextlib,hashlib,importlib.util,json,os,sys
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2]
CANDIDATE='evidence/qualification/worker-role-fixture-pin-projection-candidate-v1/worker_roles.py'
CANDIDATE_SHA='b0637306574b442bee352dfb2eb3931a744e1b36dc74ec118bdb2c2919dc8ec5'
DRIVER_SHA='bb601dd1ee9ec0b006c3e58eefdeedc6f26317b955da4d25530e304bfc9c1e0d'
DRIVER='evidence/qualification/auxiliary-two-manifest-promotion-candidate-v2/promote.py'
CLASSIFIER='evidence/qualification/model-input-binding-generator-candidate-v2/prepare_binding.py'
CLASSIFIER_SHA='49833fc421d24d432edb333dd441af08e14132ee4168ce50149d1a6a0ccfa135'
STATUS='DIAGNOSTIC_UNINSTALLED_CANDIDATE_NOT_QUALIFICATION'
def need(v,c):
 if not v:raise ValueError(c)
def reference(root,name):
 p=Path(name);need(not p.is_absolute()and'..'not in p.parts,'DIAGNOSTIC_REFERENCE_PATH');q=root
 for part in p.parts:q/=part;need(not q.is_symlink(),'DIAGNOSTIC_SYMLINK')
 raw=q.read_bytes();return {'path':name,'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()}
def load(root,name,label):
 s=importlib.util.spec_from_file_location(label,root/name);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
@contextlib.contextmanager
def readonly_barrier():
 classifier_path=ROOT/CLASSIFIER;need(hashlib.sha256(classifier_path.read_bytes()).hexdigest()==CLASSIFIER_SHA,'EXACT_PROTECTED_CLASSIFIER_CHANGED')
 classifier=load(ROOT,CLASSIFIER,'exact_readonly_protected_data_classifier')
 active={'on':True}
 def guard(event,args):
  if not active['on']:return
  if event in ('socket.connect','socket.bind','subprocess.Popen','os.system','os.posix_spawn','os.exec','os.fork','os.forkpty','socket.sendto','socket.sendmsg'):raise RuntimeError('DIAGNOSTIC_NETWORK_PROCESS_DENIED')
  if event in ('os.remove','os.rename','os.mkdir','os.rmdir','os.link','os.symlink','os.chmod','os.truncate','os.utime','os.chown','os.lchown','os.fchown','os.fchmod','os.ftruncate','os.setxattr','os.removexattr','os.chflags','os.chdir'):raise RuntimeError('DIAGNOSTIC_WRITE_DENIED')
  if event=='open':
   path,mode,flags=args;name=os.fsdecode(path)if isinstance(path,(str,bytes,os.PathLike))else''
   if not name:raise RuntimeError('DIAGNOSTIC_UNSCOPED_FD_OPEN_DENIED')
   lexical=Path(name);parts=lexical.parts
   if '..'in parts:raise RuntimeError('DIAGNOSTIC_TRAVERSAL_DENIED')
   absolute=lexical if lexical.is_absolute()else Path.cwd()/lexical
   if classifier.protected_data_path(absolute):raise RuntimeError('DIAGNOSTIC_PROTECTED_DATA_DENIED')
   current=Path(absolute.anchor)
   for part in absolute.parts[1:]:
    current/=part
    if current.is_symlink():raise RuntimeError('DIAGNOSTIC_SYMLINK_ANCESTOR_DENIED')
   if isinstance(mode,str)and any(c in mode for c in 'wax+')or isinstance(flags,int)and flags&(os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC|os.O_APPEND):raise RuntimeError('DIAGNOSTIC_WRITE_DENIED')
 sys.addaudithook(guard)
 try:yield
 finally:active['on']=False
def diagnose(root):
 root=Path(root).resolve();sys.dont_write_bytecode=True;sys.path.insert(0,str(root/'python'))
 references=[reference(root,n)for n in (CANDIDATE,DRIVER,'python/worker_roles.py','python/auxiliary_roles.py','python/output_fixture_contract.py','python/controller.py','python/campaign.py','config/campaign.json','config/workloads.json','config/dataset-manifest.json','evidence/source/freeze.json','evidence/build/manifest.json','evidence/qualification/auxiliary-archived-role-pair-v1/output-role.candidate.json','evidence/qualification/auxiliary-archived-role-pair-v1/auxiliary-t-role.candidate.json')]
 need(references[1]['sha256']==DRIVER_SHA,'EXACT_REAL_DRIVER_REQUIRED')
 need(references[0]['sha256']==CANDIDATE_SHA,'EXACT_UNINSTALLED_CANDIDATE_REQUIRED')
 import worker_roles,controller
 need(Path(worker_roles.__file__).resolve()==root/'python/worker_roles.py','REAL_WORKER_MODULE_ORIGIN')
 candidate=load(root,CANDIDATE,'explicit_uninstalled_projection_candidate');driver=load(root,DRIVER,'real_promotion_driver_diagnostic')
 result={'status':STATUS,'admission':False,'installed_source_changed':False,'sdk_calls':0,'input_refs':references}
 def no_sdk(*a,**k):raise RuntimeError('DIAGNOSTIC_SDK_DENIED')
 try:
  with readonly_barrier(),patch.object(worker_roles,'load_output_role',candidate.load_output_role),patch.object(controller,'session_clients',no_sdk):
   # No fake __file__, namespace rewrite, modified proof, or role publication.
   output,role,identity,bridge,index=driver.load_pair(root)
   result.update(candidate_loader_completed=True,diagnostic_counts={'W':len(output['catalog']),'T':len(role['cells'])},actual_runtime_index_ref=index)
 except Exception as error:result.update(candidate_loader_completed=False,error={'type':type(error).__name__,'message':str(error)})
 result['inputs_unchanged']=all(reference(root,r['path'])==r for r in references);need(result['inputs_unchanged'],'DIAGNOSTIC_INPUT_CHANGED')
 return result
if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',required=True,type=Path);a=p.parse_args();print(json.dumps(diagnose(a.root),sort_keys=True,indent=2))
