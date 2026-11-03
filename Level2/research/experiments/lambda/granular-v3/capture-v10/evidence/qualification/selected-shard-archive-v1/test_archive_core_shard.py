import base64,hashlib,io,sys,tempfile,tarfile,unittest
from pathlib import Path
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
TEMPLATE=HERE.parent/"warm-output-preservation-template-v1"
sys.path.insert(0,str(HERE));sys.path.insert(0,str(TEMPLATE))
import archive_core_shard as core
from test_archive_core import FakeS3

def row_for(source,rel):
 p=source/rel;st=p.lstat();data=p.read_bytes()
 return {"path":rel,"bytes":len(data),"sha256":hashlib.sha256(data).hexdigest(),
  "mode":st.st_mode&0o777,"dev":st.st_dev,"inode":st.st_ino,"mtime_ns":st.st_mtime_ns,
  "ctime_ns":st.st_ctime_ns,"nlink":st.st_nlink,"kind":"file"}
def root_identity(source):
 st=source.lstat()
 return {"dev":st.st_dev,"inode":st.st_ino,"mode":st.st_mode&0o777,"mtime_ns":st.st_mtime_ns}
def fixture(td):
 root=Path(td)/"capture";(root/"selected").mkdir(parents=True)
 (root/"selected/a.txt").write_bytes(b"selected bytes")
 (root/"unreviewed.txt").write_bytes(b"not part of this shard")
 return root,[row_for(root,"selected/a.txt")],root_identity(root)

