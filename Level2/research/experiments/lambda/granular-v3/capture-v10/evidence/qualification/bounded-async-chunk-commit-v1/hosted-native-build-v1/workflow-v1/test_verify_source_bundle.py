"""Public source archive extraction regression fixtures; no mocked extraction."""
import hashlib,importlib.util,io,json,stat,tarfile,tempfile,unittest
from pathlib import Path
HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location("verify_source_regression",HERE/"verify_bundle.py")
bundle=importlib.util.module_from_spec(spec);spec.loader.exec_module(bundle)
def canonical(obj):return (json.dumps(obj,sort_keys=True,separators=(",",":"))+"\n").encode()
class SourceBundleEntrypointTests(unittest.TestCase):
 def fixture(self,root,first_name="source-manifest.json",corrupt_manifest=False,corrupt_member=False):
  files=[("a.txt",b"alpha",0o644),("sub/b.bin",b"beta",0o755)]
  rows=[{"path":name,"bytes":len(body),"sha256":hashlib.sha256(body).hexdigest(),"mode":mode} for name,body,mode in files]
  manifest={"schema":"hosted-native-build-source-candidate-v1","members":rows,"path_count":len(rows),"path_bytes":sum(row["bytes"] for row in rows)}
  raw=canonical(manifest);want=hashlib.sha256(raw).hexdigest()
  stored=raw.replace(b"alpha",b"wrong") if corrupt_manifest else raw
  if corrupt_manifest:stored=raw+b" "
  archive=root/"source.tar.gz"
  with tarfile.open(archive,"w:gz") as tar:
   m=tarfile.TarInfo(first_name);m.size=len(stored);m.mode=0o644;tar.addfile(m,io.BytesIO(stored))
   for name,body,mode in files:
    if corrupt_member and name=="a.txt":body=b"wrong"
    m=tarfile.TarInfo("tree/"+name);m.size=len(body);m.mode=mode;tar.addfile(m,io.BytesIO(body))
  zipped=archive.read_bytes();obj={"sha256":hashlib.sha256(zipped).hexdigest(),"bytes":len(zipped)}
  return archive,obj,want,files
 def test_public_entrypoint_extracts_embedded_manifest_and_two_verified_files(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td);archive,obj,want,files=self.fixture(root)
   result=bundle.extract_source_bundle(archive,root/"out",obj,want)
   self.assertEqual(result["member_count"],2);self.assertEqual(result["raw_bytes"],9)
   self.assertEqual(result["members"][0]["path"],"source-manifest.json")
   for name,body,mode in files:
    self.assertEqual((root/"out"/name).read_bytes(),body);self.assertEqual(stat.S_IMODE((root/"out"/name).stat().st_mode),mode)
 def test_public_entrypoint_refuses_wrong_embedded_manifest_name(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td);archive,obj,want,_=self.fixture(root,first_name="wrong.json")
   with self.assertRaisesRegex(bundle.BundleError,"SOURCE_MANIFEST_HEADER"):bundle.extract_source_bundle(archive,root/"out",obj,want)
   self.assertFalse((root/"out").exists())
 def test_public_entrypoint_refuses_corrupt_embedded_manifest(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td);archive,obj,want,_=self.fixture(root,corrupt_manifest=True)
   with self.assertRaisesRegex(bundle.BundleError,"SOURCE_MANIFEST_BINDING"):bundle.extract_source_bundle(archive,root/"out",obj,want)
   self.assertFalse((root/"out").exists())
 def test_public_entrypoint_refuses_corrupt_source_member(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td);archive,obj,want,_=self.fixture(root,corrupt_member=True)
   with self.assertRaisesRegex(bundle.BundleError,"ARCHIVE_MEMBER_SHA_MISMATCH"):bundle.extract_source_bundle(archive,root/"out",obj,want)
if __name__=="__main__":unittest.main()
