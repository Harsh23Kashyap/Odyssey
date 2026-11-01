"""Tiny fixture source checks; no real body/SDK/native preservation guard calls."""
import contextlib,copy,hashlib,importlib.util,json,sys,tempfile,types,unittest,uuid
from pathlib import Path
from unittest.mock import patch
H=Path(__file__).resolve().parent;R=H.parents[2]
def load(name,path):
 s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
m=load('new_in_region_bridge',H/'reclaim.py');op=load('operator_for_bridge_tests',R/m.OPERATOR/'operator.py');p=load('preserve_for_bridge_tests',R/'evidence/qualification/vm-three-body-lossless-candidate-v3/preserve.py')
def put(root,name,v):
 q=root/name;q.parent.mkdir(parents=True,exist_ok=True);q.write_bytes(op.enc(v));return op.ref(root,q)
class Action(unittest.TestCase):
 def test_genuine_format_outputref_and_failed_echo_tamper(self):
  for attack in ('none','failed','echo','stdout'):
   with self.subTest(attack=attack),tempfile.TemporaryDirectory()as t:
    root=Path(t).resolve();d='evidence/actions/'+'a'*32;settlement=put(root,'output/receipt.json',{'fixture':True});argv=['uv','run','--','python','-B',m.OPERATOR+'/operator.py','invoke-once','--subject-ref','refs/subject.json','--deployment-ref','refs/deploy.json','--readback-ref','refs/readback.json','--review-ref','refs/review.json','--output','output'];out=put(root,d+'/command.stdout.log',settlement);err=put(root,d+'/command.stderr.log',{})
    if attack=='echo':argv[3]='echo'
    action={'schema_version':3,'operation':'engineering-command','status':'FAILED'if attack=='failed'else'SUCCEEDED','exit_code':0,'action_id':'a'*32,'argv':argv};tr=put(root,d+'/terminal.json',action);put(root,d+'/started.json',{'action_id':'a'*32,'argv':argv});put(root,d+'/command-started.json',{'argv':argv});put(root,d+'/command-exit.json',{'argv':argv,'exit_code':0,'stdout_sha256':out['sha256'],'stderr_sha256':err['sha256']})
    if attack=='stdout':put(root,d+'/command.stdout.log',{})
    if attack=='none':m.action(root,op,tr,settlement,'invoke-once')
    else:
     with self.assertRaises(ValueError):m.action(root,op,tr,settlement,'invoke-once')
class Remote(unittest.TestCase):
 def fixture(self,root):
  manifest={'plans':[{'plan_id':x,'logical_bytes':10+i,'sha256':str(i)*64,'ranges':[{}],'zero_gaps':[]}for i,x in enumerate(('cap-failed-prefix','get-failed-prefix','failed-range-sparse-image'))]};mr=put(root,'metadata/restore.json',manifest);cfg={'archive':{'bytes':9,'sha256':'a'*64,'etag':'"fixed"'},'index':{'bytes':2,'sha256':'b'*64},'restore_manifest_ref':{'sha256':mr['sha256']}};planref=put(root,'metadata/plan.json',{'files':[{'stat':{'bytes':i}}for i in (1,2,3)]});subject={'job_id':'j','config_sha256':'c'*64,'package_sha256':'d'*64,'config':cfg,'original_plan_ref':planref};head={'VersionId':None,'ContentLength':9,'ETag':'"fixed"','Metadata':{'sha256':'a'*64}};virtual={'count':3,'manifest_sha256':mr['sha256'],'plans':[{'plan_id':x['plan_id'],'logical_bytes':x['logical_bytes'],'sha256':x['sha256'],'range_count':1,'zero_gap_count':0,'recreated_file_written':False}for x in manifest['plans']],'total_logical_bytes_verified':sum(x['logical_bytes']for x in manifest['plans'])};proof={'schema_version':1,'status':'REMOTE_IN_REGION_FULL_GET_SHA_AND_TAR_RESTORE_PROOF_NOT_UNLINK','job_id':'j','config_sha256':'c'*64,'archive':cfg['archive'],'index_ref':cfg['index'],'restore_manifest_ref':cfg['restore_manifest_ref'],'identity':{'qualified_function_arn':'qualified:1','function_version':'1','package_sha256':'d'*64,'memory_mb':1024,'architecture':'x86_64','python_version':'3.13.14','runtime':'AWS_Lambda_python3.13'},'full_get':{'bytes':9,'sha256':'a'*64,'single_full_get':True,'all_bytes_drained':True,'automatic_retries':0,'content_length':9,'etag':'"fixed"','http_status':200,'request_id':'req','version_id':None},'before_head_identity':head,'after_head_identity':head,'decode':{'decoded_original_count':3,'decoded_original_bytes':6,'exact_index_members_modes_sizes_sha':True,'gzip_fully_drained_eof':True,'filesystem_extraction':False},'virtual_restoration':virtual,'query_invocations':0,'unlink_authorized':False};return subject,proof,mr
 def test_actual_schema_fullget_decode_virtual_identity_and_old_ranged_refusal(self):
  for attack in ('none','ranged','partial_get','tar','virtual','runtime','source','decode_bytes'):
   with self.subTest(attack=attack),tempfile.TemporaryDirectory()as t:
    root=Path(t).resolve();s,proof,mr=self.fixture(root)
    if attack=='ranged':proof['status']='FRESH_RANGE_ASSEMBLED_FULL_OBJECT_SHA_VERIFIED_NOT_SINGLE_GET'
    elif attack=='partial_get':proof['full_get']['all_bytes_drained']=False
    elif attack=='tar':proof['decode']['gzip_fully_drained_eof']=False
    elif attack=='virtual':proof['virtual_restoration']['plans'].pop()
    elif attack=='runtime':proof['identity']['function_version']='$LATEST'
    elif attack=='source':proof['identity']['package_sha256']='0'*64
    elif attack=='decode_bytes':proof['decode']['decoded_original_bytes']=1
    pr=put(root,'proof.bin',proof)
    with patch.object(op,'action_provenance',return_value={'local_manifest_ref':mr}):
     if attack=='none':m.verify_remote_proof(root,op,s,{},pr,'qualified:1','1')
     else:
      with self.assertRaises(ValueError):m.verify_remote_proof(root,op,s,{},pr,'qualified:1','1')
