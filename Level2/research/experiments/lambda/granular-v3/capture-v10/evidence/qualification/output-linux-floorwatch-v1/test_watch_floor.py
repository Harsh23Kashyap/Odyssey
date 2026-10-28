import importlib.util,unittest,subprocess
from pathlib import Path
from unittest.mock import Mock,patch
P=Path(__file__).with_name('watch_floor.py');s=importlib.util.spec_from_file_location('watch_test',P);m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
class Tests(unittest.TestCase):
 def test_threshold_requests_owned_qmp_and_retains_abort(self):
  proc=Mock();proc.pid=12345;proc.poll.side_effect=[None,None];proc.wait.return_value=0;guard=Mock()
  result=m.monitor(proc,'/tmp/owned.sock',guard,read_free=lambda:m.FLOOR+10,sleep=lambda _:None)
  self.assertEqual(result['status'],'STOPPED_DISK_HEADROOM');guard.qmp_command.assert_called_once_with('/tmp/owned.sock','quit');self.assertEqual(result['samples'],1)
 def test_unresponsive_qmp_escalates_only_owned_group(self):
  proc=Mock();proc.pid=12345;proc.wait.side_effect=[subprocess.TimeoutExpired('fake',1),-9];guard=Mock();guard.qmp_command.side_effect=ConnectionError()
  with patch.object(m.os,'killpg')as kill:
   result=m.stop_owned(proc,'/tmp/owned.sock',guard)
  kill.assert_called_once_with(12345,m.signal.SIGKILL);self.assertEqual(result['qmp_error_class'],'ConnectionError');self.assertTrue(result['owned_process_group_killed'])
 def test_normal_exit_does_not_request_termination(self):
  proc=Mock();proc.poll.side_effect=[None,0];proc.wait.return_value=0;guard=Mock()
  result=m.monitor(proc,'/tmp/owned.sock',guard,read_free=lambda:m.FLOOR+2*m.MARGIN,sleep=lambda _:None)
  self.assertEqual(result['status'],'OWNED_GUARD_EXITED_NOT_GUEST_RESULT');guard.qmp_command.assert_not_called()
 def test_monitor_error_stops_owned_process_and_propagates(self):
  proc=Mock();proc.poll.return_value=None;proc.wait.return_value=0;guard=Mock()
  with self.assertRaises(OSError):m.monitor(proc,'/tmp/owned.sock',guard,read_free=Mock(side_effect=OSError()),sleep=lambda _:None)
  guard.qmp_command.assert_called_once()
if __name__=='__main__':unittest.main()
