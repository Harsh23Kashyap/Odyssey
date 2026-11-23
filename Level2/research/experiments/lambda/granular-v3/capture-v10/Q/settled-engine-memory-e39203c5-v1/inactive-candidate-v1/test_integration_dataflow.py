"""Validate copied executable call sites; mocked policy isolates dataflow only."""
import ast,tempfile,unittest,types,sys
from pathlib import Path
from unittest.mock import Mock,patch
P=Path(__file__).with_name('integration-python');CELL='Q6-sf10-m3072-n2-off';BASE='Q/settled-engine-memory-e39203c5-v1/'
def function(file,name,namespace):
 tree=ast.parse((P/file).read_text());node=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name==name)
 exec(compile(ast.Module(body=[node],type_ignores=[]),str(P/file),'exec'),namespace);return namespace[name]
class DataflowTests(unittest.TestCase):
 def test_effective_map_is_overlay_return_not_constant(self):
  base={'overhead':2291};effective={'overhead':2291,'sentinel':'validated-return'};config={};root=object()
  load=Mock(return_value={'base_allocations':base});overlay=Mock(return_value=(effective,{}))
  fn=function('fresh_qualification_budget_policy.py','recovery_effective_allocations',{'_load_documents':load,'overlay_allocations':overlay})
  self.assertIs(fn(root,config),effective);self.assertIs(overlay.call_args.args[2],base);overlay.assert_called_once_with(root,config,base,{})
 def test_q6_wrapper_uses_predecessor_then_actual_policy_return(self):
  with tempfile.TemporaryDirectory() as directory:
   root=Path(directory);decision=root/BASE/'owner-q6-cap16-approval.json';decision.parent.mkdir(parents=True);decision.touch()
   contract={'ledger_baselines':{b:{'approved_cells':[],'baseline_dispatches_by_cell':{},'additional_per_cell':0} for b in ('stress','calibration','overhead')}}
   effective={'overhead':2291,'sentinel':'policy-output'};policy=Mock(return_value=effective);seen=[]
   def apply(root,config,caps,*,effective_allocations):
    self.assertEqual(caps,{CELL:12});self.assertIs(effective_allocations,effective);seen.append(True);return {CELL:16}
   fn=function('fresh_qualification_budget_policy.py','approved_cell_caps',{'Path':Path,'_validate':Mock(return_value=(contract,{})),'_approved_overhead_caps':Mock(return_value={CELL:12}),'recovery_effective_allocations':policy})
   with patch.dict(sys.modules,{'q6_cap16_extension':types.SimpleNamespace(apply_q6_cap16=apply,BASE=BASE)}):result=fn(root,{})
   self.assertEqual(result['overhead'],{CELL:16});self.assertEqual(seen,[True]);policy.assert_called_once_with(root,{})
 def test_n1_wrapper_passes_actual_policy_map_and_other_block_skips(self):
  with tempfile.TemporaryDirectory() as directory:
   root=Path(directory);decision=root/BASE/'owner-unavailable-approval.json';decision.parent.mkdir(parents=True);decision.touch()
   effective={'overhead':2291,'sentinel':'policy-output'};policy=Mock(return_value=effective);capture=Mock(return_value={'named':'disposition'})
   fn=function('q18_unavailable.py','approved_unavailable',{'Path':Path,'approved_off_unavailable':Mock(side_effect=lambda *args:{})})
   modules={'q18_on_unavailable':types.SimpleNamespace(approved_on_unavailable=Mock(side_effect=lambda *args:{})),'q18_n1_unavailable':types.SimpleNamespace(approved_n1_off_unavailable=capture,BASE=BASE),'fresh_qualification_budget_policy':types.SimpleNamespace(recovery_effective_allocations=policy)}
   with patch.dict(sys.modules,modules):
    self.assertEqual(fn(root,{},'overhead',[]),{'named':'disposition'});self.assertIs(capture.call_args.kwargs['effective_allocations'],effective)
    policy.reset_mock();capture.reset_mock();self.assertEqual(fn(root,{},'auxiliary',[]),{});policy.assert_not_called();capture.assert_not_called()
if __name__=='__main__':unittest.main(verbosity=2)
