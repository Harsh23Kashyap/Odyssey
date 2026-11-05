import importlib.util,json,subprocess,sys,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location("execute_fixture_candidate",HERE/"execute_fixture.py")
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
class ExecutionTests(unittest.TestCase):
 def doc(self):return {"source_freeze":{"sha256":"source","build_manifest_sha256":"build"}}
 def test_container_is_offline_readonly_bounded_and_gets_no_actual_credentials(self):
  argv=m.command("sha256:image",Path("/bundle"),Path("/overlay"),Path("/fixture"),Path("/scratch"),Path("/results"),Path("/tls"),"owned")
  for flag,value in [("--network=none",None),("--read-only",None),("--memory=768m",None),("--memory-swap=768m",None),("--cpus=2",None),("--pids-limit=96",None),("--cap-drop=ALL",None),("--security-opt=no-new-privileges",None)]:
   self.assertIn(flag,argv)
  self.assertNotIn("AWS_ACCESS_KEY_ID",str(argv));self.assertNotIn("READ_URL",str(argv))
  self.assertIn("type=bind,src=/tls,dst=/fixture-tls,readonly",argv)
  self.assertNotIn("src=/tls,dst=/output",str(argv))
 def test_staging_failure_retained_and_both_owned_containers_cleaned(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);stage=root/"stage";stage.mkdir()
   fake=SimpleNamespace(stage=lambda *a:(_ for _ in ()).throw(ValueError("bad archive")))
   with patch.dict(sys.modules,{"stage_runtime_inputs":fake}),patch.object(m.subprocess,"run",return_value=SimpleNamespace(returncode=1)) as cleanup:
    with self.assertRaisesRegex(ValueError,"bad archive"):m.execute(stage,root,self.doc(),{})
   result=json.loads((stage/"results/execution.json").read_text())
   self.assertEqual(result["status"],"FAILED_RETAINED");self.assertIsNone(result["query_success"])
   self.assertFalse(result["query_started"]);self.assertFalse(result["campaign_admission"])
   self.assertEqual(len([x for x in cleanup.call_args_list if x.args[0][:3]==["docker","rm","--force"]]),2)
   self.assertTrue(all(x["name"].startswith("granular-current-bootstrap-") for x in result["cleanup_owned_containers"]))
 def test_cleanup_timeout_preserves_original_error_and_terminal_record(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);fake=SimpleNamespace(stage=lambda *a:(_ for _ in ()).throw(ValueError("original staging failure")))
   with patch.dict(sys.modules,{"stage_runtime_inputs":fake}),patch.object(m.subprocess,"run",side_effect=subprocess.TimeoutExpired("docker",30)):
    with self.assertRaisesRegex(ValueError,"original staging failure"):m.execute(root,root,self.doc(),{})
   result=json.loads((root/"results/execution.json").read_text())
   self.assertEqual(result["error"]["message"],"original staging failure")
   self.assertEqual(len(result["cleanup_owned_containers"]),2)
 def test_request_is_exact_current_build_full_trace(self):
  req=HERE/"current-request-v1.json"
  self.assertEqual(m.sha(req),m.REQUEST_SHA)
  request=json.loads(req.read_text())
  self.assertTrue(request["trace_enabled"]);self.assertEqual(request["spec"]["query"],"Q6")
  self.assertEqual(request["expected_identities"]["build"],"abb21034d154c6129e7dd73bfd63cc4e29f4f91759c0ac7245ac3daa375d1aad")
 def test_private_material_scan_quarantines_split_marker_without_export(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);out=root/"results";out.mkdir()
   (out/"public.txt").write_text("public certificate metadata")
   (out/"copied-key.txt").write_bytes(b"x"*65530+bytes([10])+b"-----BEGIN PRIVATE KEY-----"+bytes([10])+b"test-only")
   observed=m.scan_private_material(out,root/"private-quarantine")
   self.assertTrue(observed["found"]);self.assertFalse((out/"copied-key.txt").exists())
   self.assertTrue((root/"private-quarantine/copied-key.txt").is_file())
   self.assertTrue((out/"public.txt").is_file())
 def test_actual_container_guard_rejects_each_incomplete_capture_flag(self):
  import ast
  source=ast.parse((HERE/"full_bootstrap_container-runtime-v4.py").read_text())
  fn=next(n for n in source.body if isinstance(n,ast.FunctionDef) and n.name=="require_complete_capture")
  namespace={};exec(compile(ast.Module(body=[fn],type_ignores=[]),"actual_capture_guard","exec"),namespace)
  check=namespace["require_complete_capture"]
  complete={"status":"COMPLETE","trace_complete":True,"resources_complete":True,"archive_complete":True,"final_workspace_cleanup":True}
  check(complete)
  for field in ("trace_complete","resources_complete","archive_complete","final_workspace_cleanup"):
   for unavailable in (None,False,0,1):
    with self.subTest(field=field,value=unavailable),self.assertRaises(ValueError):check({**complete,field:unavailable})
 def test_source_marker_literal_is_retained_but_known_key_copy_is_quarantined(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);out=root/"results";out.mkdir()
   (out/"source.py").write_bytes(b'markers=(b"-----BEGIN PRIVATE KEY-----",)')
   key=b"random-test-key-body-that-must-never-be-exported"
   (out/"copied-material.bin").write_bytes(b"prefix"+key+b"suffix")
   observed=m.scan_private_material(out,root/"private",key)
   self.assertEqual(observed["quarantined_paths"],["copied-material.bin"])
   self.assertTrue((out/"source.py").is_file())
 def test_pem_crlf_is_quarantined(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);out=root/"results";out.mkdir()
   (out/"key").write_bytes(b"-----BEGIN PRIVATE KEY-----"+bytes([13,10])+b"test")
   self.assertTrue(m.scan_private_material(out,root/"private")["found"])
if __name__=="__main__":unittest.main()
