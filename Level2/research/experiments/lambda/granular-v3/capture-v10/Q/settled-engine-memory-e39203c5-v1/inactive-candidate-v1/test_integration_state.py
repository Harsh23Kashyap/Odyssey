"""Exercise actual copied controller state logic without imports, I/O or AWS."""
import ast,unittest
from pathlib import Path
from collections import Counter
p=Path(__file__).with_name('integration-python')/'controller.py'
tree=ast.parse(p.read_text());nodes=[n for n in tree.body if isinstance(n,(ast.ClassDef,ast.FunctionDef)) and n.name in ('CellState','cell_terminal_states')]
ns={'Counter':Counter};exec(compile(ast.Module(body=nodes,type_ignores=[]),str(p),'exec'),ns)
CellState=ns['CellState'];terminal=ns['cell_terminal_states'];Q6='Q6-sf10-m3072-n2-off';N1='Q18-sf10-m1769-n1-off'
def pair(cell,number,cohort):
 aid=str(number);return [{'record_type':'DISPATCH','attempt_id':aid,'cell_id':cell},{'record_type':'OUTCOME','attempt_id':aid,'cell_id':cell,'cohort':cohort,'qualification':{'benchmark_eligible':cohort!='excluded'},'observation':{'process_uuid':'worker1','lifecycle':'warm'}}]
def baseline():
 return [r for i,c in enumerate(['excluded']+['conditioning']*9+['retained']*2) for r in pair(Q6,i,c)]
class IntegrationStateTests(unittest.TestCase):
 def setUp(self):self.control={'cap':8,'conditioning':2,'retained':3,'approved_cell_caps':{Q6:16}}
 def test_cap16_allows_missing_third_then_stops(self):
  rows=baseline();self.assertTrue(CellState(self.control,rows,cell_id=Q6).can_dispatch())
  rows+=pair(Q6,12,'retained');state=CellState(self.control,rows,cell_id=Q6)
  self.assertEqual(len(state.dispatches),13);self.assertEqual(state.retained,3);self.assertFalse(state.can_dispatch())
 def test_all_failures_still_charge_absolute16(self):
  rows=baseline()+[r for i in range(12,16) for r in pair(Q6,i,'excluded')];state=CellState(self.control,rows,cell_id=Q6)
  self.assertEqual(len(state.dispatches),16);self.assertEqual(state.retained,2);self.assertFalse(state.can_dispatch())
 def test_unavailable_preserves_three_excluded(self):
  rows=[r for i in range(3) for r in pair(N1,i,'excluded')];d={N1:{'charged_attempts':3}}
  result=terminal(self.control,[{'cell_id':N1}],rows,unavailable_controls=d)[N1]
  self.assertEqual(result['terminal_status'],'REVIEWED_CAPTURE_UNAVAILABLE');self.assertEqual(result['retained'],0);self.assertEqual(result['attempts'],3)
 def test_future_named_cell_attempt_invalidates_disposition(self):
  rows=[r for i in range(4) for r in pair(N1,i,'excluded')]
  with self.assertRaisesRegex(ValueError,'STATE_CONTRADICTION'):terminal(self.control,[{'cell_id':N1}],rows,unavailable_controls={N1:{'charged_attempts':3}})
if __name__=='__main__':unittest.main(verbosity=2)
