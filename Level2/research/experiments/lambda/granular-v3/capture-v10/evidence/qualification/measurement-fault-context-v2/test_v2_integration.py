"""Combined-package source-origin and CLI-boundary regressions."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
sys.path.insert(0,str(HERE))
import fault_case_protocol
import fault_supervisor
import prepare_fault_baseline
import prepare_measurement_baseline
class CombinedPackage(unittest.TestCase):
 def test_integrated_modules_and_static_policy_have_exact_v2_origins(self):
  for module,name in ((fault_case_protocol,'fault_case_protocol.py'),(fault_supervisor,'fault_supervisor.py'),(prepare_fault_baseline,'prepare_fault_baseline.py'),(prepare_measurement_baseline,'prepare_measurement_baseline.py')):
   self.assertEqual(Path(module.__file__).resolve(),HERE/name)
  source=json.loads((HERE/'fault-source-protocol.json').read_bytes())
  self.assertEqual(fault_case_protocol.POLICY,source['case_error_policy'])
  index=json.loads((HERE/'context-index.json').read_bytes())
  for name in ('fault_case_protocol.py','fault_supervisor.py','prepare_fault_baseline.py'):
   raw=(HERE/name).read_bytes();self.assertEqual(index['files'][name]['sha256'],hashlib.sha256(raw).hexdigest())
 def test_clean_unmasked_cli_resolves_sibling_modules_without_production_imports(self):
  env={k:v for k,v in os.environ.items() if k!='PYTHONPATH'}
  result=subprocess.run([sys.executable,str(HERE/'fault_supervisor.py'),'--help'],cwd=ROOT,env=env,capture_output=True,text=True,timeout=15)
  self.assertEqual(result.returncode,0,result.stderr)
  self.assertIn('FAULTS_ONE_ATTEMPT_ONLY', (HERE/'fault_supervisor.py').read_text())
  self.assertIn('--baseline-sha',result.stdout)
  self.assertNotIn('campaign.py',result.stderr)
if __name__=='__main__':unittest.main()
