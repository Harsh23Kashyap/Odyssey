"""Synthetic-owner tests in temporary roots; never installs an owner decision."""
from pathlib import Path
import unittest,tempfile,importlib.util,json,hashlib,shutil,os,copy,sys
from unittest.mock import patch
CAP=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(CAP/'python'))
spec=importlib.util.spec_from_file_location('inactive_n1_unavailable_candidate',Path(__file__).with_name('q18_n1_unavailable.py'));module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
class CandidateTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name).resolve()
  index=json.loads((CAP/module.BASE/'assessment-and-preservation-v1.json').read_bytes());paths={module.BASE+'assessment-and-preservation-v1.json',module.BASE+'proposed-unavailable-disposition-v1.json'}
  paths.update(r['path'] for r in index['evidence'].values());paths.update([index['ledger_archive_ref']['path'],index['ledger_suffix_proof_ref']['path']])
  for rel in paths:
   target=self.root/rel;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(CAP/rel,target)
  ledger=self.root/'evidence/raw/overhead.jsonl';ledger.parent.mkdir(parents=True);os.link(CAP/'evidence/raw/overhead.jsonl',ledger)
  # The ledger hardlink is read-only by convention; tests mutate caller copies only.
  self.records=[]
  with ledger.open('rb') as stream:
   for raw in stream:
    if module.CELL.encode() in raw:
     row=json.loads(raw)
     if row.get('cell_id')==module.CELL:self.records.append(row)
  self.config={'campaign_id':'lambda-granular-v3-capture-r10','attempt_ceiling':15584,'blocks':{'overhead':{'cap':8}}}
 def approval(self,**changes):
  d={'status':'EXPLICIT_OWNER_APPROVAL','campaign_id':'lambda-granular-v3-capture-r10','block':'overhead','cell_id':module.CELL,'disposition':module.STATUS,'proposal_sha256':module.PROPOSAL_SHA,'charged_attempts':3,'cell_cap':8,'unused_slots_left_unused':5,'overhead_ceiling':2291,'global_ceiling':15584,'automatic_future_exceptions':False,'charges_refunded':False,'excluded_attempts_promoted':False,'physical_infeasibility_inferred':False,'lambda_oom_inferred_from_pool_failure':False,'original_extension_crash_reclassified':False,'missing_control_comparison_disclosed':True,'test_fixture_only':True}
  d.update(changes);p=self.root/module.BASE/'owner-unavailable-approval.json';p.write_text(json.dumps(d));return hashlib.sha256(p.read_bytes()).hexdigest()
 def call(self):return module.approved_n1_off_unavailable(self.root,self.config,'overhead',self.records,effective_allocations={'overhead':2291})
 def test_no_owner_record_cannot_grant_disposition(self):
  self.assertEqual(self.call(),{})
 def test_other_block_does_not_inspect_evidence(self):
  with patch.object(module,'checked_path',side_effect=AssertionError('must not read')):
   self.assertEqual(module.approved_n1_off_unavailable(self.root,self.config,'reserve',[]),{})
 def test_exact_hypothetical_approval_preserves_charges_and_no_promotion(self):
  before=copy.deepcopy(self.records)
  with patch.object(module,'APPROVAL_SHA',self.approval()):result=self.call()
  self.assertEqual(result[module.CELL]['charged_attempts'],3);self.assertEqual(result[module.CELL]['cell_cap'],8);self.assertFalse(result[module.CELL]['physical_infeasibility_claim']);self.assertEqual(before,self.records)
 def test_changed_owner_flags_rejected(self):
  with patch.object(module,'APPROVAL_SHA',self.approval(automatic_future_exceptions=True)):
   with self.assertRaisesRegex(ValueError,'owner scope changed'):self.call()
 def test_changed_cap_rejected(self):
  self.config['blocks']['overhead']['cap']=9
  with patch.object(module,'APPROVAL_SHA',self.approval()):
   with self.assertRaisesRegex(ValueError,'configured cap changed'):self.call()
 def test_changed_global_ceiling_rejected(self):
  self.config['attempt_ceiling']=15585
  with patch.object(module,'APPROVAL_SHA',self.approval()):
   with self.assertRaisesRegex(ValueError,'configured cap changed'):self.call()
 def test_new_caller_attempt_cannot_inherit_disposition(self):
  self.records.append({'record_type':'DISPATCH','attempt_id':'synthetic-future','cell_id':module.CELL})
  with patch.object(module,'APPROVAL_SHA',self.approval()):
   with self.assertRaisesRegex(ValueError,'exact rows changed'):self.call()
 def test_changed_preservation_document_rejected(self):
  (self.root/module.BASE/'remote-artifact-verification-v1.json').write_text('{}')
  with patch.object(module,'APPROVAL_SHA',self.approval()):
   with self.assertRaisesRegex(ValueError,'evidence identity changed'):self.call()
 def test_changed_effective_budget_rejected(self):
  with patch.object(module,'APPROVAL_SHA',self.approval()):
   with self.assertRaisesRegex(ValueError,'effective overhead'):
    module.approved_n1_off_unavailable(self.root,self.config,'overhead',self.records,effective_allocations={'overhead':2300})
if __name__=='__main__':unittest.main(verbosity=2)
