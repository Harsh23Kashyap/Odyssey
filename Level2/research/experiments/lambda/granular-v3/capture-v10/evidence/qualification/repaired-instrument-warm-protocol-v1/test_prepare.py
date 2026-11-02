import unittest,ast
from pathlib import Path
from unittest.mock import patch
import prepare,build_probe

class BindingTests(unittest.TestCase):
 def test_binds_current_freeze_manifest_binaries_and_probe_sources(self):
  plan=prepare.make_plan()
  self.assertEqual(plan['source_freeze']['sha256'],'0f600b9cf95860030e78cbe7e6185b48375ae82c8960982322393a0e19f6c039')
  self.assertEqual(plan['current_binaries']['helper']['sha256'],'8fbd1ad2b3e62b2ce728d6b416e423027529eacc7b89f10786154b59305bd1e9')
  self.assertEqual(plan['current_binaries']['launcher']['sha256'],'171b69ce291245c2585ee45546f4e2e77bdbced1dd27a58ad0c16190d269989b')
  self.assertEqual([x['path'] for x in plan['current_probe_sources']],['src/bin/remote_trace_session.rs','src/bin/worker_remote_trace.rs','src/worker_chunk_ipc.rs'])
  self.assertEqual(plan['fixed_envelope']['checks'],{'warm20_driver_max_rounds':True,'worker_heap_16_mib':True,'launcher_40_mib':True,'ipc_chunk_cap_8_mib':True,'fixture_100ms_sampling_interval':True,'producer_wait_max_100ms':True,'session_producer_wait_max_100ms':True})
  e=plan['fixed_envelope'];self.assertEqual(e['remaining_headroom_bytes'],8*1024*1024);self.assertEqual(e['worker_ipc_chunk_cap_bytes'],8*1024*1024);self.assertEqual(e['total_budget_bytes'],64*1024*1024)
 def test_matrix_and_failures_are_explicit_separate_runs(self):
  plan=prepare.make_plan()
  self.assertEqual([(x['trace_mode'],x['warm_rounds'],x['fresh_process_jobs']) for x in plan['execution_matrix']],[('on',20,2),('off',20,2)])
  self.assertEqual(len(plan['scenario_jobs']),8);self.assertTrue(all(j['one_guarded_job_per_scenario'] and j['max_runtime_seconds']<=1800 for j in plan['scenario_jobs']))
  self.assertEqual([x['case'] for x in plan['separate_failure_teardown'] ],['trace_cap','collector_sink_failure'])
  self.assertTrue(all(x['fresh_process'] for x in plan['separate_failure_teardown']))
  self.assertFalse(plan['scope']['build']);self.assertFalse(plan['scope']['vm_boot'])
  paths=plan['fixture_sources'];self.assertTrue(any(p.endswith('source/pressure_fixture.py') for p in paths));self.assertTrue(any(p.endswith('source/warm_protocol_probe.rs') for p in paths))
  ast.parse((prepare.OUT/'source/pressure_fixture.py').read_text())
  self.assertIn('args.trace_mode == "off"',(prepare.OUT/'source/pressure_fixture.py').read_text())
  fixture=(prepare.OUT/'source/pressure_fixture.py').read_text();probe=(prepare.OUT/'source/warm_protocol_probe.rs').read_text()
  self.assertIn('if enabled {let ctx=trace.context();',probe)
  self.assertIn('TraceFault::TraceCap',probe);self.assertIn('TraceFault::CollectorSinkFailure',probe)
  self.assertIn('worker_remote_trace::RemoteTrace::begin_with_fault',probe)
  self.assertIn('"--trace-mode", args.trace_mode',fixture);self.assertIn('if args.fresh_process: probe_command.append("--fresh-process")',fixture)
  self.assertIn('"helper_teardown_complete"',fixture);self.assertIn('"partial_evidence_retained"',fixture)
 def test_stale_build_binding_fails_closed(self):
  with patch.object(prepare,'EXPECTED_BUILD','0'*64):
   with self.assertRaisesRegex(ValueError,'CURRENT_FREEZE_OR_BUILD_MANIFEST_CHANGED'):prepare.make_plan()
 def test_probe_build_driver_prepares_exact_offline_command_without_building(self):
  import tempfile,json
  with tempfile.TemporaryDirectory() as d:
   receipt=build_probe.prepare_build(Path(d)/'prepared')
   self.assertFalse(receipt['build_executed']);self.assertFalse(receipt['vm_started']);self.assertFalse(receipt['cloud_access'])
   self.assertIn('--offline',receipt['command']);self.assertIn('--locked',receipt['command']);self.assertIn('--compiler',receipt['command'])
   self.assertTrue((Path(d)/'prepared/probe/src/main.rs').is_file())
   lock=(Path(d)/'prepared/probe/Cargo.lock').read_text()
   self.assertIn('name = "supplemental-current-warm-protocol-probe"',lock)

if __name__=='__main__':unittest.main(verbosity=2)
