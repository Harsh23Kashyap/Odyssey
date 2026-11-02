import importlib.util
from pathlib import Path
import unittest
P=Path(__file__).with_name('prepare_guest.py')
spec=importlib.util.spec_from_file_location('prepare_guest',P);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
class GuestPreparationTests(unittest.TestCase):
 def test_current_real_paths_hashes_and_matrix(self):
  p=m.build_plan()
  self.assertEqual(p['status'],'PREPARATION_SOURCE_ONLY_NOT_STAGED_NOT_LAUNCHED')
  self.assertEqual(p['job_count'],8)
  self.assertEqual(p['bindings']['probe']['sha256'],m.EXPECTED['probe'])
  self.assertEqual(p['bindings']['helper']['sha256'],m.EXPECTED['helper'])
  self.assertEqual(p['bindings']['launcher']['sha256'],m.EXPECTED['launcher'])
  self.assertEqual(p['bindings']['al2023_tar']['sha256'],m.EXPECTED['al2023'])
  self.assertEqual(p['guest']['network'],'none')
 def test_mode_and_fault_command_contracts(self):
  on=m.command('on',20);self.assertEqual(on[on.index('--trace-mode')+1],'on');self.assertEqual(on[on.index('--rounds')+1],'20')
  off=m.command('off',20);self.assertEqual(off[off.index('--trace-mode')+1],'off')
  fresh=m.command('off',1,True);self.assertIn('--fresh-process',fresh);self.assertEqual(fresh[fresh.index('--rounds')+1],'1')
  self.assertEqual(m.command('on',1,True,'trace_cap')[m.command('on',1,True,'trace_cap').index('--fault-case')+1],'trace_cap')
  coll=m.command('on',1,True,'collector_sink_failure');self.assertEqual(coll[coll.index('--fault-case')+1],'collector_sink_failure')
  with self.assertRaises(ValueError):m.command('on',20,True,'trace_cap')
if __name__=='__main__':unittest.main()
