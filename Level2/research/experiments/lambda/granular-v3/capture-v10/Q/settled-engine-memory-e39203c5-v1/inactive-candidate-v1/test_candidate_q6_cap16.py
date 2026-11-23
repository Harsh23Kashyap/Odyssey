"""Exact cap amendment tests with synthetic approvals only in temporary roots."""
from pathlib import Path
import unittest,tempfile,importlib.util,json,hashlib,shutil,os,sys
from unittest.mock import patch
CAP=Path(__file__).resolve().parents[3];sys.path.insert(0,str(CAP/'python'))
spec=importlib.util.spec_from_file_location('inactive_q6_cap16',Path(__file__).with_name('q6_cap16_extension.py'));m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
class CapTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name).resolve()
  for rel in [m.PROPOSAL_PATH,m.BASE+'related-cell-accounting-v1.json','Q/q6-sf10-m3072-n2-off-cap-proposal-20261114-v1/owner-approval-v1.json','Q/q6-sf10-m3072-n2-off-cap-proposal-20261114-v1/proposal-v1.json']:
   target=self.root/rel;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(CAP/rel,target)
  ledger=self.root/'evidence/raw/overhead.jsonl';ledger.parent.mkdir(parents=True);os.link(CAP/'evidence/raw/overhead.jsonl',ledger)
  self.config={'campaign_id':'lambda-granular-v3-capture-r10','attempt_ceiling':15584,'blocks':{'overhead':{'retained':3}}};self.caps={m.CELL:12,'some-other-cell':16}
 def approval(self,**changes):
  d={'status':'EXPLICIT_OWNER_APPROVAL','campaign_id':'lambda-granular-v3-capture-r10','block':'overhead','cell_id':m.CELL,'proposal_sha256':m.PROPOSAL_SHA,'previous_cap':12,'cell_cap':16,'maximum_additional_attempts':4,'prior_charges_preserved':12,'retained_target':3,'retained_before_amendment':2,'shared_overhead_ceiling':2291,'global_ceiling':15584,'all_prior_charges_preserved':True,'excluded_recovery_remains_excluded':True,'unused_slots_stay_unused':True,'stop_when_retained_complete':True,'automatic_future_extensions':False,'other_limits_changed_by_this_amendment':False,'test_fixture_only':True}
  d.update(changes);p=self.root/m.BASE/'owner-q6-cap16-approval.json';p.write_text(json.dumps(d));return hashlib.sha256(p.read_bytes()).hexdigest()
 def call(self):return m.apply_q6_cap16(self.root,self.config,self.caps,effective_allocations={'overhead':2291})
 def test_no_owner_decision_keeps_cap12(self):self.assertEqual(self.call(),self.caps)
 def test_hypothetical_exact_approval_changes_only_target_to16(self):
  before=dict(self.caps)
  with patch.object(m,'APPROVAL_SHA',self.approval()):result=self.call()
  self.assertEqual(result,{m.CELL:16,'some-other-cell':16});self.assertEqual(self.caps,before)
 def test_wrong_predecessor_cannot_add_four_again(self):
  self.caps[m.CELL]=16
  with patch.object(m,'APPROVAL_SHA',self.approval()):
   with self.assertRaisesRegex(ValueError,'cap12 predecessor'):self.call()
 def test_automatic_extension_or_refund_scope_rejected(self):
  for fields in [{'automatic_future_extensions':True},{'all_prior_charges_preserved':False},{'cell_cap':20}]:
   with self.subTest(fields=fields),patch.object(m,'APPROVAL_SHA',self.approval(**fields)):
    with self.assertRaisesRegex(ValueError,'owner scope changed'):self.call()
 def test_wrong_global_ceiling_rejected(self):
  self.config['attempt_ceiling']=15585
  with patch.object(m,'APPROVAL_SHA',self.approval()):
   with self.assertRaisesRegex(ValueError,'unchanged global ceiling'):self.call()
 def test_changed_target_rejected(self):
  self.config['blocks']['overhead']['retained']=4
  with patch.object(m,'APPROVAL_SHA',self.approval()):
   with self.assertRaisesRegex(ValueError,'retained target'):self.call()
 def test_missing_predecessor_rejected(self):
  (self.root/'Q/q6-sf10-m3072-n2-off-cap-proposal-20261114-v1/owner-approval-v1.json').unlink()
  with patch.object(m,'APPROVAL_SHA',self.approval()):
   with self.assertRaises((ValueError,FileNotFoundError)):self.call()
 def test_changed_effective_allocation_rejected(self):
  with patch.object(m,'APPROVAL_SHA',self.approval()):
   with self.assertRaisesRegex(ValueError,'effective overhead'):
    m.apply_q6_cap16(self.root,self.config,self.caps,effective_allocations={'overhead':2300})
if __name__=='__main__':unittest.main(verbosity=2)
