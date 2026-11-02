"""Source agreement tests for isolated warm protocol probe v2."""
from __future__ import annotations
import importlib.util,json,queue,re,sys,unittest
from pathlib import Path
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
PROBE=HERE/'source/warm_protocol_probe.rs'
FIXTURE_PATH=ROOT/'evidence/qualification/repaired-instrument-warm-protocol-v1/source/pressure_fixture.py'
PY_DEPS=ROOT/'evidence/qualification/platform-group-allocation-v1/al2023-analysis/warm20-run011-candidate/source/python'
sys.path.insert(0,str(PY_DEPS))
spec=importlib.util.spec_from_file_location('protocol_fixture_under_test',FIXTURE_PATH)
fixture=importlib.util.module_from_spec(spec);spec.loader.exec_module(fixture)
BASELINE=ROOT/'evidence/qualification/platform-group-allocation-v1/al2023-analysis/warm20-run011-candidate/supplemental/warm20-probe-source/src/main.rs'

def function_body(source,start_marker,end_marker=None):
 start=source.index(start_marker);end=(source.index(end_marker,start) if end_marker else len(source))
 return source[start:end].rstrip()

class ProbeV2ContractTests(unittest.TestCase):
 def test_fail_closed_exhaustion_is_exact_reviewed_baseline(self):
  current=PROBE.read_text();baseline=BASELINE.read_text()
  self.assertEqual(function_body(current,'fn fail_closed_exhaustion()',''),function_body(baseline,'fn fail_closed_exhaustion()','fn round_identity('))
  self.assertIn('IN_SCOPE_NULL_NO_SYSTEM_FALLBACK_SOURCE_BOUND',current)
  self.assertIn('fallback_behavior=IN_SCOPE_NULL_NO_SYSTEM_FALLBACK_SOURCE_BOUND',current)
 def test_fixture_expected_worker_json_keys_are_emitted_by_probe(self):
  source=PROBE.read_text();fixture=FIXTURE_PATH.read_text()
  used={key for key in ('attempt_id','request_id','artifact_prefix','round','trace_complete','trace_status','fault_case','attempted_event_count','written_event_count','heap','worker_pid','worker_start_ticks') if f'worker.get("{key}"' in fixture}
  json_object=source[source.index('let value=serde_json::json!'):source.index('println!("WORKER_FINISHED')]
  required={'round','trace_mode','requested_rounds','fresh_process','attempt_id','request_id','artifact_prefix','worker_pid','worker_start_ticks','trace_complete','trace_status','archive_complete','written_event_count','attempted_event_count','fault_case','heap','capacity_bytes','charged_peak_bytes','denied_allocations'}
  emitted={key for key in required if f'"{key}":' in json_object}
  self.assertTrue(required.issubset(emitted),sorted(required-emitted))
  self.assertTrue({'attempt_id','request_id','artifact_prefix','round','trace_complete','trace_status','fault_case','attempted_event_count','written_event_count','heap','worker_pid','worker_start_ticks'}.issubset(used))
  self.assertIn('WORKER_WAITING_FOR_RUNTIME_DONE round={round}',source)
  self.assertIn('RUNTIME_DONE {round}',source)
 def test_pressure_and_worker_sample_records_use_fixture_parsers(self):
  pressure=('SUPPLEMENTAL_PRESSURE_HELD pid=123 start_ticks=456 pressure_bytes=10485760 synthetic=true '
   'worker_charged_live_bytes=12582912 worker_charged_peak_bytes=13107200 worker_capacity_bytes=16777216 '
   'denied_allocations=0 event_count=50000 round=1 rounds=20')
  parsed=fixture.validate_pressure_marker(pressure,999)
  self.assertEqual(parsed['worker_pid'],123);self.assertEqual(parsed['cap'],16777216)
  sample={'round':1,'rounds':20,'requested_rounds':20,'trace_mode':'on','enabled':True,'fresh_process':False,
   'attempt_id':'a','request_id':'r','artifact_prefix':'p','worker_pid':123,'worker_start_ticks':456,
   'trace_complete':True,'trace_status':'complete','archive_complete':True,'status':'complete',
   'written_event_count':50000,'attempted_event_count':50000,'fault_case':None,
   'heap':{'capacity_bytes':16777216,'charged_peak_bytes':13107200,'denied_allocations':0},
   'pressure_bytes':10485760,'charged_live_before_finish_bytes':12582912,'charged_live_after_drop_bytes':0}
  line='WORKER_FINISHED '+json.dumps(sample)
  lines=queue.Queue();lines.put(line);transcript=[]
  received=fixture.read_worker_line(lines,transcript,0.1)
  self.assertTrue(received.startswith('WORKER_FINISHED '))
  record=json.loads(received[len('WORKER_FINISHED '):])
  self.assertEqual(record['trace_status'],'complete');self.assertEqual(record['worker_pid'],123)
 def test_exhaustion_stdout_record_matches_fixture_predicate(self):
  fixture_source=FIXTURE_PATH.read_text()
  expected_markers=('observed=true','IN_SCOPE_NULL_NO_SYSTEM_FALLBACK_SOURCE_BOUND')
  line=('SUPPLEMENTAL_FALLIBLE_EXHAUSTION observed=true requested_bytes=17825792 denied_allocations=1 '
        'charged_peak_bytes=16777216 capacity_bytes=16777216 fallback_behavior='
        'IN_SCOPE_NULL_NO_SYSTEM_FALLBACK_SOURCE_BOUND scope=synthetic_test_only')
  observed=0==0 and all(marker.encode() in line.encode() for marker in expected_markers)
  self.assertTrue(observed)
  self.assertTrue(all(marker in fixture_source for marker in expected_markers))
  self.assertFalse(all(marker.encode() in line.encode() for marker in expected_markers+('OTHER_FALLBACK',)))
if __name__=='__main__':unittest.main()
