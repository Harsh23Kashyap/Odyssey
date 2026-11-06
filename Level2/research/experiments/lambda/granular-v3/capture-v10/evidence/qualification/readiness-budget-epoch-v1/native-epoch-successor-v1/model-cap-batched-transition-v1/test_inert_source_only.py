import importlib.util,json,tempfile,types,unittest
from pathlib import Path
from unittest.mock import patch
H=Path(__file__).resolve().parent;sp=importlib.util.spec_from_file_location('inert_install',H/'install_exact_batch.py');m=importlib.util.module_from_spec(sp);sp.loader.exec_module(m)
class InertTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name).resolve();self.cap='cap/candidate.json';self.caps={f'cell-{i}':2 for i in range(39)};self.caps['Q3-sf2-m10240-n1']=7
  def put(rel,d):p=self.root/rel;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(d));return p
  self.put=put;raw=put(self.cap,{'scope':{'current_absolute_cell_caps':self.caps}}).read_bytes();put('config/campaign.json',{'attempt_ceiling':15584});put('python/readiness_budget_epoch_admission.py',{});put('evidence/raw/readiness.jsonl',{'charged':7})
  self.module=types.SimpleNamespace(load_epoch_inputs=lambda root:({'scope':{'other_allocations_after':{}}},None,None),overlay_readiness_allocation=lambda *a:({'readiness':231},{}),approved_absolute_cell_caps=lambda *a:dict(self.caps))
  self.stack=[patch.object(m,'CAP',self.cap),patch.object(m,'CAP_SHA',m.sha(raw)),patch.object(m,'fresh_module',return_value=self.module)]
  for p in self.stack:p.start();self.addCleanup(p.stop)
 def test_typed_inert_mode_needs_no_owner_and_preserves_caps_and_charges(self):
  d={'status':m.INERT_MODE,'install_authorized':True,'cap_activation_authorized':False,'query_dispatch_authorized':False,'owner_consent':None};s=m.decision_mode(self.root,d);self.assertEqual(s['effective_caps'],self.caps);self.assertEqual(s['shared_readiness_ceiling'],231);self.assertFalse(s['reserve_accessed']);self.assertEqual(s,m.inert_snapshot(self.root))
 def test_owner_approval_boolean_cannot_enable_inert_mode(self):
  with self.assertRaisesRegex(ValueError,'ROOT_DECISION_REQUIRED'):m.decision_mode(self.root,{'owner_approved':True,'install_authorized':True})
 def test_inert_mode_cannot_authorize_query_or_cap(self):
  for key in ('cap_activation_authorized','query_dispatch_authorized'):
   d={'status':m.INERT_MODE,'install_authorized':True,'cap_activation_authorized':False,'query_dispatch_authorized':False,'owner_consent':None};d[key]=True
   with self.assertRaisesRegex(ValueError,'INERT_SOURCE_ONLY_SCOPE'):m.decision_mode(self.root,d)
 def test_root_review_or_activation_present_refuses(self):
  for name in ('root-review.json','activation.json'):
   p=self.put('cap/'+name,{})
   with self.assertRaisesRegex(ValueError,'CAP_ACTIVATION_DOCUMENT_PRESENT'):m.inert_snapshot(self.root)
   p.unlink()
 def test_target_nine_or_other_cell_drift_refuses(self):
  for key in ('Q3-sf2-m10240-n1','cell-0'):
   caps=dict(self.caps);caps[key]+=2;self.module.approved_absolute_cell_caps=lambda *a,c=caps:c
   with self.assertRaisesRegex(ValueError,'INERT_EFFECTIVE_CAP_MAP_CHANGED'):m.inert_snapshot(self.root)
 def test_shared_and_global_ceiling_drift_refuses(self):
  self.module.overlay_readiness_allocation=lambda *a:({'readiness':232},{})
  with self.assertRaisesRegex(ValueError,'SHARED_READINESS_CEILING_CHANGED'):m.inert_snapshot(self.root)
  self.module.overlay_readiness_allocation=lambda *a:({'readiness':231},{});self.put('config/campaign.json',{'attempt_ceiling':15585})
  with self.assertRaisesRegex(ValueError,'GLOBAL_CEILING_CHANGED'):m.inert_snapshot(self.root)
 def test_any_nonreserve_ledger_byte_change_changes_snapshot(self):
  before=m.inert_snapshot(self.root);self.put('evidence/raw/readiness.jsonl',{'charged':8});self.assertNotEqual(before,m.inert_snapshot(self.root))
 def test_full_consent_mode_still_requires_actual_owner_receipt(self):
  with self.assertRaisesRegex(ValueError,'ACTUAL_OWNER_CONSENT_REQUIRED'):m.decision_mode(self.root,{'status':'ROOT_APPROVED_EXACT_MODEL_CAP_BATCH_INSTALL','install_authorized':True})
if __name__=='__main__':unittest.main()
