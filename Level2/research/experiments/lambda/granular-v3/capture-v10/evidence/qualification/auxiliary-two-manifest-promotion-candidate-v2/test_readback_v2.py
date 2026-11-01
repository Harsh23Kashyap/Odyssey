"""Actual native run_action/temp files; mock strict pair qualification and AWS ONLY."""
import copy,importlib.util,json,sys,tempfile,types,unittest
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).resolve().parent;REAL=HERE.parents[2]
sys.path.insert(0,str(REAL/'python'));import actions
s=importlib.util.spec_from_file_location('readback_producer',HERE/'readback.py');producer=importlib.util.module_from_spec(s);s.loader.exec_module(producer);m=producer.m
class Readbacks(unittest.TestCase):
 def fixture(self,root):
  local=root/'evidence/qualification/tool';local.mkdir(parents=True)
  for name in ('readback.py','promote.py','transaction_core.py','source-pins.json'):(local/name).write_bytes((HERE/name).read_bytes())
  output={'manifest':{'account':'356764711652','region':'us-west-1','package_sha256':'a'*64,'main_identity':{'source_freeze_sha256':m.GENERIC,'build_manifest_sha256':m.BUILD}},'catalog':{str(i):{}for i in range(12)},'functions':{n:{'function_name':'output-'+str(n),'version':'1'}for n in (1769,10240)}}
  for name in ('config.json',): (root/name).write_bytes(b'{}')
  context=[m.ref(root,'config.json'),m.ref(root,str((local/'promote.py').relative_to(root)))];calls=[]
  class Client:
   def get_function_configuration(self,**kwargs):
    calls.append(kwargs);memory=int(kwargs['FunctionName'].split('-')[-1]);return {'FunctionArn':f"arn:aws:lambda:us-west-1:356764711652:function:{kwargs['FunctionName']}:{kwargs['Qualifier']}",'FunctionName':kwargs['FunctionName'],'Version':kwargs['Qualifier'],'MemorySize':memory,'ResponseMetadata':{'HTTPStatusCode':200,'RequestId':'synthetic-'+str(memory)}}
   def invoke(self,*a,**k):raise AssertionError('INVOKE NEVER ALLOWED')
  class Session:
   def __init__(self,**kwargs):pass
   def client(self,name):
    if name!='lambda':raise AssertionError('ONLY LAMBDA GETCONFIG')
    return Client()
  fake=types.SimpleNamespace(Session=Session)
  return local,output,context,calls,fake
 def run_producer(self,root):
  local,out,context,calls,fake=self.fixture(root)
  # Real producer source is copied to exacttemp path; fake __file__ is test-only namespace seam.
  with patch.object(producer,'__file__',str(local/'readback.py')),patch.object(m,'HERE',local),patch.object(m,'readback_context',return_value=context),patch.object(m,'load_pair',return_value=(out,{'cells':{str(i):{}for i in range(112)}},out['manifest']['main_identity'],{},{})),patch.dict(sys.modules,{'boto3':fake}):
   r=producer.produce(root);proof=json.loads(m.checked(root,r));self.assertEqual(len(calls),2)
   return proof,out,context,local
 def test_real_actions_outputs_and_native_provenance(self):
  with tempfile.TemporaryDirectory()as t:
   root=Path(t).resolve();proof,out,context,local=self.run_producer(root)
   with patch.object(m,'HERE',local),patch.object(m,'readback_context',return_value=context):self.assertTrue(m.verify_readbacks(root,proof,out,lambda*a:True))
 def test_failed_sdk_keeps_native_failure_no_descriptor(self):
  with tempfile.TemporaryDirectory()as t:
   root=Path(t).resolve();local,out,context,calls,fake=self.fixture(root)
   class Broken:
    def get_function_configuration(self,**kwargs):raise TimeoutError('synthetic timeout')
   class Session:
    def __init__(self,**kwargs):pass
    def client(self,name):return Broken()
   with patch.object(producer,'__file__',str(local/'readback.py')),patch.object(m,'HERE',local),patch.object(m,'readback_context',return_value=context),patch.object(m,'load_pair',return_value=(out,{'cells':{}},out['manifest']['main_identity'],{},{})),patch.dict(sys.modules,{'boto3':types.SimpleNamespace(Session=Session)}):
    with self.assertRaises(TimeoutError):producer.produce(root)
   terminal=next((root/'evidence/actions').glob('*/terminal.json'));self.assertEqual(json.loads(terminal.read_bytes())['status'],'FAILED');self.assertFalse(list((root/'evidence/actions').glob('*/readbacks-descriptor.json')))
 def test_foreign_arn_stale_sequence_missing_started_source_context(self):
  for mode in ('arn','stale','started','source','context','version'):
   with self.subTest(mode=mode),tempfile.TemporaryDirectory()as t:
    root=Path(t).resolve();proof,out,context,local=self.run_producer(root);terminal_path=root/proof['action_terminal_ref']['path'];terminal=json.loads(terminal_path.read_bytes())
    if mode in ('arn','version'):
     row=proof['rows'][0];path=root/row['response_ref']['path'];v=json.loads(path.read_bytes());v['FunctionArn']='arn:aws:lambda:eu-north-1:000000000000:function:FOREIGN:999'
     if mode=='version':v['Version']='999'
     path.write_bytes(m.encoded(v));old=row['response_ref'];new=m.ref(root,old['path']);terminal['outputs']=[new if x==old else x for x in terminal['outputs']];row['response_ref']=new
    elif mode=='stale':
     row=proof['rows'][0];path=root/row['request_started_ref']['path'];v=json.loads(path.read_bytes());v['started_utc_ns']=1;path.write_bytes(m.encoded(v));old=row['request_started_ref'];new=m.ref(root,old['path']);terminal['outputs']=[new if x==old else x for x in terminal['outputs']];row['request_started_ref']=new
    elif mode=='started':(terminal_path.parent/'started.json').unlink()
    elif mode=='source':(local/'readback.py').write_bytes(b'changed')
    else:context[0]=dict(context[0],sha256='0'*64)
    terminal_path.write_bytes(m.encoded(terminal));proof['action_terminal_ref']=m.ref(root,str(terminal_path.relative_to(root)))
    with patch.object(m,'HERE',local),patch.object(m,'readback_context',return_value=context):
     with self.assertRaises((ValueError,FileNotFoundError)):m.verify_readbacks(root,proof,out,lambda*a:True)
if __name__=='__main__':unittest.main()
