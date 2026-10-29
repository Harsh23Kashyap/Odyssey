import sys
sys.dont_write_bytecode=True
import ast,importlib.util,unittest
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('safeids_watch',HERE/'watch_floor.py');w=importlib.util.module_from_spec(spec);spec.loader.exec_module(w)
class Test(unittest.TestCase):
 def test_unchanged_owned_monitor_and_guards(self):
  original=HERE.parent/'output-linux-floorwatch-local32-v1/watch_floor.py'
  def function(path,name):return ast.dump(next(n for n in ast.parse(path.read_text()).body if isinstance(n,ast.FunctionDef) and n.name==name),include_attributes=False)
  for name in ('monitor','stop_owned'):self.assertEqual(function(original,name),function(HERE/'watch_floor.py',name))
  self.assertEqual(w.FLOOR,32*1024**3);self.assertEqual(w.MARGIN,1024**3);self.assertEqual(w.GUARD_SHA,'f9e90f4c8cdfc035c4a10227dbd26f2a943fd71fe0757a6c403ef351c687d2f7');self.assertIn('safeids-v1/guest-run-r1',str(w.WORK));self.assertEqual(w.sha(HERE/'review_prepared_vm.py'),w.REVIEW_SOURCE_SHA)
 def test_review_hash_required_before_actual_reads(self):
  with patch.object(w,'sha',side_effect=AssertionError('must not read')):
   with self.assertRaisesRegex(ValueError,'REVIEW_SHA_REQUIRED'):w.validate('PENDING')
 def test_owned_monitor_stops_at_same_threshold(self):
  class Proc:
   def poll(self):return None
   def wait(self):return 0
  with patch.object(w,'stop_owned',return_value={'owned':True}) as stop:
   r=w.monitor(Proc(),'synthetic-qmp',object(),read_free=lambda:w.FLOOR,sleep=lambda n:None)
  self.assertEqual(r['status'],'STOPPED_DISK_HEADROOM');stop.assert_called_once()
if __name__=='__main__':unittest.main()
