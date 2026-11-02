import base64,gzip,hashlib,random,sys,tempfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent));import archive
class Fake:
 def __init__(self,fail=False,corrupt=False,fail_complete=False):self.fail=fail;self.corrupt=corrupt;self.fail_complete=fail_complete;self.parts={};self.objects={};self.metadata={};self.calls=[]
 def create_multipart_upload(self,**k):self.calls.append(("create",k));self.parts[k["Key"]]=[];self.metadata[k["Key"]]=k["Metadata"];return {"UploadId":"u"}
 def upload_part(self,**k):
  self.calls.append(("part",k))
  if self.fail:raise RuntimeError("part failure")
  b=bytes(k["Body"]);self.parts.setdefault(k["Key"],[]).append(b);return {"ETag":str(k["PartNumber"]),"ChecksumSHA256":k["ChecksumSHA256"],"ResponseMetadata":{"RequestId":"request-part"}}
 def complete_multipart_upload(self,**k):
  self.calls.append(("complete",k))
  if self.fail_complete:raise TimeoutError("ambiguous complete")
  self.objects[k["Key"]]=b"".join(self.parts[k["Key"]]);return {"ETag":"stage"}
 def head_object(self,**k):
  self.calls.append(("head",k));b=self.objects[k["Key"]];return {"ContentLength":len(b),"ETag":"etag","VersionId":"v1","Metadata":self.metadata.get(k["Key"],{}),"ChecksumType":"FULL_OBJECT","ChecksumSHA256":base64.b64encode(hashlib.sha256(b).digest()).decode()}
 def copy_object(self,**k):
  self.calls.append(("copy",k));source=k["CopySource"].split("/",2)[-1].split("?",1)[0];b=self.objects[source]+(b"x" if self.corrupt else b"");self.objects[k["Key"]]=b;self.metadata[k["Key"]]=k["Metadata"]
  return {"CopyObjectResult":{"ChecksumType":"FULL_OBJECT","ChecksumSHA256":base64.b64encode(hashlib.sha256(b).digest()).decode()},"ResponseMetadata":{"RequestId":"request-copy"}}
class Tests(unittest.TestCase):
 def setUp(self):
  self.t=tempfile.TemporaryDirectory();self.addCleanup(self.t.cleanup);self.src=Path(self.t.name)/"leaf.qcow2"
  self.src.write_bytes(random.Random(34).randbytes(10*1024*1024+37));self.before=archive.digest(self.src)
 def test_many_buffers_inline_sha_and_copyproof(self):
  s=Fake();a=archive.stream_upload(self.src,s,"b","stage",self.before);p=archive.copy_proof(s,"stage","final",a)
  self.assertGreater(len(a["parts"]),1);self.assertEqual((a["decoded_bytes"],a["decoded_sha256"]),self.before)
  self.assertTrue(a["gzip_eof"]);self.assertEqual(gzip.decompress(s.objects["final"]),self.src.read_bytes())
  self.assertEqual(p["final_head"]["checksum_type"],"FULL_OBJECT");self.assertEqual(s.calls[-2][1]["IfNoneMatch"],"*");self.assertEqual(s.calls[-2][1]["CopySourceIfMatch"],"etag");self.assertIn("versionId=v1",s.calls[-2][1]["CopySource"])
 def test_installed_botocore_request_models_accept_native_parameters(self):
  import botocore.session,botocore.validate
  model=botocore.session.get_session().get_service_model("s3")
  cases={"CreateMultipartUpload":{"Bucket":"b","Key":"k","ContentType":"application/gzip","ChecksumAlgorithm":"SHA256","ChecksumType":"COMPOSITE","ExpectedBucketOwner":"123456789012","Metadata":{"source-sha256":"a"}},"UploadPart":{"Bucket":"b","Key":"k","UploadId":"u","PartNumber":1,"Body":b"x","ContentLength":1,"ChecksumSHA256":base64.b64encode(hashlib.sha256(b"x").digest()).decode(),"ExpectedBucketOwner":"123456789012"},"CompleteMultipartUpload":{"Bucket":"b","Key":"k","UploadId":"u","MultipartUpload":{"Parts":[{"PartNumber":1,"ETag":"e","ChecksumSHA256":"c"}]},"IfNoneMatch":"*","ChecksumType":"COMPOSITE","ExpectedBucketOwner":"123456789012"},"CopyObject":{"Bucket":"b","Key":"d","CopySource":"/b/s?versionId=v","CopySourceIfMatch":"e","IfNoneMatch":"*","ChecksumAlgorithm":"SHA256","MetadataDirective":"REPLACE","Metadata":{"sha256":"a"},"ExpectedBucketOwner":"123456789012"}}
  for op,params in cases.items():botocore.validate.validate_parameters(params,model.operation_model(op).input_shape)
 def test_wrong_source_hash_fails(self):
  s=Fake();z=archive.Sink(s,"u","b","k",3,"0"*64);g=gzip.GzipFile(fileobj=z,mode="wb",filename="",mtime=1,compresslevel=1);g.write(b"abc");g.close()
  with self.assertRaisesRegex(archive.ArchiveError,"DECODED_SOURCE_MISMATCH"):z.finish()
 def test_gzip_eof_required(self):
  s=Fake();z=archive.Sink(s,"u","b","k",1,hashlib.sha256(b"x").hexdigest());z.write(b"\x1f\x8b\x08\x00\x00\x00\x00\x00\x04\xff");z.closed=True
  with self.assertRaisesRegex(archive.ArchiveError,"GZIP_EOF_OR_TRAILING"):z.finish()
 def test_part_failure_preserves_source_and_multipart(self):
  s=Fake(True);body=self.src.read_bytes()
  with self.assertRaisesRegex(archive.PartUploadFailure,"UPLOAD_PART_FAILED_PRESERVE_SOURCE_AND_UPLOAD"):archive.stream_upload(self.src,s,"b","stage",self.before)
  self.assertEqual(self.src.read_bytes(),body);self.assertIn("stage",s.parts)
  self.assertFalse(any(x[0]=="complete" for x in s.calls))
 def test_ambiguous_complete_keeps_source_and_parts_without_retry(self):
  s=Fake(fail_complete=True);body=self.src.read_bytes()
  run=Path(self.t.name)/"run";run.mkdir()
  with self.assertRaisesRegex(archive.CompleteAmbiguous,"MULTIPART_COMPLETE_AMBIGUOUS_PRESERVE_SOURCE_AND_PARTS_NO_RETRY"):archive.stream_upload(self.src,s,"b","stage",self.before,run)
  self.assertEqual(self.src.read_bytes(),body);self.assertIn("stage",s.parts)
  self.assertEqual(sum(c[0]=="complete" for c in s.calls),1)
  self.assertTrue((run/"multipart-created.json").exists());self.assertTrue((run/"complete-started.json").exists());self.assertTrue((run/"part-receipts.jsonl").exists())
 def test_copy_hash_disagreement_fails(self):
  s=Fake(corrupt=True);a=archive.stream_upload(self.src,s,"b","stage",self.before)
  with self.assertRaisesRegex(archive.ArchiveError,"COPY_RESPONSE_SHA"):archive.copy_proof(s,"stage","final",a)
 def test_encoded_limit(self):
  s=Fake();z=archive.Sink(s,"u","b","k",1,hashlib.sha256(b"x").hexdigest());z.en=archive.MAX_ENC
  with self.assertRaisesRegex(archive.ArchiveError,"ENCODED_LIMIT"):z.write(b"x")
if __name__=="__main__":unittest.main()

