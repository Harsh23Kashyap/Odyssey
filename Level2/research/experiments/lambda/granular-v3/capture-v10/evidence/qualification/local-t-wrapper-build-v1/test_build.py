import sys
sys.dont_write_bytecode=True
import unittest
from unittest.mock import patch
import build_wrapper as b
class Test(unittest.TestCase):
 def test_monitor_local32_stop_owned(self):
  class Proc:
   def poll(self):return None
   def wait(self):return -15
  with patch.object(b,'stop') as stop:
   code,minimum,stopped=b.watch(Proc(),lambda:b.FLOOR,sleep=lambda _:None)
  self.assertTrue(stopped);self.assertEqual(minimum,b.FLOOR);stop.assert_called_once()
 def test_success_monitor_and_no_guest_or_invocation(self):
  class Proc:
   def poll(self):return 0
   def wait(self):return 0
  self.assertEqual(b.watch(Proc(),lambda:b.FLOOR+b.MARGIN),(0,b.FLOOR+b.MARGIN,False));self.assertEqual(b.NAME,'synthetic-local-t-stream-witness')
 def test_context_pin_and_readonly_default(self):
  self.assertEqual(b.sha(b.RELEASE),b.RELEASE_SHA);self.assertEqual(b.sha(b.PREPARER),b.PREPARER_SHA)
  with patch.object(sys,'argv',['build_wrapper.py','--output','unused']),patch.object(b,'execute',side_effect=AssertionError('build forbidden')):b.main()
if __name__=='__main__':unittest.main()
