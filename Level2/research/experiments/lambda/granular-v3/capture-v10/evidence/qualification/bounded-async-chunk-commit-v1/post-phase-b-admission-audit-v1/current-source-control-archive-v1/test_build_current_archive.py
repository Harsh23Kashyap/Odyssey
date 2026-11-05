import hashlib,importlib.util,json,os,stat,tempfile,unittest
from pathlib import Path
HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location("source_control_archive",HERE/"build_current_archive.py")
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)

def write(path,data,mode=0o644):
 path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(data);path.chmod(mode)

class CurrentArchiveBuilderTests(unittest.TestCase):
 def fixture(self,root):
  src1=b"alpha source\n";src2=b"beta evidence\n"
  rows=[]
  for rel,data in [("python/a.py",src1),("evidence/logs/b.json",src2)]:
   write(root/rel,data,0o640)
   sha=hashlib.sha256(data).hexdigest()
   cas=f"evidence/source/objects/{sha}"
   write(root/cas,data,0o444)
   rows.append({"path":rel,"archived_path":cas,"bytes":len(data),"sha256":sha})
  freeze={"schema_version":3,"status":"FROZEN","artifacts":rows}
  fb=(json.dumps(freeze,sort_keys=True,separators=(",",":"))+"\n").encode()
  bdoc={"schema_version":5,"source_freeze_sha256":hashlib.sha256(fb).hexdigest()}
  bb=(json.dumps(bdoc,sort_keys=True,separators=(",",":"))+"\n").encode()
  return fb,bb,hashlib.sha256(fb).hexdigest(),hashlib.sha256(bb).hexdigest()
 def test_archive_roundtrip_members_and_modes(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td);fb,bb,fh,bh=self.fixture(root);out=root/"out"
   result=m.build(root,out,fb,bb,fh,bh,expected_count=2,max_raw=1024*1024,max_compressed=1024*1024,free_floor=0)
   d=json.loads((out/"archive-descriptor-v1.json").read_text())
   self.assertEqual(result["member_count"],4)
   self.assertEqual(d["status"],"LOCAL_FULL_ARCHIVE_AND_ALL_MEMBERS_VERIFIED_PENDING_REMOTE_GET")
   audit=json.loads((out/"local-member-audit-v1.json").read_text())
   self.assertTrue(audit["all_members_verified"])
   rows={x["path"]:x for x in audit["members"]}
   self.assertEqual(rows["python/a.py"]["mode"],0o640)
   self.assertEqual(rows[m.CONTROL_FREEZE]["sha256"],fh)
 def test_refuses_source_body_drift(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td);fb,bb,fh,bh=self.fixture(root)
   bad=root/"evidence/source/objects"/json.loads(fb)["artifacts"][0]["sha256"]
   bad.chmod(0o644);bad.write_bytes(b"bad")
   with self.assertRaisesRegex(m.Refusal,"CAS_SIZE_DRIFT|CAS_CONTENT_SHA"):m.build(root,root/"out",fb,bb,fh,bh,2,1024*1024,1024*1024,0)
 def test_refuses_symlinked_source(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td);fb,bb,fh,bh=self.fixture(root)
   target=root/"python/a.py";target.unlink();target.symlink_to(root/"evidence/logs/b.json")
   with self.assertRaisesRegex(m.Refusal,"PATH_SYMLINK"):m.build(root,root/"out",fb,bb,fh,bh,2,1024*1024,1024*1024,0)
 def test_refuses_changed_control_binding(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td);fb,bb,fh,bh=self.fixture(root)
   with self.assertRaisesRegex(m.Refusal,"FREEZE_SHA_MISMATCH"):m.build(root,root/"out",fb,bb,"0"*64,bh,2,1024*1024,1024*1024,0)
 def test_refuses_overwrite(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td);fb,bb,fh,bh=self.fixture(root);out=root/"out";out.mkdir()
   (out/"manifest-v1.json").write_text("{}")
   with self.assertRaisesRegex(m.Refusal,"OUTPUT_ALREADY_EXISTS"):m.build(root,out,fb,bb,fh,bh,2,1024*1024,1024*1024,0)

if __name__=="__main__":unittest.main()
