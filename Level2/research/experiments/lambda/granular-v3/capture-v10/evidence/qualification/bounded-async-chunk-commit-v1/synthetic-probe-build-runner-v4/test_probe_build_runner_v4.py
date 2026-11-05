import importlib.util,tempfile,unittest
from pathlib import Path
H=Path(__file__).resolve().parent;S=importlib.util.spec_from_file_location("p4",H/"probe_build_runner_v4.py");M=importlib.util.module_from_spec(S);S.loader.exec_module(M)
class T(unittest.TestCase):
 def test_current_authority_and_disabled(self):
  c,i=M.authority();self.assertEqual(c["source"]["candidate_manifest_sha256"],M.SOURCE);self.assertIs(c["execution_allowed"],False)
 def test_probe_only_command(self):
  x=M.command("/cargo");self.assertEqual(x,["/cargo","build","--offline","--locked","--target","x86_64-unknown-linux-gnu","--bin","remote-trace-probe","-j2"]);self.assertNotIn("bootstrap",x)
 def test_overlay_isolated_copy(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d);(p/"src/bin").mkdir(parents=True);(p/"src/bin/worker_remote_trace.rs").write_bytes((M.ROOT/"src/bin/worker_remote_trace.rs").read_bytes());(p/"src/worker_chunk_ipc.rs").parent.mkdir(parents=True,exist_ok=True);(p/"src/worker_chunk_ipc.rs").write_bytes((M.ROOT/"src/worker_chunk_ipc.rs").read_bytes());(p/"src/bin/remote_trace_probe.rs").write_bytes((M.ROOT/"src/bin/remote_trace_probe.rs").read_bytes());r=M.overlay(p);self.assertFalse(r["production_tree_modified"]);self.assertEqual(M.hf(p/"src/bin/remote_trace_probe.rs"),(M.PROBE_SHA,M.PROBE_BYTES))
 def test_execution_review_fail_closed(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/"r";p.write_text("{}")
   with self.assertRaises(M.Refusal):M.review_exec(p,M.sha(b"{}"),"0"*64)
 def test_workflow_limits_and_inputs(self):
  x=(H/"hosted-probe-only-candidate.yml").read_text()
  for s in ("workflow_dispatch:","timeout-minutes: 120","HOSTED_NATIVE_SOURCE_READ_URL","execution_review_sha256",'run-id: "41995213269"',"cancel-in-progress: false","job_window_guard.py","probe_build_runner_v4.py"):self.assertIn(s,x)
  self.assertNotIn("matrix:",x);self.assertNotIn("aws lambda",x.lower())
if __name__=="__main__":unittest.main()
