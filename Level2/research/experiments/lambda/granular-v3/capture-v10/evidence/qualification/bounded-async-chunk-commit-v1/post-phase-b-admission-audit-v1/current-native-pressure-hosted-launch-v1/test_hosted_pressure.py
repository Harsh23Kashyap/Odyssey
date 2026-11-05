import importlib.util,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch,Mock
HERE=Path(__file__).resolve().parent
s=importlib.util.spec_from_file_location("pressurehost",HERE/"run_hosted_pressure.py");m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
class HostedPressureTests(unittest.TestCase):
 def test_docker_only_fixture_cli_and_unchanged_telemetry_hosting(self):
  argv=m.docker_base(Path("/stage-host"),Path("/source-host"),Path("/results"),Path("/recipe"),Path("binding-plan-v1.json"),Path("/tls-host"),"specific-container")
  for x in ("--memory=768m","--memory-swap=768m","--cpus=2","--pids-limit=96","--network=none","--read-only","/var/lang/bin/python3.12","/qualification/pressure_fixture.py"):
   self.assertIn(x,argv)
  self.assertIn("--name",argv);self.assertNotIn("--rm",argv);self.assertIn("/results:/results:rw",argv)
  self.assertEqual(argv[argv.index("--timeout-seconds")+1],"120")
 def test_container_identity_matches_host_ownership_without_permission_weakening(self):
  import os,stat
  with patch.object(m.os,"getuid",return_value=1001),patch.object(m.os,"getgid",return_value=1001):
   argv=m.docker_base(Path("/stage"),Path("/source"),Path("/results"),Path("/recipe"),Path("binding-plan-v1.json"),Path("/tls"),"container")
  self.assertEqual(argv[argv.index("--user")+1],"1001:1001")
  self.assertEqual(argv[argv.index("--workdir")+1],"/tmp")
  with tempfile.TemporaryDirectory() as d:
   stage=Path(d)/"stage";stage.mkdir(mode=0o700);key=stage/"key.pem";key.write_bytes(b"test-key");key.chmod(0o600)
   argv=m.docker_base(stage,stage,stage,stage,Path("binding-plan-v1.json"),stage,"container")
   self.assertEqual(argv[argv.index("--user")+1],str(stage.stat().st_uid)+":"+str(stage.stat().st_gid))
   self.assertEqual(stat.S_IMODE(stage.stat().st_mode),0o700);self.assertEqual(stat.S_IMODE(key.stat().st_mode),0o600)
  src=(HERE/"run_hosted_pressure.py").read_text()
  self.assertIn("CONTAINER_HOST_UID_GID_BINDING",src)
  self.assertIn('"observed_uid":ids["Uid"]',src);self.assertIn('"observed_gid":ids["Gid"]',src)
 def test_input_set_uses_probe_not_query_data_and_exact_total(self):
  doc=json.loads((HERE/"download-inputs.json").read_text())
  self.assertEqual(len(doc["objects"]),5);self.assertEqual(doc["total_bytes"],sum(x["bytes"] for x in doc["objects"]))
  self.assertEqual({x["filename"] for x in doc["objects"]},{"native-result.zip","native-package.zip","image.tar","overlay.tar.gz","probe.zip"})
  self.assertNotIn("lineitem",(HERE/"download-inputs.json").read_text())
 def test_reuses_proven_probe_extractor(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);dest=root/"remote-trace-probe";dest.write_bytes(b"fixture")
   helper=Mock();helper.extract_probe_archive.return_value={"status":"verified"}
   with patch.object(m,"load",return_value=helper),patch.object(m,"sha",return_value=m.PROBE_SHA):
    result=m.stage_probe(root/"probe.zip",dest,None)
   self.assertEqual(result["status"],"verified")
   args=helper.extract_probe_archive.call_args.args
   self.assertEqual(args[2],{"path":"remote-trace-probe","bytes":11416840,"sha256":m.PROBE_SHA,"mode":0o755})
 def test_workflow_eight_independent_bounded_jobs(self):
  wf=(HERE/"workflow-candidate.yml").read_text()
  for sid in ("on-warm20","off-warm20","on-fresh1","on-fresh2","off-fresh1","off-fresh2","failure-trace_cap","failure-collector_sink_failure"):self.assertIn(sid,wf)
  for token in ("timeout-minutes: 30","max-parallel: 2","ubuntu-24.04","CURRENT_NATIVE_PRESSURE_REVIEW_SHA256","retention-days: 7"):self.assertIn(token,wf)
  self.assertNotIn("AWS_ACCESS_KEY",wf);self.assertNotIn("lambda invoke",wf)
 def test_process_cleanup_and_private_key_outside_results(self):
  src=(HERE/"run_hosted_pressure.py").read_text()
  for token in ('"docker","rm","-f",container_name','(tls/"key.pem").unlink()','"RAW_RESULT_512_MIB_THRESHOLD"','"controller_start_ticks"','"container_start_ticks"','"job_id":os.environ["GITHUB_JOB"]+":"+scenario'):self.assertIn(token,src)
  compile(src,"pressurehost","exec")
 def test_actual27_source_binding_matches_frozen_paths(self):
  import ast,hashlib
  root=HERE.parents[4];recipe=HERE.parent/"current-native-pressure-qualification-v1"
  binding=json.loads((recipe/"binding-plan-v1.json").read_text());freeze=json.loads((root/"evidence/source/freeze.json").read_text())
  frozen={x["path"]:x for x in freeze["artifacts"]}
  tree=ast.parse((recipe/"pressure_fixture.py").read_text());expected=None
  for node in ast.walk(tree):
   if isinstance(node,ast.Assign) and any(isinstance(x,ast.Name) and x.id=="source_paths" for x in node.targets) and isinstance(node.value,ast.List):
    expected={x.right.value for x in node.value.elts if isinstance(x,ast.BinOp) and isinstance(x.right,ast.Constant)}
    break
  self.assertEqual(len(expected),27);self.assertEqual({x["path"] for x in binding["current_probe_sources"]},expected)
  for row in binding["current_probe_sources"]:
   p=root/row["path"];self.assertEqual(hashlib.sha256(p.read_bytes()).hexdigest(),row["sha256"]);self.assertEqual(frozen[row["path"]]["sha256"],row["sha256"])
 def test_actual_supplemental_probe_is_derived_c407_source(self):
  import hashlib
  root=HERE.parents[4];binding=json.loads((HERE.parent/"current-native-pressure-qualification-v1/binding-plan-v1.json").read_text());rows=binding["supplemental_probe_files"]
  self.assertEqual(len(rows),3);self.assertEqual({x["staged_path"] for x in rows},{"Cargo.toml","Cargo.lock","src/remote_trace_probe.rs"})
  for row in rows:
   p=root/row["path"];self.assertEqual(p.stat().st_size,row["bytes"]);self.assertEqual(hashlib.sha256(p.read_bytes()).hexdigest(),row["sha256"])
  source=next(x for x in rows if x["staged_path"]=="src/remote_trace_probe.rs")
  self.assertEqual(source["sha256"],"fdf62ef60cad6203bd81afcd98337fe94e67653a8bdc71f782ca4e14cf35701a")
 def test_corrected_scanner_distinguishes_source_literal_and_actual_key(self):
  helper=m.load(HERE.parent/"current-bootstrap-qualification-v1/execute_fixture.py")
  with tempfile.TemporaryDirectory() as d:
   r=Path(d);out=r/"results";out.mkdir()
   (out/"source.py").write_bytes(b'marker=b"-----BEGIN PRIVATE KEY-----"')
   key=b"-----BEGIN PRIVATE KEY-----"+bytes([10])+b"fixture-actual-key"+bytes([10])
   (out/"leaked.txt").write_bytes(key)
   report=helper.scan_private_material(out,r/"quarantine",key)
   self.assertEqual(report["quarantined_paths"],["leaked.txt"]);self.assertTrue((out/"source.py").is_file())
  src=(HERE/"run_hosted_pressure.py").read_text()
  for token in ('shutil.copytree(stage/"source-bundle",output/"source-bundle")',
                'output/"download-proof.json"','output/"execution-sources"',
                'scanner.scan_private_material(output,work/"quarantined-private-material",key_material)',
                '"worker_sha256":observed_binaries["worker"]','"worker_package_sha256":observed_worker_package'):
   self.assertIn(token,src)
if __name__=="__main__":unittest.main()