class Transaction(unittest.TestCase):
 def fixture(self,root):
  originals=[];spools=[]
  for i,name in enumerate(p.PATHS):
   q=root/name;q.parent.mkdir(parents=True,exist_ok=True);q.write_bytes(bytes([i+1]));originals.append({'path':name,'stat':p.identity(q),'sha256':p.digest(q)})
  for i,name in enumerate(m.SPOOL_PATHS):
   q=root/name;q.parent.mkdir(parents=True,exist_ok=True);q.write_bytes(bytes([i+4]));spools.append({'path':name,'stat':p.identity(q),'sha256':p.digest(q)})
  state={'plan':{'files':originals,'source_freeze_sha256':'source'},'spools':spools,'known':[],'reference_snapshot':[],'subject':{'accounting_before':{},'original_plan_ref':{'path':'plan.json','bytes':0,'sha256':'fixture'}},'paths':{},'appended_rows':{},'transition':{'four':True}};fakep=types.SimpleNamespace(**{x:getattr(p,x)for x in ('rows','safe','ref','publish','identity','digest')},live=lambda root:None,WORKER_MIN=0);o=types.SimpleNamespace(p=fakep,git_untracked=lambda:None,references=lambda*a:[],tools=lambda:(None,lambda root:'source'));sys.path.insert(0,str(R/'python'));import actions;fakeop=types.SimpleNamespace(native=lambda root:(types.SimpleNamespace(campaign_lock=actions.campaign_lock),),protect_transition=lambda*a:{'four':True});return state,fakeop,o
 def test_six_exact_deletions_durableprogress_static_and_four_prefix_guard(self):
  with tempfile.TemporaryDirectory()as t:
   root=Path(t).resolve();here=root/'tool';here.mkdir();state,operator,o=self.fixture(root)
   with patch.object(m,'ROOT',root),patch.object(m,'HERE',here),patch.object(m,'bootstrap',return_value=(operator,o,None)),patch.object(m,'validate',return_value=state),patch.object(m,'closed'):
    result=m.execute(root,{'fixture':True});self.assertEqual(result['originals_removed'],3);self.assertEqual(result['derived_spools_removed'],3);tx=root/result['transaction'];self.assertEqual(len(list(tx.glob('*-started.json'))),6);self.assertEqual(len(list(tx.glob('*-done.json'))),6);self.assertFalse(result['original112_unchanged_claimed'])
 def test_foreign_accounting_or_static_transition_refuses_before_delete(self):
  with tempfile.TemporaryDirectory()as t:
   root=Path(t).resolve();state,operator,o=self.fixture(root);operator.protect_transition=lambda*a:{'foreign':True}
   with self.assertRaises(ValueError):m.static_and_prefixes(root,operator,o,state)
   self.assertTrue(all((root/x['path']).exists()for x in state['plan']['files']))
 def test_postsource_failure_keeps_all_spools_manual_reconciliation(self):
  with tempfile.TemporaryDirectory()as t:
   root=Path(t).resolve();here=root/'tool';here.mkdir();state,operator,o=self.fixture(root);o.tools=lambda:(None,lambda root:'foreign')
   with patch.object(m,'ROOT',root),patch.object(m,'HERE',here),patch.object(m,'bootstrap',return_value=(operator,o,None)),patch.object(m,'validate',return_value=state),patch.object(m,'closed'):
    with self.assertRaises(ValueError):m.execute(root,{'fixture':True})
    self.assertTrue(all((root/x['path']).exists()for x in state['spools']))
    with self.assertRaises(ValueError):m.execute(root,{'fixture':True})

class Source(unittest.TestCase):
 def test_exact_operator_inventory_source_and_no_failed_ranged_substitute(self):
  self.assertEqual(hashlib.sha256((R/m.OPERATOR/'inventory.json').read_bytes()).hexdigest(),m.OPERATOR_INVENTORY_SHA);source=(H/'reclaim.py').read_text();self.assertNotIn('get_object(',source);self.assertNotIn('invoke(',source);self.assertNotIn('put_object(',source);self.assertIn('EXACT_ACTUAL_INDEPENDENT_REVIEW',source);self.assertIn('POST_ORIGINAL_SOURCE_CHANGED',source);self.assertIn('ACCOUNTING_OR_STATIC_CONTEXT_CHANGED',source);self.assertNotIn('d6627a337b5442a2b85000de3fac7eb4',source)
 def test_actual_cli_missing_review_and_help_no_root_access(self):
  import subprocess
  with tempfile.TemporaryDirectory()as t:
   q=subprocess.run([sys.executable,'-B',str(H/'reclaim.py'),'--help'],cwd=t,capture_output=True,text=True);self.assertEqual(q.returncode,0);q=subprocess.run([sys.executable,'-B',str(H/'reclaim.py')],cwd=t,capture_output=True,text=True);self.assertNotEqual(q.returncode,0);self.assertFalse(list(Path(t).iterdir()))
if __name__=='__main__':unittest.main()
