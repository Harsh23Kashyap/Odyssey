import importlib.util,json,tempfile,unittest,hashlib,os
from pathlib import Path
from unittest.mock import patch
H=Path(__file__).resolve().parent;sp=importlib.util.spec_from_file_location('batchinstaller',H/'install_exact_batch.py');m=importlib.util.module_from_spec(sp);sp.loader.exec_module(m);R=next(p for p in H.parents if(p/'python/record_command.py').is_file())
class Installer(unittest.TestCase):
 def test_real_absent_consent_fail_closed(self):
  with self.assertRaisesRegex(ValueError,'ACTUAL_OWNER_CONSENT_REQUIRED'):m.consent(R,None)
 def test_preserved_library_hash_and_shortwrite_loop(self):
  lib=m.loadlib(R);out=[]
  def short(fd,data):n=min(2,len(data));out.append(bytes(data[:n]));return n
  with patch.object(lib.os,'write',short):lib.write_all(1,b'abcdefg')
  self.assertEqual(b''.join(out),b'abcdefg')
 def test_finite_named_paths_no_engine_or_arbitrary_controller(self):
  self.assertEqual(len(m.REQUIRED),7);self.assertEqual(m.CAP_CODE,{'python/readiness_budget_epoch_admission.py','python/readiness_cell_cap_extension.py','python/readiness_budget_epoch_policy.py','python/local_native_qualification_compatibility.py','tests/test_readiness_budget_epoch_admission.py','tests/test_readiness_budget_epoch_policy.py'});self.assertNotIn('src/lib.rs',m.REQUIRED|m.CAP_CODE);self.assertNotIn('python/campaign.py',m.REQUIRED|m.CAP_CODE)
 def test_tampered_root_manifest_ref_refuses_before_writes(self):
  with tempfile.TemporaryDirectory()as d:
   r=Path(d).resolve();(r/'m.json').write_bytes(b'{}');ref={'path':'m.json','bytes':2,'sha256':'0'*64}
   with self.assertRaisesRegex(ValueError,'REFERENCE_DRIFT'):m.verify(r,ref,ref)
   self.assertEqual((r/'m.json').read_bytes(),b'{}')
 def test_symlink_ancestor_refuses(self):
  with tempfile.TemporaryDirectory()as d:
   r=Path(d);(r/'actual').mkdir();(r/'alias').symlink_to(r/'actual',target_is_directory=True)
   with self.assertRaisesRegex(ValueError,'SYMLINK'):m.safe(r,'alias/file')
 def test_preserved_authority_actual_sha(self):self.assertEqual(hashlib.sha256((R/m.OLD_AUTH).read_bytes()).hexdigest(),m.OLD_SHA)
if __name__=='__main__':unittest.main()
