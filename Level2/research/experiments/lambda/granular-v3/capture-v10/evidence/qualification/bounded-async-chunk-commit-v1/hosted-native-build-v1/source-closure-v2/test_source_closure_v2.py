import hashlib,importlib.util,io,json,stat,tarfile,tempfile,unittest
from pathlib import Path
HERE=Path(__file__).resolve().parent;W=HERE.parent/"workflow-v1"
def load(name,path):
 s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
g=load("closure_generator",HERE/"stream_source_bundle_v2.py");p=g.policy
v=load("closure_verifier",W/"verify_bundle_v2.py")
d3=load("closure_driver",W/"build_native_driver_v3.py");d2=load("prior_driver",W/"build_native_driver_v2.py")
def row(name,data,mode=0o644):return {"path":name,"bytes":len(data),"sha256":hashlib.sha256(data).hexdigest(),"mode":mode}
class ClosureTests(unittest.TestCase):
 def test_nested_target_preserved_known_build_outputs_excluded(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td)
   for name in p.ROOT_FILES:(root/name).write_bytes(b"")
   for name in p.INCLUDED_ROOTS:(root/name).mkdir(parents=True)
   wanted=["vendor/registry-vendored/pkg/src/target/llvm.rs","vendor/pkg/__pycache__/shipped.pyc","src/target/valid.rs"]
   for name in wanted:
    q=root/name;q.parent.mkdir(parents=True,exist_ok=True);q.write_bytes(b"source")
   for name in p.EXCLUDED_BUILD_OUTPUTS:
    q=root/name/"debug/generated";q.parent.mkdir(parents=True,exist_ok=True);q.write_bytes(b"object")
   paths=p.full_source_pathset(root)
   for name in wanted:self.assertIn(name,paths)
   self.assertFalse(any(name.endswith("debug/generated") for name in paths))
 def fixture(self,root,bad_declared_hash=False):
  name="vendor/registry-vendored/pkg-1/src/target/llvm.rs";payload=b"required-source"
  checksum_name="vendor/registry-vendored/pkg-1/.cargo-checksum.json"
  checksum=p.canon({"files":{"src/target/llvm.rs":"0"*64 if bad_declared_hash else hashlib.sha256(payload).hexdigest()},"package":None})
  data={name:payload,checksum_name:checksum};rows=sorted([row(n,b) for n,b in data.items()],key=lambda r:r["path"])
  coverage=p.checksum_coverage(rows,lambda n:data[n]) if not bad_declared_hash else {"invalid":"fixture"}
  manifest={"schema":"hosted-native-build-source-candidate-v2","members":rows,"path_count":len(rows),"path_bytes":sum(r["bytes"] for r in rows),"vendor_checksum_coverage":coverage}
  archive=root/"fixture.tar.gz"
  with tarfile.open(archive,"w:gz") as tar:
   raw=p.canon(manifest);ti=tarfile.TarInfo("source-manifest.json");ti.size=len(raw);ti.mode=0o444;tar.addfile(ti,io.BytesIO(raw))
   for r in rows:
    ti=tarfile.TarInfo("tree/"+r["path"]);ti.size=r["bytes"];ti.mode=r["mode"];tar.addfile(ti,io.BytesIO(data[r["path"]]))
  return manifest,archive,data
 def test_missing_declared_vendor_file_refused(self):
  raw=p.canon({"files":{"src/target/llvm.rs":"0"*64}})
  rows=[row("vendor/registry-vendored/pkg-1/.cargo-checksum.json",raw)]
  with self.assertRaisesRegex(p.ClosureError,"CARGO_DECLARED_FILE_MISSING"):p.checksum_coverage(rows,lambda n:raw)
 def test_actual_archived_checksum_inventory_and_extraction(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td);manifest,archive,data=self.fixture(root)
   result=g.verify_archive(archive,manifest)
   self.assertEqual(g.verify_archive_bytes(archive.read_bytes(),manifest),result)
   self.assertEqual(result["vendor_checksum_coverage"],manifest["vendor_checksum_coverage"])
   raw=archive.read_bytes();obj={"sha256":hashlib.sha256(raw).hexdigest(),"bytes":len(raw)}
   extracted=v.extract_source_bundle(archive,root/"out",obj,hashlib.sha256(p.canon(manifest)).hexdigest())
   self.assertEqual(extracted["vendor_checksum_coverage"]["declared_files"],1)
   for name,b in data.items():self.assertEqual((root/"out"/name).read_bytes(),b)
 def test_archived_declared_checksum_mismatch_refused(self):
  with tempfile.TemporaryDirectory() as td:
   manifest,archive,_=self.fixture(Path(td),True)
   with self.assertRaisesRegex(p.ClosureError,"CARGO_DECLARED_FILE_HASH"):g.verify_archive(archive,manifest)
 def test_original_members_exactly_unchanged_four_explicit_recoveries(self):
  old=json.loads(g.OLD_MANIFEST.read_bytes());new=json.loads((HERE/"candidate-manifest-v2.json").read_bytes())
  before={r["path"]:r for r in old["members"]};after={r["path"]:r for r in new["members"]}
  self.assertEqual(set(after)-set(before),set(p.RECOVERED))
  for name,r in before.items():self.assertEqual(after[name],r)
  self.assertEqual((new["path_count"],new["path_bytes"]),(24408,438547105))
  self.assertEqual(new["vendor_checksum_coverage"]["package_checksum_manifests"],440);self.assertEqual(new["vendor_checksum_coverage"]["declared_files"],21302)
 def test_v3_preserves_build_commands_and_resource_bounds(self):
  tools={k:{"path":"/tools/"+k} for k in ("cargo","rustc","cargo_lambda","zig")}
  self.assertEqual(d3.build_commands(Path("/source"),Path("/out"),tools),d2.build_commands(Path("/source"),Path("/out"),tools))
  for key in ("START_FREE","STOP_FREE","BUILD_TIMEOUT","NATIVE_TEST_TIMEOUT","EXTENSION_OVERRIDE","TARGET"):self.assertEqual(getattr(d3,key),getattr(d2,key))
if __name__=="__main__":unittest.main()
