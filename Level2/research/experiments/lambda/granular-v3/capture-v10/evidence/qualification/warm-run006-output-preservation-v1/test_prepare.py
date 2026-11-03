from pathlib import Path
import importlib.util
import sys
import unittest
import os
import tempfile


HERE=Path(__file__).resolve().parent
policy_spec=importlib.util.spec_from_file_location("run006_completion_policy",HERE/"completion_policy.py")
policy=importlib.util.module_from_spec(policy_spec)
policy_spec.loader.exec_module(policy)
spec=importlib.util.spec_from_file_location("run006_prepare",HERE/"prepare.py")
prepare=importlib.util.module_from_spec(spec)
sys.modules[spec.name]=prepare
spec.loader.exec_module(prepare)

class InventoryPreparationTests(unittest.TestCase):
 def test_actual_hash_manifest_is_exactly_430_unique_safe_paths(self):
  rows=prepare.parse_legacy_manifest(prepare.LEGACY.read_bytes())
  self.assertEqual(len(rows),430)
  self.assertIn("scenario/on-warm20/capture/report.json",rows)
  self.assertNotIn("artifact-hashes.tsv",rows)
  self.assertNotIn("results-copy-status.json",rows)

 def test_path_set_requires_two_explicit_unlisted_sidecars(self):
  base={f"capture/{i}" for i in range(prepare.EXPECTED_FILES)}
  legacy={f"capture/{i}":"a"*64 for i in range(prepare.EXPECTED_FILES)}
  expected=base|{"artifact-hashes.tsv","results-copy-status.json"}
  self.assertTrue(prepare.validate_path_set(expected,legacy))
  with self.assertRaisesRegex(ValueError,"SOURCE_PATH_SET"):
   prepare.validate_path_set(expected-{"results-copy-status.json"},legacy)
  with self.assertRaisesRegex(ValueError,"SOURCE_PATH_SET"):
   prepare.validate_path_set(expected|{"unreviewed.bin"},legacy)

 def test_member_identity_rejects_replacement_even_with_same_bytes(self):
  with tempfile.TemporaryDirectory() as td:
   path=Path(td)/"member.bin"; replacement=Path(td)/"replacement.bin"
   path.write_bytes(b"same-content"); replacement.write_bytes(b"same-content")
   st=path.lstat(); row={"dev":st.st_dev,"inode":st.st_ino,"mtime_ns":st.st_mtime_ns,
    "bytes":st.st_size,"mode":st.st_mode&0o777}
   self.assertTrue(prepare.member_identity_matches(path,row))
   os.replace(replacement,path)
   self.assertFalse(prepare.member_identity_matches(path,row))

 def test_completion_error_only_aborts_before_completion_attempt(self):
  decide=policy.completion_failure_action
  self.assertEqual(decide(None,False),"NO_MULTIPART_TO_ABORT")
  self.assertEqual(decide("upload-1",False),"SAFE_TO_ABORT_PRE_COMPLETION")
  self.assertEqual(decide("upload-1",True),"RECONCILE_OBJECT_AND_MULTIPART_STATE_NO_ABORT")
  self.assertEqual(decide("upload-1",True),"RECONCILE_OBJECT_AND_MULTIPART_STATE_NO_ABORT")

 def test_manifest_rejects_traversal_duplicates_and_bad_digests(self):
  good="a"*64+"  ./safe/file\n"
  with self.assertRaisesRegex(ValueError,"LEGACY_MANIFEST_COUNT"):
   prepare.parse_legacy_manifest(good.encode())
  for row in ("a"*64+"  ./../escape\n",
              "z"*64+"  ./safe/file\n",
              "a"*64+"  ./safe/file\n"+"a"*64+"  ./safe/file\n"):
   raw=row*(prepare.EXPECTED_FILES if "safe/file" in row and "../" not in row else 1)
   with self.assertRaises(ValueError):
    prepare.parse_legacy_manifest(raw.encode())

if __name__=="__main__": unittest.main()
