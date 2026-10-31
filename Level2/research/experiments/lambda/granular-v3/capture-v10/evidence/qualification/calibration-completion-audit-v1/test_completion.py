import copy,importlib.util,itertools,types,unittest
from pathlib import Path
P=Path(__file__).with_name('audit_completion.py');s=importlib.util.spec_from_file_location('audit',P);m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
def order():
 return [{'cell_id':f'{q}-sf{s}-m{x}-n1','query':q,'scale_factor':s,'memory_mb':x,'target_partitions':1}for q,s,x in itertools.product(('Q3','Q6','Q9'),(1,2,5,10),(1769,3072,6144,10240))]
def pair(a,cid,kind='OUTCOME',failure=None):
 return [{'record_type':'DISPATCH','block':'calibration','attempt_id':a,'cell_id':cid},{'record_type':kind,'block':'calibration','attempt_id':a,'cell_id':cid,'cohort':'excluded' if failure else 'retained','observation':{'failure':{'category':failure}} if failure else {},'qualification':{'benchmark_eligible':not failure}}]
class Audit(unittest.TestCase):
 def setup(self):
  self.order=order();self.binding={'complete_cells':[],'charged_attempt_ids':[]};self.records=[]
  self.epoch=types.SimpleNamespace(carried={},charged={},current_ids=set(),states={c['cell_id']:types.SimpleNamespace(definition={'cap':8},retained=0,conditioned=0)for c in self.order})
  self.native={c['cell_id']:{'feasibility_status':'UNKNOWN'}for c in self.order}
 def report(self):
  self.epoch.current_ids={r['attempt_id']for r in self.records if r['record_type']=='DISPATCH'};self.epoch.charged={x:True for x in self.epoch.current_ids}
  return m.summarize(self.order,self.records,self.binding,epoch=self.epoch,native_terminal=self.native)
 def test_matrix_48_exact(self):
  m.validate_order(order());changed=order();changed[-1]=changed[0]
  with self.assertRaisesRegex(ValueError,'DUPLICATE'):m.validate_order(changed)
  with self.assertRaisesRegex(ValueError,'48_CELL'):m.validate_order(order()[:-1])
 def test_cap_exhaustion_not_success_or_infeasibility(self):
  self.setup();cid=self.order[0]['cell_id']
  for n in range(8):self.records+=pair(str(n),cid,failure='TRACE_WRITER_START_FAILED')
  r=self.report();self.assertFalse(r['all_48_cells_have_required_successes']);self.assertEqual(r['scientifically_complete_cells'],0);self.assertEqual(r['cells'][0]['status'],'CAP_EXHAUSTED_NOT_PROVEN_INFEASIBLE');self.assertEqual(len(r['attempts']),8)
 def test_resource_infeasible_distinct(self):
  self.setup();cid=self.order[0]['cell_id']
  for n in range(8):self.records+=pair(str(n),cid,failure='OOM')
  self.native[cid]['feasibility_status']='CONFIRMED_INFEASIBLE_IN_CAPTURE'
  self.assertEqual(self.report()['cells'][0]['status'],'CAP_EXHAUSTED_CONFIRMED_RESOURCE_INFEASIBLE')
 def test_all_success_requires_48_cells_not_cli_terminal(self):
  self.setup()
  for c in self.order:self.epoch.states[c['cell_id']].retained=3
  self.assertTrue(self.report()['all_48_cells_have_required_successes'])
  self.epoch.states[self.order[-1]['cell_id']].retained=2
  self.assertFalse(self.report()['all_48_cells_have_required_successes'])
 def test_not_admitted_cannot_claim_historical_completion_active(self):
  self.setup();cid=self.order[0]['cell_id'];self.binding={'complete_cells':[{'cell_id':cid,'retained':3}],'charged_attempt_ids':['old']};self.records=pair('old',cid)
  r=m.summarize(self.order,self.records,self.binding,admission_error={'reason':'missing epoch'})
  self.assertEqual(r['status'],'NOT_ADMITTED');self.assertIsNone(r['scientifically_complete_cells']);self.assertFalse(r['all_48_cells_have_required_successes']);self.assertEqual(r['historical_proof_complete_cells'],1)
 def test_pending_unknown_visible_and_charged(self):
  self.setup();cid=self.order[0]['cell_id'];self.records=pair('unknown',cid,kind='RESOLUTION',failure='TRANSPORT_AMBIGUITY');self.records.append({'record_type':'DISPATCH','block':'calibration','attempt_id':'pending','cell_id':cid})
  r=self.report();self.assertEqual(r['charged_dispatches'],2);self.assertEqual(r['pending_attempt_id'],'pending');self.assertEqual(r['cells'][0]['resolution_attempt_ids'],['unknown']);self.assertEqual(r['cells'][0]['status'],'PENDING_TRANSPORT_OR_ARCHIVE')
 def test_cap_and_retained_overcollection_invalid(self):
  self.setup();cid=self.order[0]['cell_id'];self.epoch.states[cid].retained=4
  self.assertEqual(self.report()['cells'][0]['status'],'INVALID_RETAINED_OVER_COLLECTION')
  for n in range(9):self.records+=pair(str(n),cid)
  self.assertEqual(self.report()['cells'][0]['status'],'INVALID_ATTEMPT_CAP_EXCEEDED')
 def test_foreign_and_orphan_rejected(self):
  self.setup();rows=pair('a',self.order[0]['cell_id']);rows[-1]['cell_id']=self.order[1]['cell_id']
  with self.assertRaisesRegex(ValueError,'MISMATCH'):m.ledger_rows(rows,self.order)
if __name__=='__main__':unittest.main()
