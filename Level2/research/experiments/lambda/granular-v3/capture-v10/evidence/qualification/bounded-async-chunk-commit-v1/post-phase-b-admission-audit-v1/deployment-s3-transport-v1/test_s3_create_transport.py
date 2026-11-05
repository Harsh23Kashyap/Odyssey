import importlib.util,unittest,tempfile,hashlib,io,base64
from pathlib import Path
from unittest.mock import patch
spec=importlib.util.spec_from_file_location("t",Path(__file__).with_name("s3_create_transport.py"));t=importlib.util.module_from_spec(spec);spec.loader.exec_module(t)
class Missing(Exception):pass
class Error(Exception):
 def __init__(self):self.response={"Error":{"Code":"404"}}
class S3:
 def __init__(self):self.data=None;self.puts=[]
 def head_object(self,**kw):
  if self.data is None:raise Error()
  return {"ContentLength":len(self.data),"ETag":"exact","VersionId":"v1"}
 def put_object(self,**kw):self.puts.append({k:v for k,v in kw.items() if k!="Body"});self.data=kw["Body"].read();return {"ETag":"exact","VersionId":"v1"}
 def get_object(self,**kw):return {"Body":io.BytesIO(self.data),"ETag":"exact","VersionId":"v1"}
class Client:
 class exceptions:ResourceNotFoundException=Missing
 def __init__(self):self.items={};self.calls=[];self.tags={"campaign":"c","source_freeze":"s"}
 def get_function_configuration(self,FunctionName,Qualifier=None):
  if FunctionName not in self.items:raise Missing()
  return self.items[FunctionName]
 def list_tags(self,**kw):return {"Tags":self.tags}
 def list_versions_by_function(self,**kw):return {"Versions":[{"Version":"1","CodeSha256":"code"}]}
 def create_function(self,**kw):
  self.calls.append(kw);self.items[kw["FunctionName"]]={"FunctionName":kw["FunctionName"],"FunctionArn":"arn","Version":"1","CodeSha256":"code"};return {"Version":"1"}
 def get_waiter(self,name):return self
 def wait(self,**kw):pass
def validate(actual,expected,package):
 if actual["FunctionName"]!=expected["FunctionName"]:raise ValueError("bad")
class Test(unittest.TestCase):
 def test_conditional_owner_full_get_and_version(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/"p";p.write_bytes(b"tinyzip");s=S3()
   with patch.object(t,"PACKAGE",hashlib.sha256(p.read_bytes()).hexdigest()):code=t.preserve_package(s,p,"bucket","key","356764711652",Path(d))
   self.assertEqual(s.puts[0]["IfNoneMatch"],"*");self.assertEqual(s.puts[0]["ExpectedBucketOwner"],"356764711652");self.assertEqual(code,{"S3Bucket":"bucket","S3Key":"key","S3ObjectVersion":"v1"})
 def test_wrong_existing_s3_body_refused_without_put(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/"p";p.write_bytes(b"tinyzip");s=S3();s.data=b"badbody"
   with patch.object(t,"PACKAGE",hashlib.sha256(p.read_bytes()).hexdigest()),self.assertRaises(t.Refused):t.preserve_package(s,p,"bucket","key","owner",Path(d))
   self.assertEqual(s.puts,[])
 def test_create_four_exact_s3_configs_and_no_repeat(self):
  with tempfile.TemporaryDirectory() as d:
   c=Client();rows=[{"FunctionName":"m"+str(i),"MemorySize":i} for i in (1769,3538,7076,10240)];code={"S3Bucket":"b","S3Key":"k"}
   result=t.create_all(c,rows,code,"p",validate,c.tags,Path(d));self.assertEqual(len(result),4)
   self.assertTrue(all(r["Code"]==code and r["Publish"] is True and r["Tags"]==c.tags and "ZipFile" not in r["Code"] for r in c.calls))
   t.create_all(c,rows,code,"p",validate,c.tags,Path(d));self.assertEqual(len(c.calls),4)
 def test_foreign_function_refused(self):
  c=Client();c.items["m"]={"FunctionName":"m","FunctionArn":"arn","Version":"1","CodeSha256":"code"};c.tags={"campaign":"foreign"}
  with self.assertRaises(t.Refused):t.existing_version(c,{"FunctionName":"m"},"p",validate,{"campaign":"c"})
 def test_interrupted_create_absent_not_blindly_retried(self):
  with tempfile.TemporaryDirectory() as d:
   c=Client();(Path(d)/"m-create-STARTED.json").write_text("{}")
   with self.assertRaisesRegex(t.Refused,"PREVIOUS_CREATE"):t.create_all(c,[{"FunctionName":"m"}],{},"p",validate,c.tags,Path(d))
   self.assertEqual(c.calls,[])
 def test_identity_change_before_create_refused(self):
  with tempfile.TemporaryDirectory() as d:
   c=Client()
   def refuse():raise t.Refused("identitychanged")
   with self.assertRaises(t.Refused):t.create_all(c,[{"FunctionName":"m"}],{},"p",validate,c.tags,Path(d),refuse)
   self.assertEqual(c.calls,[])
