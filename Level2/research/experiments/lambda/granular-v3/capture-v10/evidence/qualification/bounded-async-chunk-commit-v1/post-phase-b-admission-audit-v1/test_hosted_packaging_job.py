import importlib.util,io,json,tarfile,tempfile,time,unittest,zipfile
from pathlib import Path
s=importlib.util.spec_from_file_location("job",Path(__file__).with_name("hosted_packaging_job.py"));m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
class JobTests(unittest.TestCase):
 def fixture(self,r,bad=None):
  data=b"elf-fixture";h=__import__("hashlib").sha256(data).hexdigest();rows={}
  buffer=io.BytesIO()
  with tarfile.open(fileobj=buffer,mode="w:gz") as tar:
   for role in ("bootstrap","telemetry-extension","static-telemetry-launcher"):
    name="native-output/"+role;row={"native_archive_member_path":name,"bytes":len(data),"sha256":h,"mode":0o755};rows[role]=row
    item=tarfile.TarInfo("../bad" if bad=="path" and role=="bootstrap" else name);item.mode=0o755;item.size=len(data)
    if bad=="link" and role=="bootstrap":item.type=tarfile.SYMTYPE;item.linkname="escape";item.size=0
    tar.addfile(item,io.BytesIO(data) if item.isreg() else None)
  p=r/"raw.zip"
  with zipfile.ZipFile(p,"w") as z:z.writestr("hosted-native-result.tar.gz",buffer.getvalue())
  stage=r/"stage";stage.mkdir();return p,stage,{"staged_identities":rows}
 def test_only_exact_three_regular_files_staged(self):
  with tempfile.TemporaryDirectory() as d:
   p,stage,recipe=self.fixture(Path(d));out=m.extract_three(p,stage,recipe,time.monotonic()+10)
   self.assertEqual(set(out),set(recipe["staged_identities"]));self.assertEqual(len(list(stage.iterdir())),3)
 def test_traversal_and_link_refused(self):
  for bad in ("path","link"):
   with tempfile.TemporaryDirectory() as d:
    p,stage,recipe=self.fixture(Path(d),bad)
    with self.assertRaises(ValueError):m.extract_three(p,stage,recipe,time.monotonic()+10)
 def test_wrong_sha_refused(self):
  with tempfile.TemporaryDirectory() as d:
   p,stage,recipe=self.fixture(Path(d));recipe["staged_identities"]["bootstrap"]["sha256"]="0"*64
   with self.assertRaisesRegex(ValueError,"SELECTED_MEMBER_SHA"):m.extract_three(p,stage,recipe,time.monotonic()+10)
 def test_workflow_resource_scope_and_output_contract(self):
  text=Path(__file__).with_name("hosted-packaging-workflow-candidate.yml").read_text()
  for token in ("timeout-minutes: 20","ubuntu-24.04","actions: read","NATIVE_PACKAGING_REVIEW_SHA256","retention-days: 7","codex/lambda-granular-v3-r10",".github/workflows/edinburgh-granular-v3-native-packaging.yml"):
   self.assertIn(token,text)
  self.assertNotIn("secrets.",text);self.assertNotIn("AWS_",text)
  src=Path(__file__).with_name("hosted_packaging_job.py").read_text()
  self.assertIn('111820620,180,deadline',src);self.assertIn('time.monotonic()+1080',src);self.assertIn('{"worker.zip","telemetry-layer.zip","raw-provenance-receipt.json","environment.json"}',src)
  for token in ("OUTPUT_128_MIB_CAP","128*1024**2","zlib.ZLIB_VERSION","zlib.ZLIB_RUNTIME_VERSION",'os.environ.get("ImageOS")','os.environ.get("ImageVersion")'):
   self.assertIn(token,src)
if __name__=="__main__":unittest.main()
