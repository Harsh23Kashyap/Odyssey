"""Actual budget-view classes and installed-policy wrappers; no live state checks."""
import sys
sys.dont_write_bytecode=True
import copy,hashlib,json,tempfile,types,unittest
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2];sys.path[:0]=[str(HERE),str(ROOT/'python')]
import archive,campaign,controller,context_contract,source_hook,cap_policy
import measurement_supervisor as supervisor,prepare_measurement_baseline as builder
class ViewTests(unittest.TestCase):
 def test_two_exact_views_nested_raw_alias_and_unchanged_budget(self):
  for cls,field in [(context_contract.ControllerView,'counter'),(builder.ControllerView,'budget')]:
   counter=lambda root,cfg:{'sentinel':'budget_view_preserved'};view=cls(controller,counter);before=dict(view.__dict__);aliases=[m.verify_sources for m in [archive,campaign,controller]];append=controller.append_jsonl
   with patch.object(source_hook.source_dedup_verifier,'build_verifier',return_value=lambda root:'synthetic'):
    for error in [False,True]:
     try:
      with cap_policy.installed_policy(ROOT,campaign,controller):
       with cap_policy.installed_policy(ROOT,campaign,view):
        self.assertIs(controller.verify_sources,archive.verify_sources);self.assertIs(view.verify_sources,controller.verify_sources);self.assertEqual(view.shared_budget_summary(ROOT,{}),{'sentinel':'budget_view_preserved'})
        if error:raise RuntimeError('fixture')
     except RuntimeError as e:self.assertTrue(error);self.assertEqual(str(e),'fixture')
     self.assertEqual(view.__dict__,before);self.assertEqual([m.verify_sources for m in [archive,campaign,controller]],aliases);self.assertIs(controller.append_jsonl,append)
 def test_arbitrary_view_and_modified_known_method_refused(self):
  class Pretender:
   def __init__(self):self.original=controller
   def __getattr__(self,name):return getattr(self.original,name)
  with self.assertRaisesRegex(ValueError,'UNKNOWN_CONTROLLER_VIEW'):source_hook.canonical_controller(Pretender())
  view=context_contract.ControllerView(controller,lambda *a:None)
  with patch.object(context_contract.ControllerView,'__getattr__',lambda self,name:getattr(self.original,name)):
   with self.assertRaisesRegex(ValueError,'METHOD_CHANGED'):source_hook.canonical_controller(view)
 def test_actual_constructor_context_view_snapshot_lifecycle(self):
  # Real constructor creates the context_contract view and real owner/auditor helpers.
  template=json.loads((HERE/'calibration.pending.json').read_bytes());template.update(status='ROOT_REVIEWED_MEASUREMENT_BASELINE',reviewer='synthetic-only',required_file_pins={'fixture':'a'*64},expected_counters={k:0 for k in ['global_dispatches','shared_block_dispatches','block_dispatches','block_terminals','analysis_dispatches','analysis_terminals']})
  with tempfile.TemporaryDirectory(dir=HERE) as td:
   manifest=Path(td)/'synthetic.json';manifest.write_text(json.dumps(template));obj=supervisor.MeasurementSupervisor(ROOT,manifest,hashlib.sha256(manifest.read_bytes()).hexdigest());self.assertIs(type(obj.controller),context_contract.ControllerView);original_view=dict(obj.controller.__dict__)
   def snapshot(instance):
    self.assertIs(controller.verify_sources,archive.verify_sources);self.assertIs(instance.controller.verify_sources,controller.verify_sources);return {'fixture':True}
   with patch.object(source_hook.source_dedup_verifier,'build_verifier',return_value=lambda root:'synthetic'),patch.object(supervisor.MeasurementSupervisor,'_snapshot',snapshot):
    self.assertEqual(obj.snapshot(),{'fixture':True})
   self.assertEqual(obj.controller.__dict__,original_view);self.assertIsNone(source_hook._OWNED)
 def test_actual_builder_collect_to_snapshot_nested_scope(self):
  # Execute the real collect and snapshot wrappers; isolate file/gate/ledger payloads.
  cfg={'blocks':{'calibration':copy.deepcopy(supervisor.BLOCKS['calibration'])}};counts={'total_dispatches':0,'blocks':{'calibration':{'dispatches':0}}};view=builder.ControllerView(controller,lambda *a:counts)
  fake_campaign=types.SimpleNamespace(require_gate=lambda *a:None,gate_is_current=lambda *a:True)
  fake_owner=types.SimpleNamespace()
  def snapshot(instance):
   self.assertIs(type(instance.controller),builder.ControllerView);self.assertIs(instance.controller.original,controller);self.assertIs(controller.verify_sources,archive.verify_sources);self.assertEqual(instance.controller.shared_budget_summary(ROOT,cfg),counts);return {'terminal':False,'limit':32}
  # collect binds its own source hashes to fixture data, never reads real gates/ledgers.
  aliases=[m.verify_sources for m in [archive,campaign,controller]]
  with patch.object(source_hook.source_dedup_verifier,'build_verifier',return_value=lambda root:'synthetic'),patch.object(controller,'read_records',return_value=[]),patch.object(builder,'source',return_value=HERE/'calibration.pending.json'),patch.object(builder,'sha',return_value='a'*64),patch.object(supervisor.MeasurementSupervisor,'_snapshot',snapshot):
   # real snapshot needs the real campaign module for exact module ownership.
   original_snapshot=supervisor.MeasurementSupervisor.snapshot
   def actual_snapshot(instance):instance.campaign=campaign;return original_snapshot(instance)
   with patch.object(supervisor.MeasurementSupervisor,'snapshot',actual_snapshot):
    with cap_policy.installed_policy(ROOT,campaign,controller):result=builder.collect(ROOT,'calibration',cfg,fake_campaign,view,supervisor,fake_owner)
  self.assertEqual(result['preparation']['attempt_allowance'],32);self.assertEqual([m.verify_sources for m in [archive,campaign,controller]],aliases);self.assertEqual(set(view.__dict__),{'original','budget'})
if __name__=='__main__':unittest.main()
