import hashlib,importlib.util,pathlib,sys,unittest
from unittest.mock import patch
HERE=pathlib.Path(__file__).resolve().parent
class PendingTests(unittest.TestCase):
 def test_all_pending_baselines_refuse_before_production_import(self):
  for script,cls,names in [('stress_supervisor.py','StressSupervisor',['baseline.pending.json']),('measurement_supervisor.py','MeasurementSupervisor',['calibration.pending.json','overhead.pending.json'])]:
   spec=importlib.util.spec_from_file_location('pending_'+cls,HERE/script);mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
   for name in names:
    p=HERE/name;h=hashlib.sha256(p.read_bytes()).hexdigest();seen=[];original=__import__
    def guarded(name,*a,**kw):
     if name in ('campaign','controller','boto3','qualification'):seen.append(name);raise AssertionError('production import before admission')
     return original(name,*a,**kw)
    with patch('builtins.__import__',side_effect=guarded),self.assertRaisesRegex(RuntimeError,'PENDING_ROOT_REVIEW'):
     getattr(mod,cls)(HERE.parents[2],p,h)
    self.assertEqual(seen,[])
