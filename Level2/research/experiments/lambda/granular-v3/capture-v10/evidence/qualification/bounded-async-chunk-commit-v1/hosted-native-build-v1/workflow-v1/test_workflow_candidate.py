import ast, hashlib, importlib.util, json, os, re, stat, subprocess, tarfile, tempfile, time, unittest
from unittest import mock
from pathlib import Path

HERE=Path(__file__).resolve().parent
BASE=HERE.parent
def module(name,path):
    spec=importlib.util.spec_from_file_location(name,path); mod=importlib.util.module_from_spec(spec); spec.loader.exec_module(mod); return mod
gate=module("workflow_gate",HERE/"workflow_gate.py")
headers=module("http_get_receipt",HERE/"http_get_receipt.py")
window=module("job_window_guard",HERE/"job_window_guard.py")
package=module("package_results",HERE/"package_results.py")
installer=module("install_supplement",HERE/"install_supplement.py")
bundle=module("verify_bundle",HERE/"verify_bundle.py")

class CandidateWorkflowTests(unittest.TestCase):
    def test_reviewed_provision_design_rejects_unbound_native_build_hashes(self):
        inputs=gate.candidate()
        gate.provision(inputs,BASE/"toolchain-provision-v1/root-provision-recipe-approval-v1.json")
        with self.assertRaisesRegex(RuntimeError,"FINAL_TOOLCHAIN_REVIEW_PENDING_OR_MISMATCH"):
            gate.build(inputs,Path("/missing"),Path("/missing"),"a"*64,"b"*64,Path("/missing"))

    def test_current_toolchain_final_review_binds_actual_hosted_archive(self):
        inputs=json.loads((HERE/"workflow-inputs.json").read_bytes())
        t=inputs["toolchain"]
        self.assertEqual(t["status"],"ROOT_REVIEWED_TOOLCHAIN")
        for key in ("toolchain_bundle_sha256","provisioned_manifest_sha256","toolchain_manifest_sha256","toolchain_root_review_sha256"):
            self.assertRegex(t[key],r"^[0-9a-f]{64}$")
        final_raw=(HERE/t["toolchain_manifest_path"]).read_bytes()
        review_raw=(HERE/t["toolchain_root_review_path"]).read_bytes()
        self.assertEqual(hashlib.sha256(final_raw).hexdigest(),t["toolchain_manifest_sha256"])
        self.assertEqual(hashlib.sha256(review_raw).hexdigest(),t["toolchain_root_review_sha256"])
        final=json.loads(final_raw); review=json.loads(review_raw)
        self.assertEqual(review["status"],"ROOT_APPROVED_HOSTED_NATIVE_BUILD_TOOLCHAIN")
        for key in ("toolchain_bundle_sha256","provisioned_manifest_sha256","toolchain_manifest_sha256"):
            self.assertEqual(review[key],t[key])
        audit_root=BASE.parent/"toolchain-hosted-archive-audit-v1/run-42014621892"
        audit=json.loads((audit_root/"audit.json").read_bytes())
        pending_raw=(audit_root/"selected/edinburgh-granular-v3-toolchain/toolchain-manifest.json").read_bytes()
        pending=json.loads(pending_raw)
        self.assertEqual(hashlib.sha256(pending_raw).hexdigest(),t["provisioned_manifest_sha256"])
        self.assertTrue(gate.validate_manifest_transition(pending,final))
        self.assertEqual({k:v for k,v in pending.items() if k!="status"},{k:v for k,v in final.items() if k!="status"})
        self.assertEqual(audit["schema"],"hosted-toolchain-local-zip-audit-v1")
        self.assertEqual(audit["status"],"STREAMED_TOOLCHAIN_IDENTITIES_VERIFIED_PENDING_ROOT_REVIEW")
        self.assertEqual(audit["run_id"],41995213269)
        self.assertEqual(audit["artifact_id"],13399244218)
        self.assertEqual(audit["head_sha"],"065d616e4ecc68e8ec0861197de08e114d7f387d")
        self.assertEqual(audit["artifact_sha256"],"48d7f488b55b59709255329a9c4a59bfbeee2c0a338ea6d3e644775c0fafad80")
        self.assertEqual(audit["artifact_bytes"],693642301)
        self.assertEqual(audit["archive_sha256"],t["toolchain_bundle_sha256"])
        self.assertEqual(audit["archive_bytes"],693641552)
        self.assertEqual(audit["regular_member_count"],15037)
        self.assertEqual(audit["expanded_bytes"],1789322093)
        self.assertFalse(audit["campaign_admission"]); self.assertFalse(audit["lambda_invoked"])
        self.assertEqual(inputs["workflow_policy"]["native_tests_timeout_seconds"],5400)
        self.assertEqual(t["provisioned_manifest_path"],"toolchain-manifest.json")
        self.assertEqual(t["toolchain_manifest_path"],"toolchain/root-reviewed-toolchain-manifest-v1.json")
        self.assertEqual(inputs["workflow_policy"]["approval_status"],"ROOT_APPROVED_PRELAUNCH_WORKFLOW")

    def test_provisioned_and_final_manifest_handoff_is_status_only(self):
        pending={"schema":"hosted-native-build-linux-toolchain-v1","status":"PROVISIONED_AWAITING_ROOT_TOOLCHAIN_REVIEW",
                 "host_target":"x86_64-unknown-linux-gnu","tools":{"cargo":{"sha256":"a"*64}}}
        final={**pending,"status":"ROOT_REVIEWED_HOSTED_NATIVE_LINUX_TOOLCHAIN"}
        self.assertTrue(gate.validate_manifest_transition(pending,final))
        changed={**final,"tools":{"cargo":{"sha256":"b"*64}}}
        with self.assertRaisesRegex(RuntimeError,"FINAL_MANIFEST_CHANGED_PROVISIONED_CONTENT"):
            gate.validate_manifest_transition(pending,changed)
        with self.assertRaisesRegex(RuntimeError,"FINAL_MANIFEST_STATUS"):
            gate.validate_manifest_transition(pending,{**pending,"status":"ROOT_REVIEWED_TOOLCHAIN"})

    def test_build_gate_requires_review_to_bind_original_bundle_and_pending_manifest(self):
        with tempfile.TemporaryDirectory() as td:
            base=Path(td); prefix=base/"prefix"; prefix.mkdir()
            pending={"schema":"hosted-native-build-linux-toolchain-v1",
              "status":"PROVISIONED_AWAITING_ROOT_TOOLCHAIN_REVIEW",
              "host_target":"x86_64-unknown-linux-gnu","tools":{"cargo":{"sha256":"a"*64}}}
            final={**pending,"status":"ROOT_REVIEWED_HOSTED_NATIVE_LINUX_TOOLCHAIN"}
            def canonical(obj): return (json.dumps(obj,sort_keys=True,separators=(",",":"),ensure_ascii=False)+"\n").encode()
            pending_raw=canonical(pending); final_raw=canonical(final)
            (prefix/"toolchain-manifest.json").write_bytes(pending_raw)
            final_path=base/"root-reviewed-toolchain-manifest-v1.json"; final_path.write_bytes(final_raw)
            manifest_sha=hashlib.sha256(final_raw).hexdigest()
            pending_sha=hashlib.sha256(pending_raw).hexdigest()
            bundle_sha="b"*64
            review={"toolchain_bundle_sha256":bundle_sha,"provisioned_manifest_sha256":pending_sha,
                    "toolchain_manifest_sha256":manifest_sha}
            review_path=base/"root-toolchain-review-v1.json"; review_path.write_bytes(canonical(review))
            review_sha=hashlib.sha256(review_path.read_bytes()).hexdigest()
            inputs={"toolchain":{"status":"ROOT_REVIEWED_TOOLCHAIN","install_prefix":str(prefix.resolve()),
              "provisioned_manifest_path":"toolchain-manifest.json","provisioned_manifest_sha256":pending_sha,
              "toolchain_bundle_sha256":bundle_sha,"toolchain_manifest_sha256":manifest_sha,
              "toolchain_root_review_sha256":review_sha}}
            class Driver:
                @staticmethod
                def validate_toolchain(*args):
                    return {"manifest_sha256":manifest_sha,"review_sha256":review_sha}
            with mock.patch.object(gate,"INSTALL_PREFIX",str(prefix.resolve())), mock.patch.object(gate,"load",return_value=Driver):
                result=gate.build(inputs,final_path,review_path,manifest_sha,review_sha,prefix)
            self.assertEqual(result["provisioned_manifest_sha256"],pending_sha)
            self.assertEqual(result["toolchain_bundle_sha256"],bundle_sha)
            review.pop("provisioned_manifest_sha256")
            review_path.write_bytes(canonical(review)); bad_review_sha=hashlib.sha256(review_path.read_bytes()).hexdigest()
            inputs["toolchain"]["toolchain_root_review_sha256"]=bad_review_sha
            with mock.patch.object(gate,"INSTALL_PREFIX",str(prefix.resolve())), mock.patch.object(gate,"load",return_value=Driver):
                with self.assertRaisesRegex(RuntimeError,"FINAL_REVIEW_HANDOFF_BINDING:provisioned_manifest_sha256"):
                    gate.build(inputs,final_path,review_path,manifest_sha,bad_review_sha,prefix)

    def test_restored_pending_manifest_hash_and_status_are_required(self):
        with tempfile.TemporaryDirectory() as td:
            prefix=Path(td); manifest={"schema":"hosted-native-build-linux-toolchain-v1",
              "status":"PROVISIONED_AWAITING_ROOT_TOOLCHAIN_REVIEW","tools":{}}
            raw=(json.dumps(manifest,sort_keys=True,separators=(",",":"),ensure_ascii=False)+"\n").encode()
            path=prefix/"toolchain-manifest.json"; path.write_bytes(raw)
            inputs={"toolchain":{"install_prefix":str(prefix.resolve()),
              "provisioned_manifest_path":"toolchain-manifest.json",
              "provisioned_manifest_sha256":hashlib.sha256(raw).hexdigest()}}
            with mock.patch.object(gate,"INSTALL_PREFIX",str(prefix.resolve())):
                got,digest=gate.validate_provisioned_manifest(prefix,inputs)
            self.assertEqual(got,manifest); self.assertEqual(digest,hashlib.sha256(raw).hexdigest())
            inputs["toolchain"]["provisioned_manifest_sha256"]="0"*64
            with mock.patch.object(gate,"INSTALL_PREFIX",str(prefix.resolve())):
                with self.assertRaisesRegex(RuntimeError,"PINNED_JSON_SHA"):
                    gate.validate_provisioned_manifest(prefix,inputs)

    def test_workflow_files_are_pinned_scoped_and_cwd_bound(self):
        files=list((HERE/"workflows").glob("*.yml"))
        self.assertEqual({p.name for p in files},{"provision-toolchain-candidate.yml","native-build-candidate.yml"})
        for path in files:
            text=path.read_text()
            self.assertRegex(text,r"(?m)^  workflow_dispatch:$")
            self.assertNotRegex(text,r"(?m)^  (pull_request|schedule):")
            if path.name=="native-build-candidate.yml":
                scope=__import__("yaml").load(text,Loader=__import__("yaml").BaseLoader)["on"]["push"]
                self.assertEqual(scope,{"branches":["codex/lambda-granular-v3-r10"],"paths":[".github/workflows/edinburgh-granular-v3-native-build.yml"]})
            for ref in re.findall(r"uses:\s+[^\n]*@([^\s]+)",text):
                self.assertRegex(ref,r"^[0-9a-f]{40}$")
            self.assertNotIn("AWS_ACCESS_KEY_ID",text)
            self.assertNotIn("AWS_SECRET_ACCESS_KEY",text)
            self.assertNotIn("role-to-assume",text)
            self.assertIn("persist-credentials: false",text)
        provision=(HERE/"workflows/provision-toolchain-candidate.yml").read_text()
        self.assertIn("branches:\n      - codex/lambda-granular-v3-r10",provision)
        self.assertIn(".github/workflows/edinburgh-granular-v3-hosted-toolchain.yml",provision)
        self.assertIn("github.event_name == 'workflow_dispatch'",provision)
        self.assertIn("93a2fc7d467f813e2ffe550631470341cd6476054f2e46e79b31a025c0725ef2",provision)
        self.assertNotIn("branches:\n      - main",provision)
        self.assertIn("working-directory: Level2/research/experiments/lambda/granular-v3/capture-v10",provision)
        self.assertIn("timeout-minutes: 45",provision)
        self.assertIn("cancel-in-progress: false",provision)
        self.assertIn("upload-artifact@ea165f8d65b6e75b540449e92b4886f43607fa02",provision)
        native=(HERE/"workflows/native-build-candidate.yml").read_text()
        self.assertIn("timeout-minutes: 120",native)
        self.assertIn("HOSTED_NATIVE_SOURCE_READ_URL",native)
        self.assertIn("HOSTED_NATIVE_TEST_SUPPLEMENT_READ_URL",native)
        self.assertIn("--retry 0",native)
        self.assertIn("--finalization-reserve-seconds 600",native)
        self.assertIn("Sanitize raw GET headers before artifact packaging",native)
        self.assertLess(native.index('rm -f "$RUNNER_TEMP/source.headers"'),native.index("Verify and extract only the root-reviewed build inputs"))
        self.assertLess(native.index('rm -f "$RUNNER_TEMP/test.headers"'),native.index("Verify and extract only the root-reviewed build inputs"))
        self.assertIn("90 minutes (5400 seconds)",(HERE/"README.md").read_text())
        upload=native.rsplit("      - uses: actions/upload-artifact@",1)[-1]
        self.assertNotIn("source.headers",upload)
        self.assertNotIn("test.headers",upload)
        self.assertIn("build_native_driver_v3.py",native)
        self.assertIn('driver=load("build_native_driver",HERE/"build_native_driver_v3.py")',(HERE/"workflow_gate_v2.py").read_text())
        self.assertNotIn('driver=load("build_native_driver",HERE/"build_native_driver.py")',(HERE/"workflow_gate_v2.py").read_text())
        self.assertIn("package_results.py",native)
        self.assertIn("provisioned_manifest_sha256",native)
        self.assertIn("PROVISIONED_AWAITING_ROOT_TOOLCHAIN_REVIEW",native)
        self.assertEqual(json.loads((HERE/"workflow-inputs.json").read_text())["toolchain"]["toolchain_manifest_path"],"toolchain/root-reviewed-toolchain-manifest-v1.json")
        self.assertIn('"$w/$manifest_path"',native)
        self.assertIn("--provisioned-prefix",native)
        self.assertNotIn('mkdir -m 700 "$out"',native)
        inputs=json.loads((HERE/"workflow-inputs.json").read_text())
        refs=set()
        for text in (provision,native):
            refs.update(re.findall(r"uses:\s+[^\n]*@([^\s]+)",text))
        self.assertIn(inputs["actions"]["checkout"]["ref"],refs)
        self.assertIn(inputs["actions"]["download_artifact"]["ref"],refs)
        self.assertIn(inputs["actions"]["upload_artifact"]["ref"],refs)
        for path in files:
            parsed=__import__("yaml").safe_load(path.read_text())
            for job in parsed["jobs"].values():
                for step in job["steps"]:
                    if "run" not in step: continue
                    shell=subprocess.run(["bash","-n"],input=step["run"],text=True,capture_output=True)
                    self.assertEqual(shell.returncode,0,shell.stderr)
                    rows=step["run"].splitlines()
                    i=0
                    while i<len(rows):
                        if re.search(r"python3 .*<<'PY'",rows[i]):
                            i+=1; body=[]
                            while i<len(rows) and rows[i].strip()!="PY": body.append(rows[i]); i+=1
                            ast.parse("\n".join(body))
                        i+=1

    def test_cost_candidate_binds_all_four_jobs_and_storage_scenario(self):
        cost=json.loads((HERE/"cost-envelope-v3.json").read_text())
        self.assertEqual(cost["status"],"ROOT_APPROVED_PRELAUNCH_FORECAST")
        self.assertEqual(cost["scenario_max_minutes"],295)
        self.assertEqual(cost["compute_usd_before_allowances_tax"],1.77)
        self.assertEqual(cost["artifact_storage_scenario_gib"],32)
        self.assertEqual(cost["artifact_retention_days"],7)
        self.assertEqual(cost["artifact_storage_usd_before_allowances_tax"],1.866667)
        self.assertEqual(cost["combined_usd_before_allowances_tax"],3.636667)
        self.assertEqual(cost["actual_jobs_launched"],0)

    def test_http_header_adapter_checks_full_get_and_identity(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/"headers"
            p.write_bytes(b"HTTP/1.1 301 Moved\r\nLocation: https://s3.example/object?sig=SECRET\r\n\r\nHTTP/1.1 200 OK\r\nETag: \"abc\"\r\nContent-Length: 3\r\nx-amz-version-id: null\r\n\r\n")
            parsed=headers.parse_headers(p,3)
            self.assertEqual({k:parsed[k] for k in ("HTTPStatus","ETag","ContentLength","VersionId")},
                             {"HTTPStatus":200,"ETag":'\"abc\"',"ContentLength":3,"VersionId":None})
            self.assertEqual(parsed["status"],"FULL_GET_HEADER_IDENTITY_VERIFIED")
            self.assertEqual(parsed["raw_header_bytes"],len(p.read_bytes()))
            self.assertNotIn("Location",parsed); self.assertNotIn("SECRET",json.dumps(parsed))
            failure=p.with_name("failed.headers")
            failure.write_bytes(b"HTTP/1.1 302 Found\r\nLocation: https://host/path?X-Amz-Signature=DO_NOT_KEEP\r\n\r\n")
            safe=headers.summary_headers(failure,3)
            self.assertEqual(safe["raw_header_sha256"],hashlib.sha256(failure.read_bytes()).hexdigest())
            self.assertEqual(safe["raw_header_bytes"],len(failure.read_bytes()))
            self.assertNotIn("Location",safe); self.assertNotIn("DO_NOT_KEEP",json.dumps(safe))
            p.write_bytes(b"HTTP/1.1 206 Partial Content\r\nETag: x\r\nContent-Length: 3\r\n\r\n")
            with self.assertRaisesRegex(headers.HeaderError,"HTTP_FULL_GET_STATUS"): headers.parse_headers(p,3)
            p.write_bytes(b"HTTP/1.1 200 OK\r\nETag: x\r\nETag: y\r\nContent-Length: 3\r\n\r\n")
            with self.assertRaisesRegex(headers.HeaderError,"HTTP_DUPLICATE_HEADER"): headers.parse_headers(p,3)

    def test_window_guard_reserves_finalization_and_lowers_test_cap(self):
        ready=window.evaluate(1000,1000,"native-tests",7200,600)
        self.assertEqual(ready["driver_timeout_cap_seconds"],5400)
        self.assertEqual(ready["status"],"DRIVER_WINDOW_AVAILABLE")
        late=window.evaluate(1000,2201,"native-tests",7200,600)
        self.assertEqual(late["status"],"DRIVER_SKIPPED_INSUFFICIENT_WINDOW")
        with self.assertRaises(ValueError): window.evaluate(1,1,"other",7200,600)

    def test_package_retains_elf_mode_and_excludes_rebuild_caches(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td); native=root/"native-output"; exe=native/"lambda/bootstrap/bootstrap"
            exe.parent.mkdir(parents=True); exe.write_bytes(b"ELF fixture"); os.chmod(exe,0o755)
            (native/"target/debug").mkdir(parents=True); (native/"target/debug/cache").write_bytes(b"cache")
            (native/"cargo-home").mkdir(); (native/"cargo-home/cache").write_bytes(b"registry")
            (native/"terminal.json").write_text(json.dumps({"status":"BUILT_NOT_DEPLOYED"}))
            archive=root/"result.tar.gz"; receipt=root/"receipt.json"
            (root/"source.tar.gz").write_bytes(b"partial-or-full-source")
            (root/"source.headers").write_text("HTTP/1.1 302 Found\r\nLocation: https://host/path?sig=SECRET\r\n\r\n")
            start=root/"job-start"; start.write_text(str(int(time.time())-2))
            result=package.package(root,archive,receipt,timeout_seconds=10,job_start_file=start)
            self.assertEqual(result["status"],"PACKAGED")
            self.assertEqual(result["driver_terminal_status"],"BUILT_NOT_DEPLOYED")
            self.assertGreaterEqual(result["workflow_job_elapsed_seconds"],2)
            self.assertEqual(result["partial_input_files"][0]["path"],"source.tar.gz")
            self.assertEqual(result["partial_input_files"][0]["sha256"],hashlib.sha256(b"partial-or-full-source").hexdigest())
            receipt_data=json.loads(receipt.read_text())
            self.assertFalse(receipt_data["raw_http_headers_included"])
            self.assertNotIn("source.headers",{x["path"] for x in receipt_data["partial_input_files"]})
            with tarfile.open(archive,"r:gz") as tf:
                names={x.name:x for x in tf.getmembers()}
            self.assertIn("native-output/lambda/bootstrap/bootstrap",names)
            self.assertEqual(stat.S_IMODE(names["native-output/lambda/bootstrap/bootstrap"].mode),0o755)
            self.assertFalse(any("/target/" in n or "/cargo-home/" in n for n in names))

    def test_package_failure_timeout_and_stderr_cap_keep_bounded_diagnostics(self):
        import io
        class FakeProcess:
            pid=24680
            def __init__(self,stderr,wait_for_kill=False,exit_code=2): self.stderr=io.BytesIO(stderr); self.wait_for_kill=wait_for_kill; self.exit_code=exit_code; self.calls=0; self.killed=False
            def wait(self,timeout=None):
                self.calls+=1
                if self.wait_for_kill and not self.killed: raise subprocess.TimeoutExpired("tar",timeout)
                return -15 if self.killed else self.exit_code
        cases=(("failure",b"tar: bounded diagnostic\n"+b"x"*(package.MAX_STDERR_PREFIX+32),False,2),
               ("timeout",b"tar: timeout diagnostic\n",True,2),
               ("stderr_cap",b"z"*(package.MAX_STDERR_TOTAL+1),True,2),
               ("stderr_cap_quick_exit",b"q"*(package.MAX_STDERR_TOTAL+1),False,0))
        for case,stderr,wait_for_kill,exit_code in cases:
            with self.subTest(case=case), tempfile.TemporaryDirectory() as td:
                root=Path(td); native=root/"native-output"; native.mkdir()
                (native/"tiny").write_text("data")
                fake=FakeProcess(stderr,wait_for_kill,exit_code)
                archive=root/"result.tar.gz"; receipt=root/"receipt.json"
                def kill_owned_group(pid,sig):
                    if sig==0:
                        if fake.killed: raise ProcessLookupError()
                    else: fake.killed=True
                with mock.patch.object(package.subprocess,"Popen",return_value=fake), mock.patch.object(package.os,"killpg",side_effect=kill_owned_group) as killpg:
                    result=package.package(root,archive,receipt,timeout_seconds=1)
                self.assertEqual(result["status"],"PACKAGE_FAILED_OR_PARTIAL")
                diag=result["package_diagnostic"]
                self.assertGreater(diag["stderr_bytes_seen"],0)
                self.assertLessEqual(len(diag["stderr_prefix"].encode()),package.MAX_STDERR_PREFIX)
                self.assertTrue(diag["stderr_prefix_truncated"] if len(stderr)>package.MAX_STDERR_PREFIX else True)
                self.assertEqual(diag["stderr_sha256"],hashlib.sha256(stderr).hexdigest())
                if case=="timeout":
                    self.assertEqual(result["package_failure"],"PACKAGE_TIMEOUT")
                    self.assertTrue(diag["timed_out"])
                    killpg.assert_called()
                elif case in ("stderr_cap","stderr_cap_quick_exit"):
                    self.assertEqual(result["package_failure"],"PACKAGE_STDERR_LIMIT_EXCEEDED")
                    self.assertTrue(diag["stderr_limit_exceeded"])
                    killpg.assert_called()
                else:
                    self.assertEqual(result["package_failure"],"PACKAGE_COMMAND_FAILED")

    def test_package_kills_stderr_inheriting_child_after_tar_leader_exits(self):
        import sys
        with tempfile.TemporaryDirectory() as td:
            root=Path(td); native=root/"native-output"; native.mkdir()
            (native/"tiny").write_text("data")
            pid_file=root/"child.pid"
            child_code=("import os,signal,sys,time; signal.signal(signal.SIGTERM,signal.SIG_IGN); "
                        "open(sys.argv[1],'w').write(str(os.getpid())); time.sleep(60)")
            parent_code=("import pathlib,subprocess,sys,time\n"
                         "subprocess.Popen([sys.executable,'-c',sys.argv[1],sys.argv[2]])\n"
                         "f=pathlib.Path(sys.argv[2])\n"
                         "deadline=time.monotonic()+5\n"
                         "while not f.exists() and time.monotonic()<deadline:\n time.sleep(0.01)\n")
            real_popen=subprocess.Popen
            def launch_parent(argv,**kwargs):
                if argv[0]=="tar":
                    return real_popen([sys.executable,"-c",parent_code,child_code,str(pid_file)],**kwargs)
                return real_popen(argv,**kwargs)
            archive=root/"result.tar.gz"; receipt=root/"receipt.json"
            with mock.patch.object(package.subprocess,"Popen",side_effect=launch_parent):
                result=package.package(root,archive,receipt,timeout_seconds=10)
            self.assertEqual(result["status"],"PACKAGE_FAILED_OR_PARTIAL")
            self.assertEqual(result["package_failure"],"PACKAGE_STDERR_DRAIN_INCOMPLETE")
            self.assertIn(result["package_diagnostic"]["termination"],("SIGKILL_GROUP_EXITED","GROUP_EXITED_AFTER_TERM"))
            child_pid=int(pid_file.read_text())
            deadline=time.monotonic()+2
            alive=True
            while time.monotonic()<deadline:
                try: os.kill(child_pid,0)
                except ProcessLookupError:
                    alive=False; break
                time.sleep(0.02)
            self.assertFalse(alive,"stderr-inheriting child survived packaging cleanup")

    def test_package_writes_partial_receipt_when_driver_output_missing(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td); result=package.package(root,root/"result.tar.gz",root/"receipt.json",timeout_seconds=1)
            self.assertEqual(result["status"],"PACKAGE_FAILED_OR_PARTIAL")
            self.assertEqual(result["package_failure"],"NATIVE_OUTPUT_DIRECTORY_MISSING")
            self.assertTrue((root/"receipt.json").is_file())

    def test_actual_supplement_installs_no_overwrite(self):
        inputs=json.loads((HERE/"workflow-inputs.json").read_text())
        supp=inputs["native_test_supplement"]
        manifest_path=HERE/"native-test-supplement/test-supplement-manifest.json"
        review_path=HERE/"native-test-supplement/root-test-supplement-review-v1.json"
        proof_path=HERE/"native-test-supplement/remote-proof-v1.json"
        archive=BASE/"native-test-supplement-v1/native-test-supplement.tar.gz"
        with tempfile.TemporaryDirectory() as td:
            td=Path(td); resp=td/"response.json"
            resp.write_text(json.dumps({"ETag":supp["archive"]["etag"],"ContentLength":supp["archive"]["bytes"],"VersionId":None}))
            extracted=td/"extracted"
            bundle.validate_supplement(inputs,manifest_path,review_path,proof_path,archive,resp,extracted)
            source=td/"source"; source.mkdir()
            result=installer.install(source,extracted,manifest_path,supp["manifest_sha256"],td/"install.json")
            self.assertEqual(len(result["members"]),3)
            for row in result["members"]:
                p=source/row["path"]
                self.assertEqual(hashlib.sha256(p.read_bytes()).hexdigest(),row["sha256"])
            with self.assertRaises(FileExistsError):
                installer.install(source,extracted,manifest_path,supp["manifest_sha256"],td/"second.json")

if __name__=="__main__": unittest.main()
