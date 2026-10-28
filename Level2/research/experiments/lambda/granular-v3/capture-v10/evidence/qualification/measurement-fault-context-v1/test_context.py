from pathlib import Path
import contextlib,hashlib,importlib.util,json,sys,tempfile,types,unittest
from unittest.mock import patch
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2];sys.path.insert(0,str(HERE));sys.path.insert(0,str(ROOT/'python'))
def load(n,file):
 spec=importlib.util.spec_from_file_location(n,HERE/file);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
scope=load('scoped_current','postresponse_scope.py');measure=load('measure_current','measurement_supervisor.py');fault=load('fault_current','fault_supervisor.py');contract=load('context_current','context_contract.py');builder=load('builder_current','prepare_measurement_baseline.py')
class Context(unittest.TestCase):
 def test_pending_before_import_and_unchanged_caps(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d).resolve();path=root/'pending.json';path.write_text('{}')
   with patch.object(measure,'HERE',root),patch.object(measure,'load',side_effect=AssertionError('must not import')):
    with self.assertRaisesRegex(measure.GuardError,'BASELINE_PENDING'):measure.MeasurementSupervisor(root,path,measure.sha(path))
   with patch.object(fault,'HERE',root):
    with self.assertRaisesRegex(Exception,'PENDING'):fault.Supervisor(root,path,fault.sha(path))
  self.assertEqual(measure.BLOCKS,{'calibration':{'cap':8,'cells':48,'conditioning':2,'retained':3,'seed':3103},'overhead':{'cap':8,'cells':320,'conditioning':2,'retained':3,'seed':3104}});self.assertEqual(measure.ALLOCATIONS,{'calibration':634,'overhead':2291});self.assertEqual(fault.REQUIRED_GATES,{'readiness','platform-readiness','stress','platform-stress','calibration','platform-calibration','overhead','platform-overhead','deploy','operator-mapping'})
 def test_transport_phase_scope_exact_fault_calibration_overhead(self):
  root=ROOT
  for block in ('faults','calibration','overhead'):self.assertEqual(scope.selection(['--root',str(root),block,'--limit','1'],root),(block,1))
  for block in ('stress','readiness','auxiliary','discovery','confirmation','reserve'):
   with self.assertRaises(Exception):scope.selection(['--root',str(root),block,'--limit','1'],root)
 def test_adapters_use_current_real_source_pins_and_child_attribution(self):
  for n in ('measurement_adapter.py','fault_adapter.py'):
   m=load(n.replace('.','_'),n);self.assertEqual(m.DNS_ADAPTER,str(HERE.relative_to(ROOT)/'transport_entrypoint.py'));self.assertEqual(m.DNS_ADAPTER_SHA256,hashlib.sha256((HERE/'transport_entrypoint.py').read_bytes()).hexdigest());self.assertEqual(m.CAMPAIGN_SHA256,hashlib.sha256((ROOT/'python/campaign.py').read_bytes()).hexdigest());self.assertEqual(m.ARCHIVE_CLIENT_SHA256,hashlib.sha256((ROOT/'python/archive_auditor_session.py').read_bytes()).hexdigest());self.assertEqual(m.AUDITOR_BINDING_SHA256,hashlib.sha256((ROOT/'python/archive_auditor_binding.json').read_bytes()).hexdigest())
 def test_builder_publishes_pending_in_same_package_as_constructor(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d).resolve();pkg=root/'package';pkg.mkdir();value={'status':'PENDING_ROOT_REVIEW','reviewer':None,'block':'calibration','expected_counters':{},'preparation':{'attempt_allowance':8}}
   with patch.object(builder,'HERE',pkg):result=builder.publish(root,pkg/'pending.json',value)
   self.assertEqual(result['status'],'PENDING_ROOT_REVIEW');self.assertEqual(json.loads((pkg/'pending.json').read_bytes())['reviewer'],None)
   with patch.object(builder,'HERE',pkg),self.assertRaises(RuntimeError):builder.publish(root,pkg/'pending.json',value)
 def test_no_reserve_budget_actual_function_does_not_read_existing_ledger(self):
  import controller
  counter=contract.budget(controller)
  with tempfile.TemporaryDirectory() as d:
   root=Path(d).resolve();cfg={'campaign_id':'fixture','attempt_ceiling':15584,'blocks':{'reserve':{'cells':160,'cap':24}},'related_campaign_roots':[]};p=root/'config/campaign.json';p.parent.mkdir();p.write_text(json.dumps(cfg));ledger=root/'evidence/sealed-reserve/reserve.jsonl';ledger.parent.mkdir(parents=True);ledger.write_bytes(b'PRIVATE_SENTINEL')
   original=Path.read_bytes
   def guarded(path):
    if path==ledger:raise AssertionError('reserve bytes opened')
    return original(path)
   with patch.object(Path,'read_bytes',guarded),self.assertRaisesRegex(Exception,'RESERVE_LEDGER_EXISTS'):counter(root,cfg)
if __name__=='__main__':unittest.main()
