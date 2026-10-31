import argparse,ast,contextlib,importlib.util,io,json,os,sys,tempfile,types,unittest
from pathlib import Path
from unittest.mock import patch
H=Path(__file__).resolve().parent;R=H.parents[2];sys.path.insert(0,str(R/'python'))
import actions
s=importlib.util.spec_from_file_location('pure_aliases',R/'python/operations.py');ops=importlib.util.module_from_spec(s);s.loader.exec_module(ops)
class Main(unittest.TestCase):
 def fixture(self,root,allow=True):
  (root/'config').mkdir();(root/'python').mkdir();(root/'config/campaign.json').write_text('{"campaign_id":"synthetic"}');counts={'legacy_lock':0,'factory':0,'dispatch':0,'gates':[],'authority':None}
  class Token:
   def __init__(self):self.active=True
   def assert_operation(self,r,block):
    if not self.active or r!=root or block!='calibration':raise ValueError('FOREIGN_AUTHORITY')
   def assert_capsule_entry(self,module,entry):
    if not allow:raise ValueError('PRODUCTION_CAPSULE_EXECUTION_NOT_YET_INTEGRATED')
    if(module,entry)!=('campaign','dispatch'):raise ValueError('CAPSULE_ENTRY')
  @contextlib.contextmanager
  def factory(r,operation,limit):
   counts['factory']+=1
   with actions.campaign_lock(r):
    token=Token();counts['authority']=token
    try:yield token
    finally:token.active=False
  def require(token):
   if token is not counts['authority']or not token.active:raise ValueError('OPAQUE_ACTIVATION_REQUIRED')
   return token
  auth=types.ModuleType('frozen_operation_authority');auth.native_operation=factory;auth.require_activation=require
  def legacy(r):counts['legacy_lock']+=1;return actions.campaign_lock(r)
  def run(root,config,block,limit=None,**kwargs):
   counts['dispatch']+=1;counts['kwargs']=kwargs;counts['limit']=limit
   # Actual kernel lock must already be held, not reacquired/borrowed by bool.
   try:
    with actions.campaign_lock(root):pass
   except RuntimeError:pass
   else:raise AssertionError('missing genuine CLI lease')
   return{'state':'PARTIAL','block':block,'worker_invocations':0}
  ns={'Path':Path,'json':json,'argparse':argparse,'sys':sys,'ROOT':root,'__file__':str(H/'candidate/python/campaign.py'),'configuration':lambda r:{'campaign_id':'synthetic'},'campaign_lock':legacy,'gate_path':lambda r,n:r/'evidence/gates'/(n+'.json'),'gate_is_current':lambda r,n:False,'require_gate':lambda r,n:counts['gates'].append(n),'mark_gate':lambda*r:counts['gates'].append('PUBLISHED'),'run_action':actions.run_action,'launch_preconditions':lambda r:None,'run_block':run,'current_status':lambda r,c:{'status':'fixture'}}
  tree=ast.parse((H/'candidate/python/campaign.py').read_text());nodes=[x for x in tree.body if isinstance(x,ast.FunctionDef)and x.name in('operation_context','dispatch','main')];exec(compile(ast.Module(body=nodes,type_ignores=[]),str(H/'candidate/python/campaign.py'),'exec'),ns);return ns,counts,auth
 def execute(self,ns,auth,args):
  with patch.dict(sys.modules,{'frozen_operation_authority':auth,'operations':ops}),contextlib.redirect_stdout(io.StringIO()):ns['main'](args)
 def test_optin_single_real_lock_and_native_action_receipt(self):
  with tempfile.TemporaryDirectory()as t:
   root=Path(t).resolve();ns,c,a=self.fixture(root);self.execute(ns,a,['calibration','--limit','2','--frozen-operation']);self.assertEqual(c['factory'],1);self.assertEqual(c['legacy_lock'],0);self.assertEqual(c['dispatch'],1);self.assertIs(c['kwargs']['operation_authority'],c['authority']);self.assertFalse(c['authority'].active);self.assertNotIn('PUBLISHED',c['gates']);receipts=list((root/'evidence/actions').glob('*/terminal.json'));self.assertEqual(len(receipts),1);receipt=json.loads(receipts[0].read_bytes());self.assertEqual(receipt['status'],'SUCCEEDED');self.assertEqual(receipt['result']['state'],'PARTIAL');self.assertIn('--frozen-operation',receipt['argv'])
 def test_legacy_default_one_existing_lock_no_authority(self):
  with tempfile.TemporaryDirectory()as t:
   root=Path(t).resolve();ns,c,a=self.fixture(root);self.execute(ns,a,['calibration','--limit','2']);self.assertEqual(c['legacy_lock'],1);self.assertEqual(c['factory'],0);self.assertEqual(c['kwargs'],{})
 def test_capsule_not_integrated_failure_is_durable_and_lock_released(self):
  with tempfile.TemporaryDirectory()as t:
   root=Path(t).resolve();ns,c,a=self.fixture(root,allow=False)
   with self.assertRaisesRegex(ValueError,'NOT_YET_INTEGRATED'):self.execute(ns,a,['calibration','--limit','1','--frozen-operation'])
   self.assertEqual(c['dispatch'],0);self.assertFalse(c['authority'].active);self.assertNotIn('PUBLISHED',c['gates']);receipt=json.loads(next((root/'evidence/actions').glob('*/terminal.json')).read_bytes());self.assertEqual(receipt['status'],'FAILED')
   with actions.campaign_lock(root):pass
 def test_noncalibration_missing_or_excess_limit_crossroot_refused(self):
  for args in [['status','--frozen-operation'],['calibration','--frozen-operation'],['calibration','--limit','51','--frozen-operation'],['reserve','--limit','1','--frozen-operation']]:
   with self.subTest(args=args),tempfile.TemporaryDirectory()as t:
    root=Path(t).resolve();ns,c,a=self.fixture(root)
    with self.assertRaisesRegex(ValueError,'BOUNDED_CALIBRATION'):self.execute(ns,a,args)
    self.assertEqual(c['factory'],0);self.assertFalse((root/'evidence/actions').exists())
  with tempfile.TemporaryDirectory()as t:
   root=Path(t).resolve();ns,c,a=self.fixture(root);ns['ROOT']=root/'different-controller'
   with self.assertRaisesRegex(ValueError,'BOUNDED_CALIBRATION'):self.execute(ns,a,['calibration','--root',str(root),'--limit','1','--frozen-operation'])
 def test_no_authority_fallback_and_foreign_scope(self):
  with tempfile.TemporaryDirectory()as t:
   root=Path(t).resolve();ns,c,a=self.fixture(root);a.native_operation=lambda*r:(_ for _ in()).throw(ValueError('CAPSULE_BOOTSTRAP_NOT_READY'))
   with self.assertRaisesRegex(ValueError,'BOOTSTRAP_NOT_READY'):self.execute(ns,a,['calibration','--limit','1','--frozen-operation'])
   self.assertEqual(c['legacy_lock'],0);self.assertEqual(c['dispatch'],0)
   with patch.dict(sys.modules,{'frozen_operation_authority':a}),self.assertRaisesRegex(ValueError,'OPAQUE_ACTIVATION_REQUIRED'):ns['dispatch'](argparse.Namespace(command='calibration'),root,{},None,operation_authority=object())
 def test_completed_gate_maintains_original_resume_action_semantics(self):
  with tempfile.TemporaryDirectory()as t:
   root=Path(t).resolve();ns,c,a=self.fixture(root);gate=root/'evidence/gates/calibration.json';gate.parent.mkdir(parents=True);gate.write_text('{}');ns['gate_is_current']=lambda r,n:True;self.execute(ns,a,['calibration','--limit','1','--frozen-operation']);self.assertEqual(c['dispatch'],0);self.assertFalse((root/'evidence/actions').exists());self.assertFalse(c['authority'].active)
if __name__=='__main__':unittest.main()
