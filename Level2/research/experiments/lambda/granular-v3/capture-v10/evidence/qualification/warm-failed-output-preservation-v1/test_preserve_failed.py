import hashlib,json,os,subprocess,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
TEMPLATE=HERE.parent/"warm-output-preservation-template-v1"
sys.path.insert(0,str(HERE));sys.path.insert(0,str(TEMPLATE))
import preserve_failed,prepare_failed
from test_archive_core import FakeS3

def make_rows(source):
 rows=[]
 for p in sorted(x for x in source.rglob("*") if x.is_file()):
  st=p.lstat();data=p.read_bytes()
  rows.append({"path":p.relative_to(source).as_posix(),"bytes":len(data),
   "sha256":hashlib.sha256(data).hexdigest(),"mode":st.st_mode&0o777,
   "dev":st.st_dev,"inode":st.st_ino,"mtime_ns":st.st_mtime_ns})
 st=source.lstat()
 return rows,{"dev":st.st_dev,"inode":st.st_ino,"mode":st.st_mode&0o777,"mtime_ns":st.st_mtime_ns}

class FailedArchiveTests(unittest.TestCase):
 def test_cli_help_imports_pinned_sibling_without_pythonpath(self):
  env=os.environ.copy();env.pop("PYTHONPATH",None)
  proc=subprocess.run([sys.executable,str(HERE/"preserve_failed.py"),"--help"],
   cwd=Path.cwd(),env=env,text=True,capture_output=True,timeout=10)
  self.assertEqual(proc.returncode,0,proc.stderr)
  self.assertIn("--execute-reviewed",proc.stdout)

 def setup_fixture(self,td):
  root=Path(td);source=root/"captured";base=source/"scenario/failure-trace_cap/capture"
  (base/"uploaded-objects").mkdir(parents=True)
  files={
   "scenario/failure-trace_cap/capture/uploaded-objects/a.body":b"captured-request-body",
   "scenario/failure-trace_cap/capture/telemetry-extension.bin":b"helper",
   "scenario/failure-trace_cap/capture/supplemental-pressure-probe.bin":b"probe",
   "scenario/failure-trace_cap/capture/report.json":b'{"complete":false}',
   "scenario/failure-trace_cap/capture/evidence.json":b'{"complete":false}',
   "scenario/failure-trace_cap/capture/partial-round-results.json":b"[]",
   "guest-exit-code.txt":b"1\n",
  }
  for rel,data in files.items():
   p=source/rel;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(data)
  rows,ident=make_rows(source)
  selected_scope=prepare_failed.SELECTED_SCOPE
  manifest={"run_id":prepare_failed.RUN_ID,"scenario_id":prepare_failed.SCENARIO,
   "source_dev":ident["dev"],"source_inode":ident["inode"],"source_mode":ident["mode"],
   "source_mtime_ns":ident["mtime_ns"],"files":rows,"selected_scope":selected_scope,
   "terminal":{"classification":"FAILED_FAIL_CLOSED_DIAGNOSTIC"}}
  review={"manifest_sha256":"a"*64}
  mp=root/"manifest.json";rp=root/"review.json"
  mp.write_text(json.dumps(manifest));rp.write_text(json.dumps(review))
  return root,source,mp,rp,manifest

 def test_failed_terminal_archive_runs_full_get_and_preserves_failed_label(self):
  with tempfile.TemporaryDirectory() as td:
   root,source,mp,rp,manifest=self.setup_fixture(td);run=Path(td)/"runs"/"one"
   s3=FakeS3()
   with patch.object(prepare_failed,"SOURCE_REL",Path("captured")), \
        patch.object(prepare_failed,"verify_reviewed_inventory",return_value={"terminal_classification":"FAILED_FAIL_CLOSED_DIAGNOSTIC"}), \
        patch.object(preserve_failed,"require_no_users"):
    out=preserve_failed.archive_failure(s3=s3,manifest_path=mp,review_path=rp,root=root,
     run_dir=run,headroom=lambda:10**12)
   self.assertEqual(out["terminal_classification"],"FAILED_FAIL_CLOSED_DIAGNOSTIC")
   self.assertFalse(out["workload_passed"]);self.assertFalse(out["reclaim_authorized"])
   proof=json.loads((run/"remote-proof.json").read_text())
   self.assertEqual(proof["status"],"REMOTE_ARCHIVE_ALL_MEMBERS_AND_COMPRESSED_SHA_VERIFIED")
   self.assertEqual(proof["file_count"],len(manifest["files"]))
   self.assertEqual(s3.complete_calls,1);self.assertTrue(source.is_dir())

 def test_pass_terminal_cannot_enter_failed_archive_route(self):
  with tempfile.TemporaryDirectory() as td:
   root,source,mp,rp,manifest=self.setup_fixture(td);manifest["terminal"]["classification"]="PASSED_DIAGNOSTIC_ONLY"
   mp.write_text(json.dumps(manifest));s3=FakeS3()
   with patch.object(prepare_failed,"SOURCE_REL",Path("captured")), \
        patch.object(prepare_failed,"verify_reviewed_inventory",return_value={"terminal_classification":"PASSED_DIAGNOSTIC_ONLY"}), \
        patch.object(preserve_failed,"require_no_users"):
    with self.assertRaisesRegex(ValueError,"FAILED_TERMINAL_CLASSIFICATION_REQUIRED"):
     preserve_failed.archive_failure(s3=s3,manifest_path=mp,review_path=rp,root=root,
      run_dir=Path(td)/"run",headroom=lambda:10**12)
   self.assertEqual(s3.created,[])

 def test_review_failure_stops_before_archive_creation(self):
  with tempfile.TemporaryDirectory() as td:
   root,source,mp,rp,_=self.setup_fixture(td);s3=FakeS3()
   with patch.object(prepare_failed,"SOURCE_REL",Path("captured")), \
        patch.object(prepare_failed,"verify_reviewed_inventory",side_effect=ValueError("review mismatch")), \
        patch.object(preserve_failed,"require_no_users"):
    with self.assertRaisesRegex(ValueError,"review mismatch"):
     preserve_failed.archive_failure(s3=s3,manifest_path=mp,review_path=rp,root=root,
      run_dir=Path(td)/"run",headroom=lambda:10**12)
   self.assertEqual(s3.created,[])

if __name__=="__main__":unittest.main()
