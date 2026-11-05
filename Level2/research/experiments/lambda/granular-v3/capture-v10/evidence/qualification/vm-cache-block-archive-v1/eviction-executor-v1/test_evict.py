import importlib.util,unittest,tempfile,json,hashlib,os,stat
from pathlib import Path
from unittest.mock import patch
spec=importlib.util.spec_from_file_location("evict",Path(__file__).with_name("evict_exact_vm_cache.py"));m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
class Test(unittest.TestCase):
 def fixture(self,root):
  def put(rel,doc):
   p=root/rel;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(doc));return {"path":rel,"bytes":p.stat().st_size,"sha256":hashlib.sha256(p.read_bytes()).hexdigest()}
  f=root/"evidence/qualification/vm-fixture/cache.qcow2";f.parent.mkdir(parents=True);f.write_bytes(b"tiny reviewed cache");s=f.stat()
  row={"path":str(f.relative_to(root)),"bytes":s.st_size,"allocated_bytes":s.st_blocks*512,"device":s.st_dev,"inode":s.st_ino,"mode":format(stat.S_IMODE(s.st_mode),"04o"),"mtime_ns":s.st_mtime_ns,"ctime_ns":s.st_ctime_ns,"nlink":1,"sha256":hashlib.sha256(f.read_bytes()).hexdigest()}
  sources=[dict(path=row["path"] if i==0 else "evidence/qualification/unused-source-"+str(i),bytes=row["bytes"],sha256=row["sha256"],blocks=[[row["sha256"],row["bytes"]]]) for i in range(35)]
  inventory=put("evidence/inventory.json",{"schema":"vm-cache-block-source-manifest-v1","source_files":35,"sources":sources,"unique_block_bytes":row["bytes"]})
  decoded=root/"evidence/decoded-unique-blocks.bin";decoded.write_bytes(f.read_bytes())
  a=put("evidence/proof-a.json",{"schema":"vm-cache-block-archive-full-s3-reconstruction-v1","status":"FULL_REMOTE_ARCHIVE_AND_ALL_35_ORIGINAL_STREAMS_VERIFIED","bytes":1,"sha256":"a"*64,"source_inventory_sha256":inventory["sha256"],"full_get":{"bytes":1,"sha256":"a"*64},"remote_reconstruction":{"status":"ALL_SOURCE_STREAMS_RECONSTRUCTED_AND_HASHED","source_count":35,"reconstructed":[{k:r[k] for k in ("path","bytes","sha256")} for r in sources],"scratch_blob":str(decoded),"unique_block_bytes":row["bytes"],"unique_block_count":1}})
  decoder=put("evidence/decoder-v3.py",{"synthetic":"decoder bytes"})
  mdmanifest=put("evidence/metadata-manifest.json",{"remote_proof":a,"source_archive":{"sha256":"a"*64,"bytes":1}})
  members=[{"archive_member":"manifest.json","bytes":mdmanifest["bytes"],"sha256":mdmanifest["sha256"]}]+[{"archive_member":"payload/"+name,"bytes":r["bytes"],"sha256":r["sha256"]} for name,r in (("source-inventory-v1.json",inventory),("decoder-v3.py",decoder),("s3-full-readback-reconstruction-v1.json",a))]
  audit=put("evidence/metadata-audit.json",{"members":members})
  descriptor=put("evidence/metadata-descriptor.json",{"schema":"vm-cache-block-metadata-code-retention-descriptor-v1","status":"LOCAL_METADATA_CODE_RETENTION_PACKAGE_READY","remote_proof_sha256":a["sha256"],"archive":{"sha256":"b"*64,"bytes":2},"manifest":mdmanifest,"local_member_audit":audit,"member_count":len(members)})
  b=put("evidence/proof-b.json",{"schema":"vm-cache-block-metadata-code-full-s3-readback-v1","status":"METADATA_CODE_FULL_S3_READBACK_VERIFIED","full_get_verified":True,"descriptor_sha256":descriptor["sha256"],"remote_archive_reconstruction_proof_sha256":a["sha256"],"archive_sha256":"b"*64,"archive_bytes":2,"member_count":len(members),"members":members})
  for version in ("v1","v2"):put("evidence/qualification/vm-cache-block-archive-v1/vm-cache-blocks-"+version+".tar.gz",{"synthetic":"failed archive retained"})
  freeze=put("evidence/source/freeze.json",{"artifacts":[]});build=put("evidence/build/manifest.json",{})
  d={"schema":"root-reviewed-vm-cache-eviction-v1","status":"ROOT_APPROVED_EXACT_VM_CACHE_EVICTION","deletion_authorized":True,"archive_reconstruction_proof":a,"source_inventory":inventory,"metadata_descriptor":descriptor,"decoder":decoder,"archive_identity":{"sha256":"a"*64,"bytes":1},"metadata_code_full_readback_proof":b,"source_freeze":freeze,"build_manifest":build,"retained_failed_archives":["evidence/qualification/vm-cache-block-archive-v1/vm-cache-blocks-v1.tar.gz","evidence/qualification/vm-cache-block-archive-v1/vm-cache-blocks-v2.tar.gz"],"files":[row],"remote_covered_cache_paths":[row["path"]]}
  manifest=root/"manifest.json";manifest.write_text(json.dumps(d));receipt=root/"evidence/qualification/vm-cache-block-archive-v1/eviction-executor-v1/receipts/test"
  action="a"*32;put("evidence/actions/"+action+"/started.json",{"status":"STARTED","action_id":action})
  return f,manifest,hashlib.sha256(manifest.read_bytes()).hexdigest(),receipt,action
 def test_dryrun_retains_file(self):
  with tempfile.TemporaryDirectory() as t:
   root=Path(t).resolve();f,manifest,h,r,a=self.fixture(root);v=m.execute(root,manifest,h,r,guard=lambda:None)
   self.assertTrue(f.exists());self.assertEqual(v["status"],"DRY_RUN_ALL_PRECHECKS_PASSED")
 def test_tiny_exact_delete_durable_receipts(self):
  with tempfile.TemporaryDirectory() as t:
   root=Path(t).resolve();f,manifest,h,r,a=self.fixture(root)
   with patch.dict(os.environ,{"VM_CACHE_EVICTION_ACTION_ID":a}):v=m.execute(root,manifest,h,r,True,guard=lambda:None)
   self.assertFalse(f.exists());self.assertTrue((r/"0000-DONE.json").exists());self.assertEqual(v["status"],"EXACT_FILES_UNLINKED")
 def test_tampered_file_no_delete(self):
  with tempfile.TemporaryDirectory() as t:
   root=Path(t).resolve();f,manifest,h,r,a=self.fixture(root);f.write_bytes(b"changed")
   with self.assertRaises(m.Refused):m.execute(root,manifest,h,r,guard=lambda:None)
   self.assertTrue(f.exists());self.assertFalse(r.exists())
 def test_live_process_guard_before_unlink(self):
  with tempfile.TemporaryDirectory() as t:
   root=Path(t).resolve();f,manifest,h,r,a=self.fixture(root)
   def reject():raise m.Refused("LIVE_QEMU_OR_PRESERVER")
   with self.assertRaisesRegex(m.Refused,"LIVE_QEMU"):m.execute(root,manifest,h,r,guard=reject)
   self.assertTrue(f.exists())
 def test_missing_recorded_started_rejects_delete(self):
  with tempfile.TemporaryDirectory() as t:
   root=Path(t).resolve();f,manifest,h,r,a=self.fixture(root)
   with patch.dict(os.environ,{},clear=True),self.assertRaises(m.Refused):m.execute(root,manifest,h,r,True,guard=lambda:None)
   self.assertTrue(f.exists())
 def test_proof_tamper_rejected(self):
  with tempfile.TemporaryDirectory() as t:
   root=Path(t).resolve();f,manifest,h,r,a=self.fixture(root);(root/"evidence/proof-b.json").write_text("{}")
   with self.assertRaises(m.Refused):m.execute(root,manifest,h,r,guard=lambda:None)
   self.assertTrue(f.exists())
 def test_hardlink_refused(self):
  with tempfile.TemporaryDirectory() as t:
   root=Path(t).resolve();f,manifest,h,r,a=self.fixture(root);os.link(f,f.with_suffix(".alias"))
   with self.assertRaises(m.Refused):m.execute(root,manifest,h,r,guard=lambda:None)
   self.assertTrue(f.exists())

 def test_frozen_candidate_refused(self):
  with tempfile.TemporaryDirectory() as t:
   root=Path(t).resolve();f,manifest,h,r,a=self.fixture(root);d=json.loads(manifest.read_text());p=root/"evidence/source/freeze.json";p.write_text(json.dumps({"artifacts":[{"path":d["files"][0]["path"]}]}));d["source_freeze"].update(bytes=p.stat().st_size,sha256=hashlib.sha256(p.read_bytes()).hexdigest());manifest.write_text(json.dumps(d));h=hashlib.sha256(manifest.read_bytes()).hexdigest()
   with self.assertRaisesRegex(m.Refused,"FROZEN"):m.execute(root,manifest,h,r,guard=lambda:None)
   self.assertTrue(f.exists())
 def test_symlink_ancestor_refused(self):
  with tempfile.TemporaryDirectory() as t:
   root=Path(t).resolve();f,manifest,h,r,a=self.fixture(root);folder=f.parent;moved=folder.with_name("moved");folder.rename(moved);folder.symlink_to(moved,target_is_directory=True)
   with self.assertRaisesRegex(m.Refused,"SYMLINK"):m.execute(root,manifest,h,r,guard=lambda:None)
   self.assertTrue((moved/f.name).exists())
 def test_all_files_prechecked_before_first_unlink(self):
  with tempfile.TemporaryDirectory() as t:
   root=Path(t).resolve();f,manifest,h,r,a=self.fixture(root);d=json.loads(manifest.read_text());bad=dict(d["files"][0],path="evidence/qualification/missing-cache.bin");d["files"].append(bad);d["remote_covered_cache_paths"].append(bad["path"]);manifest.write_text(json.dumps(d));h=hashlib.sha256(manifest.read_bytes()).hexdigest()
   with patch.dict(os.environ,{"VM_CACHE_EVICTION_ACTION_ID":a}),self.assertRaises(m.Refused):m.execute(root,manifest,h,r,True,guard=lambda:None)
   self.assertTrue(f.exists());self.assertFalse(r.exists())
