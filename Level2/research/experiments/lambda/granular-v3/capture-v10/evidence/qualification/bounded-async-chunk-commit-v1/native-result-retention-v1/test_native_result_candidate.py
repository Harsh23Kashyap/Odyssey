import gzip,hashlib,importlib.util,io,json,tarfile,tempfile,time,unittest,zipfile
from pathlib import Path
HERE=Path(__file__).resolve().parent
s=importlib.util.spec_from_file_location("native_result_candidate",HERE/"retain_native_result.py");m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
class Tests(unittest.TestCase):
 def contract(self):
  c=json.loads((HERE/"contract-draft.json").read_bytes());c.update(execution_authorized=True,run_id=1,artifact_id=2,artifact_name="hosted-native-result-1-build",artifact_bytes=100,artifact_sha256="a"*64,head_sha="b"*40,mode="build",s3_key=m.PREFIX+"/run-1/artifact-2.zip");return c
 def test_draft_cannot_execute(self):
  with self.assertRaisesRegex(m.Refusal,"DRAFT_NOT_EXECUTABLE"):m.validate_contract(json.loads((HERE/"contract-draft.json").read_bytes()))
 def test_exact_object_namespace_and_name_refused(self):
  c=self.contract();m.validate_contract(c);c["s3_key"]="campaigns/other/artifact.zip"
  with self.assertRaisesRegex(m.Refusal,"CONTRACT_S3_SCOPE"):m.validate_contract(c)
  c=self.contract();c["artifact_name"]="hosted-native-result-1-native-tests"
  with self.assertRaisesRegex(m.Refusal,"CONTRACT_ARTIFACT_NAME"):m.validate_contract(c)
 def test_nested_terminal_and_actual_elf_hash_binding(self):
  elf=bytearray(120);elf[:4]=b"\x7fELF";elf[4:6]=b"\x02\x01";elf[18:20]=(62).to_bytes(2,"little");elf[32:40]=(64).to_bytes(8,"little");elf[54:56]=(56).to_bytes(2,"little");elf[56:58]=(1).to_bytes(2,"little");elf[64:68]=(1).to_bytes(4,"little")
  path="native-output/lambda/bootstrap/bootstrap";terminal={"status":"BUILT_NOT_DEPLOYED","artifacts":[{"role":"bootstrap","path":"/tmp/"+path,"sha256":hashlib.sha256(elf).hexdigest(),"bytes":len(elf)}]}
  tarbuf=io.BytesIO()
  with tarfile.open(fileobj=tarbuf,mode="w:gz") as tar:
   for name,data in ((path,bytes(elf)),("native-output/terminal.json",json.dumps(terminal).encode())):
    ti=tarfile.TarInfo(name);ti.size=len(data);ti.mode=0o755 if name==path else 0o644;tar.addfile(ti,io.BytesIO(data))
  raw=tarbuf.getvalue()
  with tempfile.TemporaryDirectory() as td:
   p=Path(td)/"result.zip"
   with zipfile.ZipFile(p,"w") as z:
    z.writestr("hosted-native-result.tar.gz",raw);z.writestr("hosted-native-result-package.json",json.dumps({"status":"PACKAGED","archive":{"sha256":hashlib.sha256(raw).hexdigest(),"bytes":len(raw)}}))
   result,saved=m.inspect_native_zip(p,time.monotonic()+5)
   self.assertEqual(result["terminal_status"],"BUILT_NOT_DEPLOYED");self.assertTrue(result["elf_identities"][0]["valid_elf"]);self.assertTrue(result["terminal_artifact_bindings"][0]["matching_archived_elf"]);self.assertIn("native-output/terminal.json",saved)
 def test_large_known_source_receipt_is_omitted_without_reading_and_elf_terminal_survive(self):
  from unittest.mock import patch
  elf=bytearray(120);elf[:4]=bytes.fromhex("7f454c46");elf[4:6]=bytes.fromhex("0201");elf[18:20]=(62).to_bytes(2,"little");elf[32:40]=(64).to_bytes(8,"little");elf[54:56]=(56).to_bytes(2,"little");elf[56:58]=(1).to_bytes(2,"little");elf[64:68]=(1).to_bytes(4,"little")
  name="native-output/lambda/bootstrap/bootstrap";terminal={"status":"BUILT_NOT_DEPLOYED","artifacts":[{"role":"bootstrap","path":"/tmp/"+name,"sha256":hashlib.sha256(elf).hexdigest(),"bytes":len(elf)}]}
  tarbuf=io.BytesIO()
  with tarfile.open(fileobj=tarbuf,mode="w:gz") as tar:
   for path,data in ((name,bytes(elf)),("native-output/terminal.json",json.dumps(terminal).encode())):
    info=tarfile.TarInfo(path);info.size=len(data);info.mode=0o755 if path==name else 0o644;tar.addfile(info,io.BytesIO(data))
  raw=tarbuf.getvalue();large=b'{"source_members":[],"padding":"'+b"x"*(2*1024**2)+b'"}'
  with tempfile.TemporaryDirectory() as td:
   archive=Path(td)/"native.zip"
   with zipfile.ZipFile(archive,"w") as z:
    z.writestr("hosted-native-result.tar.gz",raw);z.writestr("hosted-native-result-package.json",json.dumps({"status":"PACKAGED","archive":{"sha256":hashlib.sha256(raw).hexdigest(),"bytes":len(raw)}}));z.writestr("input-verification.json",large)
   original=zipfile.ZipFile.read
   def guarded(z,entry,*args,**kwargs):
    entry_name=entry.filename if isinstance(entry,zipfile.ZipInfo) else entry
    if entry_name=="input-verification.json":raise AssertionError("large known receipt must never be read")
    return original(z,entry,*args,**kwargs)
   with patch.object(zipfile.ZipFile,"read",guarded):result,saved=m.inspect_native_zip(archive,time.monotonic()+5)
   self.assertNotIn("outer/input-verification.json",saved)
   self.assertEqual(result["omitted_metadata_entries"][0]["path"],"input-verification.json");self.assertEqual(result["omitted_metadata_entries"][0]["availability"],"OMITTED_FROM_LOCAL_CACHE");self.assertEqual(result["omitted_metadata_entries"][0]["uncompressed_bytes"],len(large))
   self.assertEqual(result["terminal_status"],"BUILT_NOT_DEPLOYED");self.assertTrue(result["elf_identities"][0]["valid_elf"]);self.assertTrue(result["terminal_artifact_bindings"][0]["matching_archived_elf"])
   self.assertLess(len(json.dumps(result).encode())+sum(map(len,saved.values())),m.MAX_OUTPUT)
 def test_oversized_package_and_terminal_still_refused(self):
  with tempfile.TemporaryDirectory() as td:
   archive=Path(td)/"package.zip"
   with zipfile.ZipFile(archive,"w") as z:z.writestr("hosted-native-result-package.json",b"x"*(512*1024+1))
   with self.assertRaisesRegex(m.Refusal,"ZIP_METADATA_SIZE"):m.inspect_native_zip(archive,time.monotonic()+5)
   tarbuf=io.BytesIO()
   with tarfile.open(fileobj=tarbuf,mode="w:gz") as tar:
    body=b"x"*(512*1024+1);info=tarfile.TarInfo("native-output/terminal.json");info.size=len(body);tar.addfile(info,io.BytesIO(body))
   archive=Path(td)/"terminal.zip"
   with zipfile.ZipFile(archive,"w") as z:z.writestr("hosted-native-result.tar.gz",tarbuf.getvalue())
   with self.assertRaisesRegex(m.Refusal,"NATIVE_METADATA_SIZE"):m.inspect_native_zip(archive,time.monotonic()+5)
 def test_oversized_json_refused_before_allocation(self):
  with tempfile.TemporaryDirectory() as td:
   p=Path(td)/"result.zip"
   with zipfile.ZipFile(p,"w") as z:z.writestr("large.json",b"x"*(512*1024+1))
   with self.assertRaisesRegex(m.Refusal,"ZIP_METADATA_SIZE"):m.inspect_native_zip(p,time.monotonic()+5)
if __name__=="__main__":unittest.main()