class SelectedCoreTests(unittest.TestCase):
 def test_verifies_only_selected_rows_and_ignores_unselected_source_files(self):
  with tempfile.TemporaryDirectory() as td:
   source,rows,ident=fixture(td)
   original=Path.rglob
   def forbidden(*args,**kwargs):raise AssertionError("source tree enumeration is forbidden")
   Path.rglob=forbidden
   try:self.assertEqual(core.verify_source(source,rows,ident),len(b"selected bytes"))
   finally:Path.rglob=original

 def test_rejects_parent_traversal_and_absolute_paths(self):
  with tempfile.TemporaryDirectory() as td:
   source,rows,ident=fixture(td)
   for value in ["../outside","/tmp/outside","selected/../unreviewed.txt","selected//a.txt"]:
    bad=[dict(rows[0],path=value)]
    with self.subTest(path=value),self.assertRaises(core.ArchiveError):
     core.verify_source(source,bad,ident)

 def test_rejects_reserved_components_before_any_member_read(self):
  with tempfile.TemporaryDirectory() as td:
   source,rows,ident=fixture(td)
   for value in ["reserve/not-read","sealed-reserve/not-read","selected/RESERVE/file"]:
    bad=[dict(rows[0],path=value)]
    with self.subTest(path=value),self.assertRaisesRegex(core.ArchiveError,"RESERVED_SOURCE_COMPONENT"):
     with patch.object(Path,"lstat",side_effect=AssertionError("source lstat before path screen")):
      core.verify_source(source,bad,ident)

 def test_rejects_symlink_leaf_and_parent(self):
  with tempfile.TemporaryDirectory() as td:
   source,rows,ident=fixture(td);outside=Path(td)/"outside.txt";outside.write_bytes(b"outside")
   (source/"leaf-link").symlink_to(outside)
   (source/"parent-link").symlink_to(source/"selected",target_is_directory=True)
   for rel in ["leaf-link","parent-link/a.txt"]:
    with self.subTest(path=rel),self.assertRaises(core.ArchiveError):
     core.verify_source(source,[dict(rows[0],path=rel)],ident)

 def test_rejects_changed_selected_member(self):
  with tempfile.TemporaryDirectory() as td:
   source,rows,ident=fixture(td)
   (source/"selected/a.txt").write_bytes(b"changed")
   with self.assertRaisesRegex(core.ArchiveError,"SOURCE_MEMBER_IDENTITY_OR_SHA"):
    core.verify_source(source,rows,ident)

 def test_full_remote_proof_contains_only_selected_members(self):
  with tempfile.TemporaryDirectory() as td:
   source,rows,ident=fixture(td);run=Path(td)/"run";run.mkdir()
   s3=FakeS3()
   proof=core.archive_output(s3=s3,source=source,rows=rows,source_identity=ident,
    bucket="bucket",key="selected-key",expected_owner="123456789012",run_dir=run,
    manifest_sha256="a"*64,manifest_file_sha256="b"*64,root_review_sha256="c"*64,
    scenario_id="selected-shard",run_id="source-freeze-shard-0",
    selected_scope="root-reviewed-shard-rows",selected_count=1,
    selected_bytes=rows[0]["bytes"],identity={"account":"123456789012","arn_suffix":"user/test"},
    headroom=lambda:None)
   self.assertTrue(proof["single_full_get"])
   self.assertEqual(proof["status"],"REMOTE_ARCHIVE_ALL_MEMBERS_AND_COMPRESSED_SHA_VERIFIED")
   self.assertEqual(proof["member_count"],1)
   self.assertEqual(proof["members"],[{"path":"selected/a.txt","bytes":len(b"selected bytes"),
    "sha256":hashlib.sha256(b"selected bytes").hexdigest()}])
   self.assertEqual(len(proof["member_rows_sha256"]),64)
   blob=s3.objects["selected-key"]
   with tarfile.open(fileobj=io.BytesIO(blob),mode="r:gz") as archive:
    self.assertEqual([m.name for m in archive.getmembers()],["selected/a.txt"])
   self.assertTrue((source/"unreviewed.txt").is_file())

 def test_corrupt_remote_archive_fails_full_member_proof(self):
  with tempfile.TemporaryDirectory() as td:
   source,rows,ident=fixture(td);run=Path(td)/"run";run.mkdir();s3=FakeS3(corrupt_remote=True)
   with self.assertRaises(core.ArchiveError):
    core.archive_output(s3=s3,source=source,rows=rows,source_identity=ident,
     bucket="bucket",key="bad-key",expected_owner="123456789012",run_dir=run,
     manifest_sha256="a"*64,manifest_file_sha256="b"*64,root_review_sha256="c"*64,
     scenario_id="selected-shard",run_id="source-freeze-shard-0",
     selected_scope="root-reviewed-shard-rows",selected_count=1,
     selected_bytes=rows[0]["bytes"],identity={"account":"123456789012","arn_suffix":"user/test"},
     headroom=lambda:None)
   self.assertTrue((source/"selected/a.txt").is_file())
   self.assertEqual(s3.abort_calls,0)

 def test_raw_shard_and_row_caps_are_enforced_before_source_reads(self):
  with tempfile.TemporaryDirectory() as td:
   source,rows,ident=fixture(td);run=Path(td)/"run";run.mkdir();s3=FakeS3()
   too_large=[dict(rows[0],bytes=core.MAX_RAW_SHARD_BYTES+1)]
   with self.assertRaisesRegex(core.ArchiveError,"RAW_SHARD_BYTE_CAP"):
    core.archive_output(s3=s3,source=source,rows=too_large,source_identity=ident,
     bucket="bucket",key="too-large",expected_owner="123456789012",run_dir=run,
     manifest_sha256="a"*64,manifest_file_sha256="b"*64,root_review_sha256="c"*64,
     scenario_id="selected-shard",run_id="source-freeze-shard-0",
     selected_scope="root-reviewed-shard-rows",selected_count=1,
     selected_bytes=too_large[0]["bytes"],identity={"account":"123456789012","arn_suffix":"user/test"},
     headroom=lambda:None)
   self.assertEqual(s3.created,[])

 def test_selected_row_count_cap_remains_600(self):
  with tempfile.TemporaryDirectory() as td:
   source,rows,ident=fixture(td);run=Path(td)/"run";run.mkdir();s3=FakeS3()
   too_many=[dict(rows[0],path=f"file-{i}") for i in range(601)]
   with self.assertRaisesRegex(core.ArchiveError,"ROW_COUNT"):
    core.archive_output(s3=s3,source=source,rows=too_many,source_identity=ident,
     bucket="bucket",key="too-many",expected_owner="123456789012",run_dir=run,
     manifest_sha256="a"*64,manifest_file_sha256="b"*64,root_review_sha256="c"*64,
     scenario_id="selected-shard",run_id="source-freeze-shard-0",
     selected_scope="root-reviewed-shard-rows",selected_count=601,selected_bytes=0,
     identity={"account":"123456789012","arn_suffix":"user/test"},headroom=lambda:None)
   self.assertEqual(s3.created,[])

if __name__=="__main__":unittest.main()
