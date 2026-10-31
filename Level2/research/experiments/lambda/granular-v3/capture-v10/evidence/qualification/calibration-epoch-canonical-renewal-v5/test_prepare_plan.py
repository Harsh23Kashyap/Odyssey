import importlib.util,tempfile,unittest
from pathlib import Path
s=importlib.util.spec_from_file_location("proposal",Path(__file__).with_name("prepare_plan.py"));m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
class ProposalTests(unittest.TestCase):
 def test_installation_ids_refuse_before_native_reads(self):
  for ids in ([],['../escape'],['a'*32,'a'*32],['A'*32]):
   with self.assertRaises(ValueError):m.propose(Path('/not-created'),ids)
 def test_exact_v6_and_current90_pins(self):
  self.assertEqual(m.CONTRACT,'b558249614733d62b2fc8075cf0ae5d13c82b572ff5f8b87ca0135909f466a56')
  self.assertEqual(m.PRIOR,'90f8e7b1b1561cc70328054d12ed8b21a6fc9fcdab35926b46cea62647f1dfbf')
 def test_scope(self):
  with tempfile.TemporaryDirectory() as t:
   old=m.ROOT;m.ROOT=Path(t)
   try:
    for name in ("/tmp/out","evidence/qualification/calibration-canonical-contexts/../escape","other/out"):
     with self.assertRaises(ValueError):m.output_directory(name)
    self.assertFalse(list(Path(t).iterdir()))
   finally:m.ROOT=old
 def test_symlink_and_existing(self):
  with tempfile.TemporaryDirectory() as t:
   old=m.ROOT;m.ROOT=Path(t)
   try:
    base=Path(t)/"evidence/qualification/calibration-canonical-contexts";base.mkdir(parents=True)
    (base/"existing").mkdir();(base/"link").symlink_to(base/"existing",target_is_directory=True)
    for name in ("existing","link/new"):
     with self.assertRaises(ValueError):m.output_directory(str((base/name).relative_to(Path(t))))
   finally:m.ROOT=old
 def test_proposed_status_never_approved(self):
  source=Path(m.__file__).read_text();self.assertIn("PREPARED_EPOCH_CANONICAL_RENEWAL_PLAN_NOT_REVIEWED",source);self.assertNotIn("'ROOT_REVIEWED_EPOCH_CANONICAL_RENEWAL_PLAN'",source)
if __name__=="__main__":unittest.main()
