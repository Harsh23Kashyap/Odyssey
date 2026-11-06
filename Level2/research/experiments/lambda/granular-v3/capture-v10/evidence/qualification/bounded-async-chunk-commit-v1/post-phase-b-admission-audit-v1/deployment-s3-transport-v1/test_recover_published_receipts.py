import importlib.util,unittest,base64
from pathlib import Path
spec=importlib.util.spec_from_file_location("r",Path(__file__).with_name("recover_published_receipts.py"));r=importlib.util.module_from_spec(spec);spec.loader.exec_module(r)
def expected():
 return {"FunctionName":"current-m1769","Runtime":"provided.al2023","Role":"role","Handler":"bootstrap","Timeout":900,"MemorySize":1769,"Architectures":["x86_64"],"EphemeralStorage":{"Size":10240},"Environment":{"Variables":{"CAMPAIGN_ID":"c"}},"Layers":["layer:1"]}
def response():
 e=expected();e["Layers"]=[{"Arn":"layer:1"}];e.update(Version="1",CodeSha256=base64.b64encode(bytes.fromhex(r.transport.PACKAGE)).decode(),FunctionArn="arn:aws:lambda:us-west-1:356764711652:function:current-m1769:1",State="Active");return e
class Controller:
 def validate_function(self,a,e,p):r.validate_creation(a,e,p)
class Client:
 def __init__(self,tags=None):self.calls=[];self.tags=tags or {"campaign":"c","source_freeze":"s"}
 def get_function_configuration(self,**kw):self.calls.append(kw);return response()
 def list_tags(self,**kw):self.calls.append(kw);return {"Tags":self.tags}
class Test(unittest.TestCase):
 def test_creation_response_pins_version_without_enumeration(self):self.assertEqual(r.validate_creation(response(),expected(),r.transport.PACKAGE),"1")
 def test_unpublished_or_wrongcode_refused(self):
  for field,value in (("Version","$LATEST"),("CodeSha256","wrong"),("MemorySize",3072)):
   d=response();d[field]=value
   with self.assertRaises(ValueError):r.validate_creation(d,expected(),r.transport.PACKAGE)
 def test_qualified_only_live_check_and_tags(self):
  c=Client();records=[{"expected":expected(),"version":"1"}];out=r.verify_live(c,records,Controller(),{"campaign":"c","source_freeze":"s"})
  self.assertEqual(c.calls[0]["Qualifier"],"1");self.assertEqual(len(out),1);self.assertFalse(c.calls[1]["Resource"].endswith(":1"))
 def test_foreigntags_refused(self):
  with self.assertRaisesRegex(ValueError,"OWNERSHIP"):r.verify_live(Client({"campaign":"other"}),[{"expected":expected(),"version":"1"}],Controller(),{"campaign":"c"})
 def test_canonical_row_shape_provenance_and_no_index(self):
  row=r.row_for(dict(response(),ResponseMetadata={"RequestId":"dynamic"}),{"expected":expected(),"version":"1"},{"arn":"layer:1","package_sha256":"layerhash"},"remote_helper")
  self.assertEqual(row["source_freeze_sha256"],r.transport.SOURCE);self.assertEqual(row["version"],"1");self.assertNotIn("ResponseMetadata",row["configuration"])
  self.assertEqual(set(row),{"function_name","version","memory_mb","telemetry_layer_arn","telemetry_layer_sha256","platform_capture_mode","telemetry_extension_status","package_sha256","configuration","source_freeze_sha256","build_manifest_sha256"})
