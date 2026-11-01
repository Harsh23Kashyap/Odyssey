"""Synthetic two-file transactions/config evidence; no actual loaders/SDK/gates."""
import copy,importlib.util,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
s=importlib.util.spec_from_file_location('role_promotion',Path(__file__).with_name('promote.py'));m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
class Promotion(unittest.TestCase):
 def fixture(self,root):
  c=m.core();rows=[]
  for i,target in enumerate((m.W,m.T)):
   p=m.safe(root,target);p.parent.mkdir(parents=True,exist_ok=True)
   if i==0:p.write_bytes(b'old-W')
   before=m.ref(root,target)if p.exists()else None
   candidate='evidence/qualification/candidate'+str(i)+'.json';q=m.safe(root,candidate);q.parent.mkdir(parents=True,exist_ok=True);q.write_bytes(b'new-'+str(i).encode())
   rows.append({'operation':'REPLACE'if before else'ADD','target':target,'before_expected':before,'after_candidate_ref':m.ref(root,candidate)})
  return c,rows
 def test_two_exact_canonical_transaction_and_completed_resume_refused(self):
  with tempfile.TemporaryDirectory()as t:
   root=Path(t).resolve();c,rows=self.fixture(root);result=c.transaction(root,rows,{}, {'synthetic_review':True});self.assertEqual(result['operations'],2)
   tx=result['transaction'].split('/')[-1]
   with self.assertRaisesRegex(ValueError,'TERMINAL_TRANSACTION'):c.transaction(root,rows,{}, {'synthetic_review':True},resume=tx)
   self.assertEqual(m.safe(root,m.W).read_bytes(),b'new-0');self.assertEqual(m.safe(root,m.T).read_bytes(),b'new-1')
 def test_second_write_failure_rolls_back_beforeimages(self):
  with tempfile.TemporaryDirectory()as t:
   root=Path(t).resolve();c,rows=self.fixture(root)
   def step(root,target,raw,mode):
    if target==m.T:raise RuntimeError('synthetic failure')
    c.atomic_replace(root,target,raw,mode)
   with self.assertRaises(RuntimeError):c.transaction(root,rows,{}, {},apply_step=step)
   self.assertEqual(m.safe(root,m.W).read_bytes(),b'old-W');self.assertFalse(m.safe(root,m.T).exists())
 def test_foreign_beforeimage_preserved(self):
  with tempfile.TemporaryDirectory()as t:
   root=Path(t).resolve();c,rows=self.fixture(root);m.safe(root,m.W).write_bytes(b'foreign')
   with self.assertRaises(ValueError):c.transaction(root,rows,{}, {})
   self.assertEqual(m.safe(root,m.W).read_bytes(),b'foreign')
 def test_readback_crossrole_memory_version_action_tamper(self):
  with tempfile.TemporaryDirectory()as t:
   root=Path(t).resolve();output={'manifest':{'account':'123','region':'us-west-1','package_sha256':'a'*64},'functions':{}};proof={'status':'ACTUAL_QUALIFIED_OUTPUT_CONFIG_READBACKS','rows':[]}
   for memory in (1769,10240):
    deployment={'function_name':'w-'+str(memory),'version':'1'};output['functions'][memory]=deployment
    response='evidence/config'+str(memory)+'.json';q=m.safe(root,response);q.parent.mkdir(parents=True,exist_ok=True);q.write_bytes(m.encoded({'ResponseMetadata':{'HTTPStatusCode':200,'RequestId':'synthetic'}}));rr=m.ref(root,response)
    request={'operation':'GetFunctionConfiguration','account':'123','region':'us-west-1','FunctionName':deployment['function_name'],'Qualifier':'1'}
    action='evidence/action'+str(memory)+'.json';m.safe(root,action).write_bytes(m.encoded({'schema_version':3,'status':'SUCCEEDED','exit_code':0,'operation':'auxiliary-qualified-config-readback','result':{'request':request},'outputs':[rr]}))
    proof['rows'].append({'memory_mb':memory,'action_terminal_ref':m.ref(root,action),'response_ref':rr,'request':{'operation':'GetFunctionConfiguration','account':'123','region':'us-west-1','FunctionName':deployment['function_name'],'Qualifier':'1'}})
   calls=[];self.assertTrue(m.verify_readbacks(root,proof,output,lambda a,s:calls.append(s)));self.assertEqual(len(calls),2)
   for mode in ('memory','version','role'):
    changed=copy.deepcopy(proof)
    if mode=='memory':changed['rows'][1]['memory_mb']=1769
    elif mode=='version':changed['rows'][0]['request']['Qualifier']='$LATEST'
    else:changed['rows'][0]['request']['FunctionName']='main-1769'
    with self.assertRaises(ValueError):m.verify_readbacks(root,changed,output,lambda *a:True)
if __name__=='__main__':unittest.main()
