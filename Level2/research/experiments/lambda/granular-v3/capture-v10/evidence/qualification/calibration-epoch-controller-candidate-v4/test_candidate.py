import importlib.util,unittest
from pathlib import Path
H=Path(__file__).resolve().parent;ROOT=H.parents[2];s=importlib.util.spec_from_file_location('epoch',H/'epoch_candidate.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
def pair(a,c='open',cohort='conditioning',process='new',ok=True):return [{'record_type':'DISPATCH','attempt_id':a,'cell_id':c},{'record_type':'OUTCOME','attempt_id':a,'cell_id':c,'cohort':cohort,'observation':{'process_uuid':process},'qualification':{'benchmark_eligible':ok}}]
class Candidate(unittest.TestCase):
 def view(self,rows,ids,binding=None):
  b=binding or {'charged_attempt_ids':['old'],'complete_cells':[]}
  return m.EpochView(b,rows,set(ids),{'conditioning':2,'retained':3,'cap':8},m.native_subset((H.parent/'calibration-epoch-controller-candidate-v3/original-controller.py').read_bytes()),old_runtime={'version':'1'},new_runtime={'version':'2'})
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
class Successor(unittest.TestCase):
 def test_unattempted_cell_has_native_empty_state(self):
  native=m.native_subset((H.parent/'calibration-epoch-controller-candidate-v3/original-controller.py').read_bytes())
  v=m.EpochView({'charged_attempt_ids':['old'],'complete_cells':[]},pair('old'),set(),{'conditioning':2,'retained':3,'cap':8},native,old_runtime='old',new_runtime='new',order=[{'cell_id':'open'},{'cell_id':'newcell'}])
  self.assertFalse(v.complete('newcell'));self.assertTrue(v.states['newcell'].can_dispatch());self.assertEqual(v.cohort('newcell',{'process_uuid':'new'},True),'conditioning')
 def test_identity_derived_from_native_exact_match(self):
  f={'memory_mb':3072,'function_name':'harsh-new','version':'1','package_sha256':'a'*64}
  rows=pair('old')+pair('new')
  for r in rows:r['block']='calibration'
  rows[0]['deployment_identity']={'function_name':'harsh-old','version':'1','package_sha256':'a'*64}
  rows[2]['deployment_identity']={k:f[k] for k in ('function_name','version','package_sha256')}
  self.assertEqual(m.derive_current_ids(rows,{'functions':[f]},[{'cell_id':'open','memory_mb':3072}],{'old'}),{'new'})
  rows[2]['deployment_identity']['version']='2'
  with self.assertRaisesRegex(ValueError,'UNREVIEWED_SUFFIX_RUNTIME'):m.derive_current_ids(rows,{'functions':[f]},[{'cell_id':'open','memory_mb':3072}],{'old'})
 def test_correctness_and_cell_join(self):
  rows=pair('old')+pair('new');rows[-1]['observation']['query_success']=True;rows[-1]['qualification']['query_correct']=False
  with self.assertRaisesRegex(ValueError,'CURRENT_CORRECTNESS'):Candidate().view(rows,['new'])
  rows=pair('old')+pair('new');rows[-1]['cell_id']='other'
  with self.assertRaisesRegex(ValueError,'CELL_JOIN'):Candidate().view(rows,['new'])
 def test_creation_is_not_invocation_admission(self):
  names=['harsh-new-'+str(i) for i in range(4)]
  intent={'schema_version':1,'block':'calibration','source_freeze_sha256':'a','build_manifest_sha256':'b','function_names':names}
  self.assertFalse(m.validate_creation_intent(intent,frozen_source='a',frozen_build='b',expected_functions=names,previous_functions=['harsh-old'])['invoke_allowed'])
  with self.assertRaisesRegex(RuntimeError,'NATIVE_DEPLOYMENT'):m.invocation_admission()
 def test_reused_function_refuses(self):
  names=['harsh-new-'+str(i) for i in range(4)]
  intent={'schema_version':1,'block':'calibration','source_freeze_sha256':'a','build_manifest_sha256':'b','function_names':names}
  with self.assertRaisesRegex(ValueError,'GENUINELY_NEW'):m.validate_creation_intent(intent,frozen_source='a',frozen_build='b',expected_functions=names,previous_functions=names)
class SuffixRequests(unittest.TestCase):
 def test_actual_bytes_and_spec_config_layer_mismatches(self):
  import tempfile,json,hashlib
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp)
   def put(name,value):
    raw=json.dumps(value,sort_keys=True).encode();(root/name).write_bytes(raw);return {'path':name,'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()}
   config=put('config.json',{'campaign_id':'c','platform_capture':{'mode':'telemetry_api'}})
   freeze=put('freeze.json',{'status':'FROZEN'})
   build=put('build.json',{'source_freeze_sha256':freeze['sha256'],'package_sha256':'a'*64,'telemetry_layer_sha256':'b'*64})
   f={'memory_mb':3072,'function_name':'harsh-new','version':'1','package_sha256':'a'*64}
   cell={'cell_id':'Q6-sf1-m3072-n1','memory_mb':3072,'query':'Q6','scale_factor':1,'target_partitions':1}
   req={'campaign_id':'c','attempt_id':'n','cell_id':cell['cell_id'],'block':'calibration','mode':'fetch_only','spec':{k:cell[k] for k in ('memory_mb','query','scale_factor','target_partitions')},'expected_identities':{'config':config['sha256'],'build':'a'*64,'telemetry':'b'*64}}
   def verify(request):
    ref=put('request.json',request)
    row={'record_type':'DISPATCH','attempt_id':'n','cell_id':cell['cell_id'],'request_path':ref['path'],'request_sha256':ref['sha256'],'deployment_identity':{k:f[k] for k in ('function_name','version','package_sha256')}}
    return m.verify_suffix_requests(root,[row],set(),config_ref=config,freeze_ref=freeze,build_ref=build,deployment_index={'generation':{'worker_package_sha256':'a'*64},'functions':[f]},order=[cell])
   self.assertEqual(verify(req)['verified_suffix_request_ids'],['n'])
   import copy
   bad=copy.deepcopy(req);bad['spec']['memory_mb']=1769
   with self.assertRaisesRegex(ValueError,'REQUEST_SPEC'):verify(bad)
   for field in ('config','telemetry'):
    bad=copy.deepcopy(req);bad['expected_identities'][field]='c'*64
    with self.assertRaisesRegex(ValueError,'REQUEST_BUILD_CONFIG_LAYER'):verify(bad)
if __name__=='__main__':unittest.main()
