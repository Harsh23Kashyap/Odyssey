import hashlib,importlib.util,json,tempfile,time,unittest,zipfile
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).resolve().parent
s=importlib.util.spec_from_file_location("retainer",HERE/"retain_current_bootstrap_zip.py");m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
class RetentionTests(unittest.TestCase):
 def test_hash_all_members_and_select_only_bounded_safe_metadata(self):
  with tempfile.TemporaryDirectory() as d:
   r=Path(d);zpath=r/"artifact.zip";out=r/"out";out.mkdir()
   entries={"results/execution.json":b"{}", "results/fixture-status.json":b'{"status":"failed"}',"source/snapshot.py":b"source-bytes","runtime/private-key.json":b"do-not-select","runtime/observation.json":b'{"ok":true}'}
   with zipfile.ZipFile(zpath,"w") as z:
    for name,data in entries.items():z.writestr(name,data)
   result=m.inspect_zip(zpath,out)
   self.assertEqual(result["member_count"],5)
   for row in result["members"]:self.assertEqual(row["sha256"],hashlib.sha256(entries[row["path"]]).hexdigest())
   self.assertEqual([x["selection"] for x in result["members"] if "private-key" in x["path"]],["RAW_ARCHIVE_ONLY"])
   self.assertFalse(any(b"do-not-select" in p.read_bytes() for p in (out/"selected").iterdir()))
 def test_failed_terminal_allowed_pending_running_refused(self):
  with patch.multiple(m,ARTIFACT=9,ARTIFACT_BYTES=10,ARTIFACT_SHA="a"*64):
   artifact={"id":9,"name":m.ARTIFACT_NAME,"size_in_bytes":10,"digest":"sha256:"+"a"*64,"expired":False,"workflow_run":{"id":m.RUN}}
   run={"id":m.RUN,"status":"completed","conclusion":"failure","head_sha":m.HEAD_SHA};m.validate_metadata(artifact,run)
   run["status"]="in_progress"
   with self.assertRaisesRegex(m.Refusal,"GITHUB_RUN_BINDING"):m.validate_metadata(artifact,run)
 def test_path_and_symlink_refusal(self):
  for mode in ("path","link"):
   with tempfile.TemporaryDirectory() as d:
    r=Path(d);out=r/"out";out.mkdir();p=r/"x.zip"
    with zipfile.ZipFile(p,"w") as z:
     info=zipfile.ZipInfo("../execution.json" if mode=="path" else "execution.json")
     if mode=="link":info.external_attr=0o120777<<16
     z.writestr(info,b"x")
    with self.assertRaises(m.Refusal):m.inspect_zip(p,out)
 def test_deadline_and_oversized_selection(self):
  with tempfile.TemporaryDirectory() as d:
   r=Path(d);out=r/"out";out.mkdir();p=r/"x.zip"
   with zipfile.ZipFile(p,"w") as z:z.writestr("execution.json",b"x"*(m.MAX_SELECTED_MEMBER+1))
   result=m.inspect_zip(p,out);self.assertEqual(result["members"][0]["selection"],"RAW_ARCHIVE_ONLY");self.assertEqual(result["selected_bytes"],0)
   other=r/"other";other.mkdir()
   with self.assertRaisesRegex(m.Refusal,"ZIP_AUDIT_DEADLINE"):m.inspect_zip(p,other,time.monotonic()-1)
if __name__=="__main__":unittest.main()
