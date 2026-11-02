import ast,importlib.util,json,subprocess,sys,tempfile,hashlib,http.client,threading
from http.server import ThreadingHTTPServer
from types import SimpleNamespace
from unittest.mock import patch
from pathlib import Path
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2]
v1=ROOT/"evidence/qualification/repaired-instrument-warm-protocol-v1"
def load(path,name):
 spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);sys.modules[name]=m;spec.loader.exec_module(m);return m
stage=load(HERE/"stage_input_bundle_v2.py","stage_v2_under_test")
prep=load(HERE/"prepare_vm_sources_v2.py","prep_v2_under_test")
member_verifier=load(HERE/"source/verify_python_overlay_members.py","overlay_members_under_test")
copy_inputs=load(HERE/"source/copy_guest_inputs.py","copy_guest_inputs_under_test")
fixture=v1/"source/pressure_fixture.py"
fixture_v2=load(HERE/"pressure_fixture_v2.py","pressure_fixture_v2_under_test")
class V2StagingTests(__import__("unittest").TestCase):
 def test_actual_fixture_source_paths_are_present_in_frozen_closure(self):
  tree=ast.parse(fixture.read_text());paths=None
  for node in ast.walk(tree):
   if isinstance(node,ast.Assign) and any(isinstance(t,ast.Name) and t.id=="source_paths" for t in node.targets):
    paths=[n.value for n in ast.walk(node.value) if isinstance(n,ast.Constant) and isinstance(n.value,str) and ("/" in n.value or n.value in ("Cargo.toml","Cargo.lock"))];break
  self.assertIsNotNone(paths)
  frozen=set(stage.frozen_source_bundle())
  normalized={"source-root/"+p for p in paths}
  self.assertTrue(normalized.issubset(frozen),sorted(normalized-frozen))
  self.assertEqual(len(normalized),27)
 def test_trusted_member_verifier_checks_tiny_overlay_and_rejects_corruption(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td);overlay=root/"overlay";(overlay/"pkg").mkdir(parents=True)
   payload=b"known overlay member";member=overlay/"pkg"/"module.py";member.write_bytes(payload);member.chmod(0o644)
   manifest={"entries":[{"type":"directory","path":"pkg","bytes":0,"mode":"0o755","sha256":None},
    {"type":"file","path":"pkg/module.py","bytes":len(payload),"mode":"0o644","sha256":hashlib.sha256(payload).hexdigest()}]}
   raw=json.dumps(manifest,sort_keys=True).encode();(overlay/"overlay-files.sha256.json").write_bytes(raw)
   output=root/"out";output.mkdir();receipt=output/"verified.json"
   result=member_verifier.verify(overlay,receipt,hashlib.sha256(raw).hexdigest())
   self.assertEqual(result["status"],"OVERLAY_MEMBERS_VERIFIED")
   self.assertEqual((result["verified_files"],result["verified_directories"]),(1,1))
   member.write_bytes(b"changed overlay member")
   with self.assertRaisesRegex(ValueError,"OVERLAY_SIZE_MISMATCH|OVERLAY_SHA256_MISMATCH"):
    member_verifier.verify(overlay,output/"rejected.json",hashlib.sha256(raw).hexdigest())
 def test_v11_guest_verifies_overlay_with_system_python_before_docker_and_runtime_smoke(self):
  guest=prep.render_guest_run();seed=prep.render_seed("on-warm20")
  outer=guest.index('"$SYSTEM_PYTHON" "$TOOLS_SOURCE/verify_python_overlay_members.py"')
  docker=guest.index("docker load --input")
  workload=guest.index('"$python" /qualification/run_matrix.py')
  runtime=guest.index('"$python" /tools/verify_python_overlay.py')
  self.assertLess(outer,docker);self.assertLess(docker,guest.index("docker run"))
  self.assertLess(runtime,workload)
  self.assertIn('--output "$RESULTS/overlay-member-verification.json"',guest)
  self.assertIn('/output/python-runtime-probe-from-verified-overlay.json',guest)
  self.assertIn('test -e /var/lib/edinburgh-x86-qualification/test-done',seed)
  self.assertLess(seed.index("test-done"),seed.index("mount -t 9p"))
 def test_v11_tools_manifest_pins_exact_original_and_derived_verifiers(self):
  manifest=prep.overlay_tools_manifest();files={row["path"]:row for row in manifest["files"]}
  self.assertEqual(files["verify_python_overlay.py"]["sha256"],"9a8510e6a4139f54d70a56ee167a1bc72c1fcaa07fb4044bab2d6b753bda94d6")
  self.assertEqual(files["verify_python_overlay_members.py"]["sha256"],hashlib.sha256((HERE/"source/verify_python_overlay_members.py").read_bytes()).hexdigest())
  self.assertEqual(files["verify_python_overlay_members.py"]["derived_from_sha256"],files["verify_python_overlay.py"]["sha256"])
 def test_private_copy_helper_verifies_bytes_and_normalizes_uid_access_modes(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td);source=root/"source";inputs=source/"input";tools=source/"tools";overlay=source/"overlay"
   inputs.mkdir(parents=True,mode=0o700);tools.mkdir(mode=0o700);overlay.mkdir(mode=0o700)
   def write(rel,data,mode=0o600):
    p=inputs/rel;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(data);p.chmod(mode);return p
   exe=write("probe/bootstrap",b"probe executable")
   ordinary=write("source/driver.py",b"fixture readable")
   helper=write("candidate/telemetry-extension/bootstrap",b"helper executable")
   lock=write("candidate/telemetry-limit-launcher",b"launcher executable")
   rows=[{"path":str(p.relative_to(inputs)),"bytes":p.stat().st_size,"sha256":hashlib.sha256(p.read_bytes()).hexdigest()} for p in (exe,ordinary,helper,lock)]
   (inputs/"input-manifest.json").write_text(json.dumps({"status":"INPUT_BUNDLE_STAGED_NOT_RUN","files":rows}))
   original=ROOT/"evidence/qualification/main-fetch-warm-fixture-v2/guest-run-r2/tools/verify_python_overlay.py"
   (tools/"verifiers").mkdir()
   (tools/"verifiers/verify_python_overlay.py").write_bytes(original.read_bytes())
   (tools/"verifiers/verify_python_overlay_members.py").write_bytes((HERE/"source/verify_python_overlay_members.py").read_bytes())
   (tools/"copy_guest_inputs.py").write_bytes((HERE/"source/copy_guest_inputs.py").read_bytes())
   tool_rows=[]
   for name,role in (("verify_python_overlay.py","runtime"),("verify_python_overlay_members.py","member")):
    data=(tools/"verifiers"/name).read_bytes();tool_rows.append({"path":name,"sha256":hashlib.sha256(data).hexdigest(),"role":role})
   (tools/"verifiers/tools-manifest.json").write_text(json.dumps({"status":"OVERLAY_VERIFIERS_PINNED","files":tool_rows}))
   overlay_file=overlay/"bin"/"python3.12";overlay_file.parent.mkdir()
   overlay_file.write_bytes(b"overlay interpreter");overlay_file.chmod(0o755)
   overlay_manifest={"entries":[{"type":"directory","path":"bin","mode":"0o755","bytes":0,"sha256":None},{"type":"file","path":"bin/python3.12","mode":"0o755","bytes":overlay_file.stat().st_size,"sha256":hashlib.sha256(overlay_file.read_bytes()).hexdigest()}]}
   (overlay/"overlay-files.sha256.json").write_text(json.dumps(overlay_manifest))
   state=root/"private-state";state.mkdir(mode=0o700);results=state/"results";results.mkdir(mode=0o700)
   tls=state/"tls";tls.mkdir(mode=0o700)
   for name,data in (("server-key.pem",b"private"),("server-cert.pem",b"certificate"),("openssl-setup.json",b"{}")):(tls/name).write_bytes(data)
   with patch.object(copy_inputs.os,"chown",lambda *_args,**_kwargs:None):
    receipt=copy_inputs.copy_and_normalize(inputs,tools/"verifiers",overlay,state,results,tls)
   copied=state/"qualification"
   self.assertEqual(copy_inputs.verify_file_manifest(copied,"input-manifest.json")["files"],4)
   self.assertEqual(copy_inputs.verify_tools(state/"tools")["files"],2)
   self.assertEqual((state/"python-overlay"/"overlay-files.sha256.json").read_bytes(),(overlay/"overlay-files.sha256.json").read_bytes())
   self.assertEqual(receipt["status"],"PRIVATE_GUEST_COPIES_VERIFIED_AND_NORMALIZED")
   self.assertEqual(inputs.stat().st_mode & 0o777,0o700)  # source remains private and untouched
   self.assertEqual(copied.stat().st_mode & 0o777,0o755)
   self.assertEqual((copied/"probe/bootstrap").stat().st_mode & 0o777,0o755)
   self.assertEqual((copied/"source/driver.py").stat().st_mode & 0o777,0o644)
   self.assertEqual((state/"tools").stat().st_mode & 0o777,0o755)
   self.assertEqual((state/"python-overlay").stat().st_mode & 0o777,0o755)
   self.assertEqual((state/"python-overlay/bin/python3.12").stat().st_mode & 0o777,0o755)
   self.assertEqual(tls.stat().st_mode & 0o777,0o755)
   self.assertEqual((tls/"server-key.pem").stat().st_mode & 0o777,0o600)
   self.assertEqual((tls/"server-cert.pem").stat().st_mode & 0o777,0o644)
   self.assertEqual((tls/"openssl-setup.json").stat().st_mode & 0o777,0o644)
   checked=member_verifier.verify(state/"python-overlay",results/"overlay-check.json",hashlib.sha256((state/"python-overlay/overlay-files.sha256.json").read_bytes()).hexdigest())
   self.assertEqual(checked["status"],"OVERLAY_MEMBERS_VERIFIED")
 def test_v12_guest_uses_verified_local_copies_uid_65534_and_failure_receipts(self):
  guest=prep.render_guest_run()
  self.assertIn("--user 65534:65534",guest)
  self.assertIn('"$COPY_HELPER" --input-source "$INPUT_SOURCE"',guest)
  self.assertIn('--state "$STATE" --results "$RESULTS" --tls "$TLS_WORK" --uid 65534 --gid 65534',guest)
  self.assertIn('src=$OVERLAY_LOCAL,dst=/var/lang,readonly',guest)
  self.assertIn('src=$INPUT_LOCAL,dst=/qualification,readonly',guest)
  self.assertIn('src=$TOOLS_LOCAL,dst=/tools,readonly',guest)
  self.assertIn('src=$RESULTS,dst=/output',guest)
  self.assertIn('> "$RESULTS/container.stdout.log" 2> "$RESULTS/container.stderr.log"',guest)
  self.assertIn('guest-exit-receipt.json',guest)
  self.assertIn('"status":"GUEST_RUN_SUCCEEDED"',guest)
  self.assertIn('cp -R "$RESULTS/." "$RESULTS_SHARE/"',guest)
  self.assertLess(guest.index('verify_python_overlay_members.py" --root "$OVERLAY_SOURCE"'),guest.index('COPY_HELPER" --input-source'))
  self.assertLess(guest.index('COPY_HELPER" --input-source'),guest.index('docker run'))
 def test_guest_sets_python_runtime_and_extension_mount(self):
  guest=prep.render_guest_run()
  self.assertIn("--env PYTHONHOME=/var/lang",guest);self.assertIn("--env LD_LIBRARY_PATH=/var/lang/lib",guest)
  self.assertIn("src=$CANDIDATE_LOCAL/telemetry-extension/bootstrap,dst=/opt/granular-telemetry/telemetry-extension,readonly",guest)
  self.assertIn("/qualification/source-root/python",guest)
 def test_generated_v12_shell_templates_are_syntax_valid_and_executable(self):
  root=HERE/"vm-source-templates-v14"
  for name in ("guest-run.sh","launch-host.sh","make-seed-iso.sh","run_al2023_no_nic.sh"):
   path=root/name
   self.assertTrue(path.is_file())
   self.assertTrue(path.stat().st_mode & 0o111)
   subprocess.run(["/bin/bash","-n",str(path)],check=True)
  seed=(root/"seed-user-data.yaml").read_text()
  self.assertIn("SCENARIO_ID=on-warm20",seed)
  plan=json.loads((root/"host-launch-plan.json").read_text())
  self.assertEqual(plan["status"],"SCRIPTS_GENERATED_NOT_STAGED_NOT_LAUNCHED")
  self.assertEqual(plan["vm_guard_seconds"],1800)
  tools=root/"tools";tools_manifest=json.loads((tools/"verifiers/tools-manifest.json").read_text())
  for row in tools_manifest["files"]:
   self.assertEqual(hashlib.sha256((tools/"verifiers"/row["path"]).read_bytes()).hexdigest(),row["sha256"])
  self.assertEqual(tools_manifest["copy_guest_inputs_sha256"],hashlib.sha256((tools/"copy_guest_inputs.py").read_bytes()).hexdigest())
 def test_tls_receipt_contract_executes_and_never_archives_private_key(self):
  guest=prep.render_guest_run();src=guest.split("<<'PYTLS'\n",1)[1].split("\nPYTLS",1)[0]
  with tempfile.TemporaryDirectory() as td:
   root=Path(td);cert=root/"server-cert.pem";key=root/"server-key.pem";out=root/"receipt.json"
   cert.write_bytes(b"test cert");key.write_bytes(b"secret key")
   subprocess.run([sys.executable,"-c",src,str(cert),str(key),str(out)],check=True)
   receipt=json.loads(out.read_text())
   self.assertEqual(receipt["status"],"OUTER_GUEST_OPENSSL_TLS_ASSETS_READY")
   self.assertEqual(receipt["public_certificate_sha256"],hashlib.sha256(b"test cert").hexdigest())
   self.assertEqual(receipt["test_private_key_sha256"],hashlib.sha256(b"secret key").hexdigest())
   self.assertIs(receipt["private_key_archived"],False)
 def test_generated_python_heredocs_compile_and_json_receipts_parse(self):
  guest=prep.render_guest_run()
  for marker in ("PYRECEIPT","PYCOPY","PYTLS","PYCOMMAND"):
   src=guest.split("<<'"+marker+"'\n",1)[1].split("\n"+marker,1)[0]
   compile(src,marker,"exec")
  root=HERE/"vm-source-templates-v14"
  self.assertEqual(json.loads((root/"host-launch-plan.json").read_text())["scenario_id"],"on-warm20")
  self.assertEqual(json.loads((root/"tools/verifiers/tools-manifest.json").read_text())["copy_guest_inputs_sha256"],prep.EXPECTED_COPY_GUEST_INPUTS_SHA256)
 def test_manifest_writer_emits_parseable_newline_terminated_json(self):
  with tempfile.TemporaryDirectory() as td:
   p=Path(td)/"input-manifest.json";got=stage.write_manifest(p,{"status":"INPUT_BUNDLE_STAGED_NOT_RUN","files":[]})
   self.assertTrue(p.read_bytes().endswith(b"\n"));self.assertEqual(json.loads(p.read_text()),got)
 def test_v2_stager_binds_corrected_pressure_fixture_and_pinned_launcher(self):
  result=json.loads((HERE/"build-actual-v1/build-result.json").read_text())
  binary=ROOT/result["path"]
  paths,expected,_=stage.collect_paths(binary,result["sha256"])
  candidate=HERE/"pressure_fixture_v2.py"
  sha=hashlib.sha256(candidate.read_bytes()).hexdigest()
  self.assertEqual(paths["pressure_fixture.py"],candidate)
  self.assertEqual(expected["pressure_fixture.py"],sha)
  self.assertEqual(sha,stage.EXPECTED_PRESSURE_FIXTURE_SHA256)
  self.assertNotEqual(paths["pressure_fixture.py"],fixture)
  source=candidate.read_text()
  self.assertIn("subprocess.Popen(helper_launch_command(launcher)",source)
  self.assertIn('"extension_command": helper_launch_command(launcher)',source)
  self.assertIn("EXPECTED_CONTAINER_IMAGE = \"sha256:cf372407df7d815064757de1f75ed003d020d5255f77b963f2da7583d00fdaaa\"",source)
  self.assertIn("require_pressure_overlap(samples, extension_process.pid, response_hold_ns, result)",source)
  self.assertIn("pressure_overlap_diagnostics",source)
  self.assertIn('int(fields["pressure_bytes"]) != 10 * 1024 * 1024',source)
  self.assertIn("live > 16 * 1024 * 1024",source)
  self.assertIn("40 * 1024 * 1024",source)
 def test_v2_s3_http_prefix_retirement_verifies_archive_preserves_files_and_releases_capacity(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td);output=root/"output";output.mkdir();objects={};events=[]
   gate={"key_suffix":"/no-gate","entered":threading.Event(),"release":threading.Event(),
         "timeout_seconds":1,"used":False,"lock":threading.Lock()}
   handler=fixture_v2.gate_aware_s3_handler(objects,events,output,gate)
   server=ThreadingHTTPServer(("127.0.0.1",0),handler);thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
   def put(key,body):
    conn=http.client.HTTPConnection("127.0.0.1",server.server_port,timeout=15)
    digest=hashlib.sha256(body).hexdigest()
    conn.request("PUT",f"/{fixture_v2.BUCKET}/{key}",body=body,headers={
     "Content-Length":str(len(body)),"If-None-Match":"*","x-amz-meta-sha256":digest})
    response=conn.getresponse();status=response.status;response.read();conn.close();return status
   try:
    first_prefix="campaigns/fixture-campaign/requests/round-1"
    unrelated="campaigns/fixture-campaign/requests/unrelated/object"
    second_prefix="campaigns/fixture-campaign/requests/round-2"
    self.assertEqual(fixture_v2.harness.MAX_S3_TOTAL_BYTES,64*1024*1024)
    chunk_bytes=fixture_v2.harness.MAX_WORKER_PAYLOAD
    first_bodies=[bytes([65+i])*chunk_bytes for i in range(7)]
    for index,body in enumerate(first_bodies):
     self.assertEqual(put(f"{first_prefix}/trace/chunk-{index}.bin",body),200)
    unrelated_body=b"keep"
    self.assertEqual(put(unrelated,unrelated_body),200)
    self.assertGreater(sum(map(len,first_bodies))+len(unrelated_body)+chunk_bytes,
                       fixture_v2.harness.MAX_S3_TOTAL_BYTES)
    result=server.RequestHandlerClass.retire_prefix(first_prefix)
    self.assertEqual(result["status"],"VERIFIED_PREFIX_PAYLOADS_RETIRED_FROM_MEMORY")
    self.assertEqual(result["object_count"],7)
    self.assertEqual(result["bytes"],sum(map(len,first_bodies)))
    self.assertEqual(result["stored_bytes_after"],len(unrelated_body))
    self.assertEqual(set(objects),{unrelated})
    for row in result["retained_body_files"]:
     retained=Path(row["path"])
     self.assertTrue(retained.is_file())
     self.assertEqual(hashlib.sha256(retained.read_bytes()).hexdigest(),row["sha256"])
    second_body=b"B"*chunk_bytes
    self.assertEqual(put(second_prefix+"/trace/chunk.bin",second_body),200)
    self.assertEqual(set(objects),{unrelated,second_prefix+"/trace/chunk.bin"})
   finally:
    server.shutdown();server.server_close();thread.join(timeout=3)
 def test_v2_s3_retirement_rejects_missing_or_changed_archived_body_without_mutation(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td);output=root/"output";output.mkdir();objects={};events=[]
   gate={"key_suffix":"/no-gate","entered":threading.Event(),"release":threading.Event(),
         "timeout_seconds":1,"used":False,"lock":threading.Lock()}
   handler=fixture_v2.gate_aware_s3_handler(objects,events,output,gate)
   server=ThreadingHTTPServer(("127.0.0.1",0),handler);thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
   key="campaigns/fixture-campaign/requests/bad/trace/chunk.bin"
   try:
    conn=http.client.HTTPConnection("127.0.0.1",server.server_port,timeout=5);body=b"verified original"
    conn.request("PUT",f"/{fixture_v2.BUCKET}/{key}",body=body,headers={
     "Content-Length":str(len(body)),"If-None-Match":"*","x-amz-meta-sha256":hashlib.sha256(body).hexdigest()})
    response=conn.getresponse();self.assertEqual(response.status,200);response.read();conn.close()
    event=next(row for row in events if row.get("key")==key and row.get("method")=="PUT")
    archived=Path(event["body_path"]);archived.write_bytes(b"corrupt! original")
    with self.assertRaisesRegex(ValueError,"retained PUT body file failed SHA256"):
     server.RequestHandlerClass.retire_prefix("campaigns/fixture-campaign/requests/bad")
    self.assertIn(key,objects);self.assertEqual(objects[key]["body"],body)
   finally:
    server.shutdown();server.server_close();thread.join(timeout=3)
 def test_warm_pacing_is_before_platform_runtime_done_and_not_after_worker_release(self):
  source=Path(fixture_v2.__file__).read_text()
  pace=source.index("runtime_done_pacing = (enforce_minimum_round_pacing(round_started_monotonic)")
  runtime_done=source.index('"type": "platform.runtimeDone"',pace)
  worker_release=source.index('release = f"RUNTIME_DONE {round_number}"',runtime_done)
  next_invoke=source.index('state.event_queue.put({"eventType": "INVOKE"',worker_release)
  self.assertLess(pace,runtime_done);self.assertLess(runtime_done,worker_release)
  self.assertLess(worker_release,next_invoke)
  self.assertIn('"elapsed_at_platform_runtime_done_send_seconds"',source)
 def test_v2_handler_owns_explicit_accounting_without_closure_mutation(self):
  source=Path(fixture_v2.__file__).read_text()
  self.assertIn("class OwnedBoundedS3State:",source)
  self.assertIn("state.stored_bytes += len(body)",source)
  self.assertIn("self.stored_bytes -= freed_bytes",source)
  self.assertNotIn(".__closure__",source);self.assertNotIn("cell_contents",source)
 def test_warm_round_pacing_waits_only_remainder_before_runtime_done_window(self):
  now=[100.0];sleeps=[]
  def sleep(seconds):sleeps.append(seconds);now[0]+=seconds
  result=fixture_v2.enforce_minimum_round_pacing(92.0,13.0,clock=lambda:now[0],sleep=sleep)
  self.assertEqual(result["elapsed_before_wait_seconds"],8.0)
  self.assertEqual(sleeps,[5.0]);self.assertEqual(result["wait_seconds"],5.0)
  self.assertEqual(result["elapsed_after_wait_seconds"],13.0)
  self.assertTrue(fixture_v2.warm_round_pacing_required(20,False,None))
  self.assertFalse(fixture_v2.warm_round_pacing_required(1,False,None))
  self.assertFalse(fixture_v2.warm_round_pacing_required(1,True,None))
  self.assertFalse(fixture_v2.warm_round_pacing_required(1,False,"trace_cap"))
 def test_canonical_helper_hash_mismatch_and_symlink_are_rejected(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td);helper=root/"helper";helper.write_bytes(b"approved helper")
   sha=hashlib.sha256(helper.read_bytes()).hexdigest()
   verified=fixture_v2.verify_canonical_helper(helper,sha)
   self.assertEqual(verified["verification"],"CANONICAL_HELPER_BYTES_MATCH_PINNED_BINARY")
   with self.assertRaisesRegex(ValueError,"differ from pinned"):
    fixture_v2.verify_canonical_helper(helper,"0"*64)
   link=root/"helper-link";link.symlink_to(helper)
   with self.assertRaisesRegex(ValueError,"regular non-symlink"):
    fixture_v2.verify_canonical_helper(link,sha)
 def test_failed_probe_cleanup_terminates_without_runtime_done_write(self):
  class FakeProcess:
   def __init__(self): self.stdin=SimpleNamespace(write=lambda *_: (_ for _ in ()).throw(AssertionError("must not write stdin")));self.returncode=None;self.terminated=False
   def poll(self): return self.returncode
   def terminate(self): self.terminated=True;self.returncode=-15
   def wait(self,timeout): self.wait_timeout=timeout;return self.returncode
   def kill(self): raise AssertionError("kill not expected")
  proc=FakeProcess();result=fixture_v2.stop_probe_after_fixture_error(proc,timeout_seconds=3)
  self.assertTrue(proc.terminated);self.assertEqual(proc.wait_timeout,3)
  self.assertEqual(result,{"status":"TERMINATED","returncode":-15,"killed_after_timeout":False})
  self.assertNotIn("RUNTIME_DONE",repr(result))
 def test_pressure_fixture_v2_launch_and_failed_overlap_diagnostics(self):
  launcher=Path("/candidate/telemetry-limit-launcher")
  self.assertEqual(fixture_v2.helper_launch_command(launcher),[str(launcher)])
  self.assertEqual(fixture_v2.CONTAINER_IMAGE,fixture_v2.EXPECTED_CONTAINER_IMAGE)
  samples=[{"pid":123,"start_ticks":900,"nspid_hierarchy":[123],"exe":"/candidate/telemetry-extension/bootstrap",
            "within_40_mib_vmsize":True} for _ in range(5)]
  receipt={}
  try:
   fixture_v2.require_pressure_overlap(samples,123,523_054_000,receipt)
  except RuntimeError as exc:
   self.assertEqual(str(exc),"simultaneous pressure overlap evidence incomplete")
  else:
   self.fail("wrong helper executable must fail overlap validation")
  diagnostics=receipt["pressure_overlap_diagnostics"]
  self.assertFalse(diagnostics["verified"])
  self.assertTrue(diagnostics["checks"]["at_least_three_samples"])
  self.assertTrue(diagnostics["checks"]["gated_response_at_least_400ms"])
  self.assertFalse(diagnostics["checks"]["canonical_helper_executable"])
  self.assertEqual(diagnostics["samples"],samples)
  self.assertEqual(diagnostics["response_hold_ns"],523_054_000)
  self.assertIn("live > 16 * 1024 * 1024",Path(fixture_v2.__file__).read_text())
 def test_v2_stager_binds_proc_aware_v2_coordinator(self):
  result=json.loads((HERE/"build-actual-v1/build-result.json").read_text())
  binary=ROOT/result["path"]
  paths,expected,_=stage.collect_paths(binary,result["sha256"])
  coordinator=HERE/"run_matrix.py"
  self.assertEqual(paths["run_matrix.py"],coordinator)
  self.assertEqual(expected["run_matrix.py"],"79047ba901246ccb93dfb572626c8c90b001907aa4467622b71d6b193b0094d9")
  self.assertNotEqual(paths["run_matrix.py"],v1/"run_matrix.py")
  self.assertIn("/proc",paths["run_matrix.py"].read_text())
  self.assertNotIn("/bin/ps",paths["run_matrix.py"].read_text())
 def test_actual_and_prepared_build_receipts_bind_binary_source_and_cargo_inputs(self):
  result=json.loads((HERE/"build-actual-v1/build-result.json").read_text())
  binary=ROOT/result["path"]
  identity=stage.verify_probe_build_identity(binary,result["sha256"])
  self.assertEqual(identity["probe_sha256"],"b9646288e8b0bea83623212a7df670e9a0506327952a90ce7cc740b059820f01")
  self.assertEqual(identity["probe_source_v2_sha256"],"f9915cf63a6250342d02d94d35a2a1a8689b35c8dd565d6a44d0a2685983bad8")
  self.assertEqual(identity["prepared_build_receipt_sha256"],hashlib.sha256((HERE/"build-input-v2/prepared-build.json").read_bytes()).hexdigest())
 def test_receipt_source_or_prepared_cargo_tampering_is_rejected(self):
  result=json.loads((HERE/"build-actual-v1/build-result.json").read_text())
  binary=ROOT/result["path"]
  with tempfile.TemporaryDirectory() as td:
   td=Path(td);actual=json.loads((HERE/"build-actual-v1/build-result.json").read_text())
   actual["probe_source_v2_sha256"]="0"*64;bad_actual=td/"actual.json";bad_actual.write_text(json.dumps(actual))
   with self.assertRaisesRegex(ValueError,"ACTUAL_V2_BUILD_RECEIPT_HASH"):
    stage.verify_probe_build_identity(binary,result["sha256"],actual_path=bad_actual)
   prepared=json.loads((HERE/"build-input-v2/prepared-build.json").read_text())
   prepared["cargo_lock_sha256"]="0"*64;bad_prepared=td/"prepared.json";bad_prepared.write_text(json.dumps(prepared))
   with self.assertRaisesRegex(ValueError,"PREPARED_V2_BUILD_RECEIPT_HASH"):
    stage.verify_probe_build_identity(binary,result["sha256"],prepared_path=bad_prepared)
 def test_v2_source_and_staged_cargo_identities_reject_tampering(self):
  result=json.loads((HERE/"build-actual-v1/build-result.json").read_text());binary=ROOT/result["path"]
  with tempfile.TemporaryDirectory() as td:
   bad=Path(td)/"altered.rs";bad.write_bytes((HERE/"source/warm_protocol_probe.rs").read_bytes()+b"\n")
   with patch.object(stage,"V2_SOURCE",bad):
    with self.assertRaisesRegex(ValueError,"V2_PROBE_SOURCE_EXPECTED_HASH"):
     stage.verify_probe_build_identity(binary,result["sha256"])
   bad_manifest=Path(td)/"Cargo.toml";bad_manifest.write_bytes((HERE/"source/Cargo.toml").read_bytes()+b"\n")
   with patch.object(stage,"V2_CARGO_TOML",bad_manifest):
    with self.assertRaisesRegex(ValueError,"V2_SOURCE_CARGO_MANIFEST_MISMATCH"):
     stage.verify_probe_build_identity(binary,result["sha256"])
   bad_lock=Path(td)/"Cargo.lock";bad_lock.write_bytes((HERE/"source/Cargo.lock").read_bytes()+b"\n")
   with patch.object(stage,"V2_CARGO_LOCK",bad_lock):
    with self.assertRaisesRegex(ValueError,"V2_SOURCE_CARGO_LOCK_MISMATCH"):
     stage.verify_probe_build_identity(binary,result["sha256"])
 def test_aggregate_headroom_refuses_before_destination_mutation(self):
  result=json.loads((HERE/"build-actual-v1/build-result.json").read_text())
  binary=ROOT/result["path"]
  paths,expected,_=stage.collect_paths(binary,result["sha256"])
  self.assertEqual(set(paths),set(expected))
  self.assertIn("pressure_fixture.py",expected);self.assertIn("run_matrix.py",expected)
  payload=stage.required_stage_bytes(paths);below=stage.REQUIRED_FREE_BYTES+payload-1
  with tempfile.TemporaryDirectory() as td:
   destination=Path(td)/"must-not-be-created"
   fake=SimpleNamespace(free=below,total=below,used=0)
   with patch.object(stage.shutil,"disk_usage",return_value=fake):
    with self.assertRaisesRegex(ValueError,"aggregate bundle"):
     stage.stage(destination,binary,result["sha256"])
   self.assertFalse(destination.exists())
 def test_full_tiny_stage_copies_every_authorized_input_and_verifies_manifest(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td);a=root/"probe";b=root/"fixture"
   a.write_bytes(b"tiny executable");b.write_bytes(b"tiny fixture")
   paths={"probe/bootstrap":a,"pressure_fixture.py":b}
   expected={key:hashlib.sha256(value.read_bytes()).hexdigest() for key,value in paths.items()}
   identity={"probe_sha256":expected["probe/bootstrap"],"probe_source_v2_sha256":"1"*64,
    "prepared_build_receipt_sha256":"2"*64,"actual_build_receipt_sha256":"3"*64}
   dest=root/"tiny-bundle"
   fake=SimpleNamespace(free=stage.REQUIRED_FREE_BYTES+4*1024*1024,total=10**12,used=0)
   with patch.object(stage,"collect_paths",return_value=(paths,expected,identity)),patch.object(stage.shutil,"disk_usage",return_value=fake):
    manifest=stage.stage(dest,a,identity["probe_sha256"])
   self.assertEqual(manifest["staged_payload_bytes"],len(b"tiny executable")+len(b"tiny fixture"))
   self.assertEqual(hashlib.sha256((dest/"probe/bootstrap").read_bytes()).hexdigest(),expected["probe/bootstrap"])
   self.assertTrue((dest/"probe/bootstrap").stat().st_mode & 0o111)
   verifier=v1/"verify_input_bundle.py"
   checked=subprocess.run([sys.executable,str(verifier),str(dest)],check=True,capture_output=True,text=True)
   self.assertIn("INPUT_BUNDLE_VERIFIED",checked.stdout)
 def test_exact_aggregate_headroom_threshold_is_accepted(self):
  self.assertEqual(stage.require_aggregate_headroom(stage.REQUIRED_FREE_BYTES+17,17),stage.REQUIRED_FREE_BYTES+17)
  with self.assertRaisesRegex(ValueError,"aggregate bundle"):
   stage.require_aggregate_headroom(stage.REQUIRED_FREE_BYTES+16,17)
 def test_stager_requires_rebuilt_v2_binary_and_refuses_existing_destination(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td);binary=root/"probe";binary.write_bytes(b"tiny")
   with self.assertRaises(ValueError):stage.stage(root/"new",binary,hashlib.sha256(b"wrong").hexdigest())
   existing=root/"exists";existing.mkdir()
   with self.assertRaises(ValueError):stage.stage(existing,binary,hashlib.sha256(b"tiny").hexdigest())
if __name__=="__main__":import unittest;unittest.main()
