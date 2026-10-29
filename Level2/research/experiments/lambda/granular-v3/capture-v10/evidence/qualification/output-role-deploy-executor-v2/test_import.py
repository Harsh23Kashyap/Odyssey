import sys
sys.dont_write_bytecode=True
import json,subprocess,unittest
from pathlib import Path
class Test(unittest.TestCase):
 def test_fresh_isolated_process_real_import_and_metadata(self):
  result=subprocess.run([sys.executable,'-I',str(Path(__file__).with_name('offline_import_probe.py'))],capture_output=True,text=True,check=True)
  value=json.loads(result.stdout);self.assertEqual(value['status'],'FRESH_ACTUAL_IMPORT_AND_METADATA_PASS');self.assertEqual(value['aws_imports'],0);self.assertTrue(value['foreign_modules_restored'])
if __name__=='__main__':unittest.main()
