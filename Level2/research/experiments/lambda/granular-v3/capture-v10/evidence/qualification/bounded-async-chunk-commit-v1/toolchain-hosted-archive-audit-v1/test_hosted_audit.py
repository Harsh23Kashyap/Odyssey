import hashlib,importlib.util,io,json,os,pathlib,subprocess,sys,tempfile,time,unittest
from unittest.mock import patch
HERE=pathlib.Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location("hosted",HERE/"hosted_audit.py");m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
class Tests(unittest.TestCase):
 def test_actual_auditor_and_review_pins(self):
  self.assertEqual(m.sha(m.AUDITOR)[0],m.AUDITOR_SHA);self.assertEqual(m.sha(m.REVIEW)[0],m.REVIEW_SHA)
 def test_bounded_command_bytes_and_cap(self):
  with tempfile.TemporaryDirectory() as d:
   real=subprocess.Popen
   def fake(argv,**kw):return real([sys.executable,"-c","import sys;sys.stdout.buffer.write(b'x'*100)"],**kw)
   with patch.object(m.subprocess,"Popen",side_effect=fake):
    p=pathlib.Path(d)/"good";self.assertEqual(m.bounded_gh([],p,100,3,time.monotonic()+5),100);self.assertEqual(p.read_bytes(),b"x"*100)
    with self.assertRaisesRegex(m.Refusal,"GITHUB_OUTPUT_CAP"):m.bounded_gh([],pathlib.Path(d)/"bad",99,3,time.monotonic()+5)
 def test_command_timeout_sanitized(self):
  with tempfile.TemporaryDirectory() as d:
   real=subprocess.Popen
   def fake(argv,**kw):return real([sys.executable,"-c","import time;time.sleep(5)"],**kw)
   with patch.object(m.subprocess,"Popen",side_effect=fake):
    with self.assertRaisesRegex(m.Refusal,"GITHUB_DOWNLOAD_TIMEOUT"):m.bounded_gh([],pathlib.Path(d)/"slow",100,0.02,time.monotonic()+5)
 def test_fixed_run_digest_constants(self):
  self.assertEqual(m.RUN,41995213269);self.assertEqual(m.ARTIFACT,13399244218);self.assertEqual(m.ZIP_SIZE,693642301);self.assertEqual(len(m.ZIP_SHA),64)
 def test_workflow_scope_and_output_only(self):
  import yaml
  text=(HERE/"workflow-candidate.yml").read_text();w=yaml.load(text,Loader=yaml.BaseLoader)
  self.assertEqual(w["on"]["push"],{"branches":["codex/lambda-granular-v3-r10"],"paths":[".github/workflows/edinburgh-granular-v3-toolchain-archive-audit.yml"]})
  self.assertEqual(w["permissions"],{"actions":"read","contents":"read"});j=w["jobs"]["audit"]
  self.assertEqual(j["timeout-minutes"],"20")
  uses=[s for s in j["steps"] if "uses" in s]
  self.assertEqual(uses[0]["uses"],"actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683")
  self.assertEqual(uses[1]["uses"],"actions/upload-artifact@ea165f8d65b6e75b540449e92b4886f43607fa02")
  self.assertEqual(uses[1]["with"]["path"],"${{ runner.temp }}/toolchain-audit-results/")
  self.assertNotIn("AWS_ACCESS_KEY_ID",text);self.assertNotIn("AWS_SECRET_ACCESS_KEY",text)
 def test_metadata_wrong_head_refused(self):
  with tempfile.TemporaryDirectory() as d:
   a={"id":m.ARTIFACT,"name":"hosted-native-toolchain-"+str(m.RUN),"size_in_bytes":m.ZIP_SIZE,"expired":False,"workflow_run":{"id":m.RUN},"digest":"sha256:"+m.ZIP_SHA}
   r={"id":m.RUN,"status":"completed","conclusion":"success","head_sha":"wrong"}
   def fake(args,dest,*rest):dest.write_text(json.dumps(a if dest.name=="artifact.json" else r))
   with patch.object(m,"bounded_gh",side_effect=fake):
    with self.assertRaisesRegex(m.Refusal,"TOOLCHAIN_RUN_IDENTITY"):m.metadata(pathlib.Path(d),time.monotonic()+10)
if __name__=="__main__":unittest.main()
