"""Inactive receipt admission tests; no owner authority created outside temporary roots."""
import ast,json,tempfile,unittest
from pathlib import Path
from unittest.mock import Mock
P=Path(__file__).with_name('integration-python')
class ActivationGateTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name).resolve();self.base='Q/settled-engine-memory-e39203c5-v1/';self.owner=Mock(return_value='synthetic-owner-hash');self.ids={'freeze':'f','build':'b','deployment':'d'}
  def require(ok,reason):
   if not ok:raise ValueError(reason)
  ns={'Path':Path,'json':json,'BASE':self.base,'TARGETS':{'q6':'owner-q6-cap16-approval.json','n1':'owner-unavailable-approval.json'},'owner_identity':self.owner,'identities':lambda root:self.ids,'require':require};tree=ast.parse((P/'recovery_activation.py').read_text());node=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='require_activation');exec(compile(ast.Module(body=[node],type_ignores=[]),'candidate','exec'),ns);self.check=ns['require_activation'];self.config={'campaign_id':'lambda-granular-v3-capture-r10'}
 def owner_file(self):
  f=self.root/self.base/'owner-q6-cap16-approval.json';f.parent.mkdir(parents=True);f.write_text('{}')
 def receipt(self,**changes):
  d={'status':'EXACT_OWNER_DECISION_ACTIVATED_NO_QUERY','kind':'q6','campaign_id':self.config['campaign_id'],'owner_approval_sha256':'synthetic-owner-hash','active_identities':dict(self.ids),'query_invoked':False};d.update(changes);f=self.root/'evidence/reviews/recovery-q6-activation.json';f.parent.mkdir(parents=True,exist_ok=True);f.write_text(json.dumps(d))
 def test_no_owner_decision_keeps_original_path(self):self.check(self.root,self.config,'overhead');self.owner.assert_not_called()
 def test_missing_activation_blocks(self):
  self.owner_file()
  with self.assertRaisesRegex(ValueError,'ACTIVATION_REQUIRED'):self.check(self.root,self.config,'overhead')
 def test_exact_receipt_accepts_then_changed_source_rejects(self):
  self.owner_file();self.receipt();self.check(self.root,self.config,'overhead');self.ids['freeze']='changed'
  with self.assertRaisesRegex(ValueError,'IDENTITY_CHANGED'):self.check(self.root,self.config,'overhead')
 def test_other_block_skips_owner_and_receipt(self):self.owner_file();self.check(self.root,self.config,'auxiliary');self.owner.assert_not_called()
 def test_activation_rejects_failed_gate_before_ledger_or_write(self):
  import types,sys,contextlib
  from unittest.mock import patch
  tree=ast.parse((P/'recovery_activation.py').read_text());node=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='activate')
  def require(ok,reason):
   if not ok:raise ValueError(reason)
  actions=types.SimpleNamespace(campaign_lock=lambda root:contextlib.nullcontext(),run_action=lambda root,name,args,body,**kw:body(None),atomic_create_json=Mock())
  campaign=types.SimpleNamespace(require_gate=Mock(side_effect=RuntimeError('gate failed')))
  controller=types.SimpleNamespace(read_records=Mock());verify=Mock()
  ns={'Path':Path,'sys':sys,'require':require,'TARGETS':{'q6':'owner-q6-cap16-approval.json'},'BASE':self.base,'GATES':('verify-local',),'__file__':str(P/'recovery_activation.py')}
  exec(compile(ast.Module(body=[node],type_ignores=[]),'candidate','exec'),ns)
  with patch.dict(sys.modules,{'actions':actions,'campaign':campaign,'controller':controller,'archive':types.SimpleNamespace(verify_sources=verify)}):
   with self.assertRaisesRegex(RuntimeError,'gate failed'):ns['activate'](self.root,'q6')
  controller.read_records.assert_not_called();actions.atomic_create_json.assert_not_called();verify.assert_not_called()
 def test_gate_names_match_actual_fifteen_admission_receipts(self):
  tree=ast.parse((P/'recovery_activation.py').read_text());assignment=next(n for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='GATES' for t in n.targets));names=ast.literal_eval(assignment.value)
  cap=P.parents[3];receipts=json.loads((cap/'Q/settled-extension-failure-ae34f567-v1/refreshed-admission-receipts-v1.json').read_text())
  self.assertEqual(set(names),{r['gate'] for r in receipts['refs']});self.assertEqual(len(names),15)
if __name__=='__main__':unittest.main(verbosity=2)
