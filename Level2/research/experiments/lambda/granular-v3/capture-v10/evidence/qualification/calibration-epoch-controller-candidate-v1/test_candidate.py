import importlib.util,unittest
from pathlib import Path
H=Path(__file__).resolve().parent;ROOT=H.parents[2];s=importlib.util.spec_from_file_location('epoch',H/'epoch_candidate.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
def pair(a,c='open',cohort='conditioning',process='new',ok=True):return [{'record_type':'DISPATCH','attempt_id':a,'cell_id':c},{'record_type':'OUTCOME','attempt_id':a,'cell_id':c,'cohort':cohort,'observation':{'process_uuid':process},'qualification':{'benchmark_eligible':ok}}]
class Candidate(unittest.TestCase):
 def view(self,rows,ids,binding=None):
  b=binding or {'charged_attempt_ids':['old'],'complete_cells':[]}
  return m.EpochView(b,rows,set(ids),{'conditioning':2,'retained':3,'cap':8},m.native_subset((ROOT/'python/controller.py').read_bytes()),old_runtime={'version':'1'},new_runtime={'version':'2'})
 def test_old_conditioning_does_not_warm_new_runtime(self):
  rows=pair('old',process='old')+pair('new')
  v=self.view(rows,['new']);self.assertEqual(v.states['open'].conditioned,1);self.assertEqual(len(v.charged),2);self.assertFalse(v.complete('open'))
 def test_carried_completion_is_separate_from_native_state(self):
  b={'charged_attempt_ids':['old'],'complete_cells':[{'cell_id':'done','eligible_attempt_ids':['old']}]}
  v=self.view(pair('old','done'),[],b);self.assertTrue(v.complete('done'));self.assertEqual(v.states['done'].retained,0);self.assertTrue(v.export_flags({'attempt_id':'old'})['scientific_carried_complete_cell'])
  with self.assertRaises(ValueError):self.view(pair('old','done')+pair('new','done'),['new'],b)
 def test_current_fatal_failure_and_pending_refuse(self):
  rows=pair('old')+pair('new');rows[-1]['observation']['controller_terminal_failure']=True
  with self.assertRaisesRegex(ValueError,'FATAL_CURRENT'):self.view(rows,['new'])
  with self.assertRaisesRegex(ValueError,'PENDING'):self.view(pair('old')+[{'record_type':'DISPATCH','attempt_id':'n','cell_id':'open'}],['n'])
 def test_all_dispatches_charge_and_unknown_does_not_condition(self):
  rows=pair('old')+[{'record_type':'DISPATCH','attempt_id':'n','cell_id':'open'},{'record_type':'RESOLUTION','attempt_id':'n','cell_id':'open','resolution':'TRANSPORT_AMBIGUITY'}]
  v=self.view(rows,['n']);self.assertEqual(len(v.charged),2);self.assertEqual(v.states['open'].conditioned,0)
 def test_cap_includes_historical_failures(self):
  rows=pair('old',ok=False)
  for n in range(8):rows+=pair(str(n),ok=False)
  with self.assertRaisesRegex(ValueError,'CAP_EXCEEDED'):self.view(rows,[str(n)for n in range(8)])
 def test_activation_and_unknown_modes_refuse(self):
  for mode in ('fresh_capture_epoch','unknown'):
   with self.assertRaises((RuntimeError,ValueError)):m.fresh_deployment_choice(mode)
  self.assertFalse(m.fresh_deployment_choice('existing_readonly_bridge')['deployment_mutation_allowed'])
 def test_loader_rejects_unreviewed_before_io(self):
  with self.assertRaisesRegex(ValueError,'UNREVIEWED_BINDING'):m.load_binding(ROOT,{'path':'bad','sha256':'bad'})
if __name__=='__main__':unittest.main()
