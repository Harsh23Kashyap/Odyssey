import base64
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import archive_core

class FakeS3:
 def __init__(self,completion="success",corrupt_remote=False):
  self.parts={};self.objects={};self.completion=completion;self.corrupt_remote=corrupt_remote
  self.abort_calls=0;self.complete_calls=0;self.created=[]
 def create_multipart_upload(self,**kwargs):
  self.created.append(kwargs);return {"UploadId":"upload-1","ResponseMetadata":{"RequestId":"create-1"}}
 def upload_part(self,**kwargs):
  body=bytes(kwargs["Body"]);self.parts[kwargs["PartNumber"]]=body
  digest=base64.b64encode(hashlib.sha256(body).digest()).decode()
  return {"ETag":f'"part-{kwargs["PartNumber"]}"',"ChecksumSHA256":digest,
   "ResponseMetadata":{"RequestId":f"part-{kwargs["PartNumber"]}"}}
 def complete_multipart_upload(self,**kwargs):
  self.complete_calls+=1
  if kwargs.get("IfNoneMatch")!="*":raise AssertionError("conditional complete required")
  blob=b"".join(self.parts[i] for i in sorted(self.parts))
  if self.corrupt_remote:blob=blob[:-1]+bytes([blob[-1]^1])
  if self.completion!="fail_before_store":self.objects[kwargs["Key"]]=blob
  if self.completion in ("raise_after_store","fail_before_store"):raise TimeoutError("ambiguous complete")
  return {"ETag":"archive-etag","ResponseMetadata":{"RequestId":"complete-1"}}
 def get_object(self,**kwargs):
  blob=self.objects.get(kwargs["Key"])
  if blob is None:raise FileNotFoundError("object not observed")
  return {"ContentLength":len(blob),"Body":io.BytesIO(blob),"ETag":"archive-etag",
   "VersionId":None,"ResponseMetadata":{"RequestId":"get-1"}}
 def abort_multipart_upload(self,**kwargs):
  self.abort_calls+=1;return {"ResponseMetadata":{"RequestId":"abort-1"}}

def source_fixture(root):
 source=Path(root)/"out";(source/"scenario/on-warm20/capture/uploaded-objects").mkdir(parents=True)
 (source/"container-exit-code.txt").write_bytes(b"0\n")
 (source/"scenario/on-warm20/capture/uploaded-objects/a.body").write_bytes(b"A"*77)
 (source/"scenario/on-warm20/capture/report.json").write_bytes(b'{"complete":true}')
 st=source.lstat();rows=[]
 for p in sorted(x for x in source.rglob("*") if x.is_file()):
  fst=p.lstat();data=p.read_bytes()
  rows.append({"path":p.relative_to(source).as_posix(),"bytes":len(data),
   "sha256":hashlib.sha256(data).hexdigest(),"mode":fst.st_mode&0o777,
   "dev":fst.st_dev,"inode":fst.st_ino,"mtime_ns":fst.st_mtime_ns})
 return source,rows,{"dev":st.st_dev,"inode":st.st_ino,"mode":st.st_mode&0o777,"mtime_ns":st.st_mtime_ns}

def invoke(source,rows,identity,s3,run_dir):
 return archive_core.archive_output(s3=s3,source=source,rows=rows,source_identity=identity,
  bucket="bucket",key="key-"+run_dir.name,expected_owner="123456789012",
  run_dir=run_dir,manifest_sha256="a"*64,manifest_file_sha256="b"*64,root_review_sha256="c"*64,
  scenario_id="on-warm20",run_id="on-warm20-run007",selected_scope="none",
  selected_count=0,selected_bytes=0,identity={"account":"123456789012","arn_suffix":"user/test"},headroom=lambda:None)

class ArchiveCoreTests(unittest.TestCase):
 def test_full_get_verifies_each_member_and_whole_compressed_archive(self):
  with tempfile.TemporaryDirectory() as td:
   source,rows,identity=source_fixture(td);run=Path(td)/"run";run.mkdir()
   s3=FakeS3();proof=invoke(source,rows,identity,s3,run)
   self.assertEqual(proof["status"],"REMOTE_ARCHIVE_ALL_MEMBERS_AND_COMPRESSED_SHA_VERIFIED")
   self.assertTrue(proof["single_full_get"]);self.assertEqual(proof["file_count"],3)
   self.assertEqual(proof["inventory_sha256"],"b"*64)
   self.assertEqual(json.loads((run/"remote-proof.json").read_text())["inventory_sha256"],"b"*64)
   self.assertEqual(s3.complete_calls,1);self.assertEqual(s3.abort_calls,0)
   self.assertTrue(json.loads((run/"remote-proof.json").read_text())["source_retained"])
   self.assertTrue((source/"scenario/on-warm20/capture/uploaded-objects/a.body").is_file())

 def test_uncertain_complete_can_be_resolved_by_full_get_without_abort(self):
  with tempfile.TemporaryDirectory() as td:
   source,rows,identity=source_fixture(td);run=Path(td)/"run";run.mkdir()
   s3=FakeS3(completion="raise_after_store")
   proof=invoke(source,rows,identity,s3,run)
   self.assertEqual(proof["status"],"REMOTE_ARCHIVE_ALL_MEMBERS_AND_COMPRESSED_SHA_VERIFIED")
   self.assertTrue((run/"complete-uncertainty.json").is_file())
   self.assertEqual(s3.complete_calls,1);self.assertEqual(s3.abort_calls,0)

 def test_completion_attempt_without_observed_object_requires_reconciliation_no_abort(self):
  with tempfile.TemporaryDirectory() as td:
   source,rows,identity=source_fixture(td);run=Path(td)/"run";run.mkdir()
   s3=FakeS3(completion="fail_before_store")
   with self.assertRaises(FileNotFoundError):invoke(source,rows,identity,s3,run)
   failed=json.loads((run/"failed.json").read_text())
   self.assertTrue(failed["completion_attempted"]);self.assertTrue(failed["reconciliation_required"])
   self.assertEqual(s3.complete_calls,1);self.assertEqual(s3.abort_calls,0)
   self.assertTrue((source/"container-exit-code.txt").is_file())

 def test_precompletion_part_failure_aborts_only_multipart_and_keeps_source(self):
  with tempfile.TemporaryDirectory() as td:
   source,rows,identity=source_fixture(td);run=Path(td)/"run";run.mkdir()
   s3=FakeS3()
   def fail(**kwargs):raise OSError("part failed")
   s3.upload_part=fail
   with self.assertRaises(OSError):invoke(source,rows,identity,s3,run)
   failed=json.loads((run/"failed.json").read_text())
   self.assertFalse(failed["completion_attempted"]);self.assertEqual(s3.abort_calls,1)
   self.assertTrue((source/"scenario/on-warm20/capture/report.json").is_file())

if __name__=="__main__":unittest.main()
