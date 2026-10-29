import sys
sys.dont_write_bytecode=True
import subprocess,tempfile,unittest
from pathlib import Path
import prepare_vm as p
class Test(unittest.TestCase):
 def test_guest_script_no_network_and_synthetic_only(self):
  s=p.guest_script('image.tar');self.assertIn('--network=none',s);self.assertIn('--memory=2g --cpus=2',s);self.assertIn('GRANULAR_LOCAL_T_WITNESS_ROOT',s);self.assertNotIn('telemetry-extension',s);self.assertNotIn('lambda',s.lower())
  with tempfile.TemporaryDirectory() as td:
   f=Path(td)/'script.sh';f.write_text(s);subprocess.run(['bash','-n',str(f)],check=True)
 def test_all_candidate_python_compiles(self):
  for path in Path(__file__).parent.glob('*.py'):compile(path.read_bytes(),str(path),'exec')
 def test_original_guard_assets_and_floor(self):
  self.assertEqual(p.FLOOR,32*1024**3);self.assertEqual(p.PINS['guard'],'f9e90f4c8cdfc035c4a10227dbd26f2a943fd71fe0757a6c403ef351c687d2f7');self.assertEqual(p.PINS['binary'],'4afe5b44d4b151a1d35875ada8ad74dc1ee7bdc237b055418552f550d0e55cb3')
if __name__=='__main__':unittest.main()
