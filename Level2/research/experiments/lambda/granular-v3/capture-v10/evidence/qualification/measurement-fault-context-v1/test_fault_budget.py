import pathlib,tempfile,sys,unittest
from unittest.mock import patch
ROOT=pathlib.Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'python'))
import controller,budget_adapter
from fault_contract import FaultGuardError
class BudgetTests(unittest.TestCase):
 def test_absent_reserve_zero_exact_other_counts_and_existing_never_read(self):
  for exists in(False,True):
   with self.subTest(exists=exists),tempfile.TemporaryDirectory()as tmp:
    root=pathlib.Path(tmp).resolve();reserve=controller.ledger_path(root,'reserve')
    if exists:reserve.parent.mkdir(parents=True);reserve.write_bytes(b'NEVER OPEN THIS CONTENT')
    cfg={'attempt_ceiling':15584,'blocks':{'reserve':{'cells':1,'cap':1},'faults':{'cells':16,'cap':1}}};countpaths=[]
    def count(p):
     self.assertNotEqual(p,reserve);countpaths.append(p);return 3
    with patch.object(controller,'_dispatch_count',side_effect=count),patch.object(controller,'assert_readable',side_effect=AssertionError('must not access reserve')),patch.object(controller,'append_jsonl',side_effect=AssertionError('must not log reserve access')),patch.object(controller,'_auditor_session_dispatch_count',return_value=2),patch.object(controller,'_auditor_job_assignment_rows',return_value=[]),patch.object(controller,'shared_allocations',side_effect=lambda r,c,a,cs:(a,{})):
     fn=budget_adapter.load(controller)
     if exists:
      with self.assertRaisesRegex(FaultGuardError,'RESERVE_LEDGER_EXISTS'):fn(root,cfg)
      self.assertEqual(countpaths,[])
     else:
      result=fn(root,cfg);self.assertEqual(result['total_dispatches'],5);self.assertEqual(result['blocks']['reserve']['dispatches'],0);self.assertEqual(result['blocks']['faults']['dispatches'],3)
if __name__=='__main__':unittest.main()
