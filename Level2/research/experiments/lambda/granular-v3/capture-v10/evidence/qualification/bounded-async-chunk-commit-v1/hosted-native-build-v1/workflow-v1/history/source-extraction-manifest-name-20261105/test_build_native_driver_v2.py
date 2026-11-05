import hashlib,importlib.util,json,os,stat,struct,tempfile,unittest
from unittest import mock
from pathlib import Path
MODULE=Path(__file__).with_name("build_native_driver_v2.py")
SPEC=importlib.util.spec_from_file_location("build_native_driver",MODULE)
driver=importlib.util.module_from_spec(SPEC); SPEC.loader.exec_module(driver)
def write(p,data,mode=0o644):
 p=Path(p); p.parent.mkdir(parents=True,exist_ok=True); p.write_bytes(data); os.chmod(p,mode); return p
def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def fake_elf():
 b=bytearray(120); b[:4]=b"\x7fELF"; b[4]=2;b[5]=1;b[6]=1
 b[16:18]=(2).to_bytes(2,"little");b[18:20]=(62).to_bytes(2,"little");b[20:24]=(1).to_bytes(4,"little")
 b[32:40]=(64).to_bytes(8,"little");b[52:54]=(64).to_bytes(2,"little");b[54:56]=(56).to_bytes(2,"little");b[56:58]=(1).to_bytes(2,"little")
 b[64:68]=(1).to_bytes(4,"little")
 return bytes(b)
class DriverTests(unittest.TestCase):
 def test_exact_commands_and_profile_environment(self):
  tools={k:{"path":"/tools/"+k} for k in ("cargo","rustc","cargo_lambda","zig")}
  cmds=driver.build_commands(Path("/src"),Path("/out"),tools)
  self.assertEqual(len(cmds),3)
  self.assertEqual(cmds[0]["argv"][1:4],["lambda","build","--release"])
  self.assertEqual(cmds[0]["argv"][-2:],["-j","2"])
  self.assertEqual(cmds[1]["argv"][-2:],["--config",driver.EXTENSION_OVERRIDE])
  self.assertEqual(cmds[1]["argv"][-4:-2],["-j","2"])
  self.assertIn("profile.release.package",cmds[1]["argv"][-1])
  self.assertEqual(cmds[2]["argv"][1:8],["cc","-target","x86_64-linux-musl","-static","-Os","-fno-stack-protector","-Wl,--build-id=none"])
  incoming={"PATH":"/bin","RUSTFLAGS":"-C opt-level=0","CARGO_PROFILE_RELEASE_LTO":"off",
   "CARGO_TARGET_X86_64_UNKNOWN_LINUX_MUSL_RUSTFLAGS":"x","CARGO_TARGET_X86_64_UNKNOWN_LINUX_GNU_LINKER":"/tmp/evil-linker",
   "CC":"/tmp/cc","CXX":"/tmp/cxx","AR":"/tmp/ar","CFLAGS":"-O0","CXXFLAGS":"-O0","LDFLAGS":"-L/tmp/evil",
   "RUSTC_WRAPPER":"/tmp/wrapper","RUSTC_WORKSPACE_WRAPPER":"/tmp/workspace-wrapper","RUSTDOC":"/tmp/rustdoc",
   "RUSTUP_TOOLCHAIN":"nightly","CARGO_BUILD_TARGET":"aarch64-unknown-linux-gnu","USER":"fixture"}
  env=driver.sanitized_build_env(incoming,tools,"/out")
  for key in ("RUSTFLAGS","CARGO_PROFILE_RELEASE_LTO","CARGO_TARGET_X86_64_UNKNOWN_LINUX_MUSL_RUSTFLAGS",
   "CARGO_TARGET_X86_64_UNKNOWN_LINUX_GNU_LINKER","CC","CXX","AR","CFLAGS","CXXFLAGS","LDFLAGS",
   "RUSTC_WRAPPER","RUSTC_WORKSPACE_WRAPPER","RUSTDOC","RUSTUP_TOOLCHAIN","CARGO_BUILD_TARGET"):
   self.assertNotIn(key,env)
  self.assertEqual(env["RUSTC"],tools["rustc"]["path"]); self.assertEqual(env["CARGO_TARGET_DIR"],"/out/target")
  self.assertIn(str(Path(tools["rustc"]["path"]).parent),env["PATH"])
 def test_json_digest_and_parsed_value_come_from_same_bounded_read(self):
  with tempfile.TemporaryDirectory() as td:
   p=write(Path(td)/"input.json",b'{"value":1}')
   original=sha(p)
   def mutate_after_old_hash(path,limit):
    digest,size,st=driver.hash_file(path,limit)
    Path(path).write_bytes(b'{"value":2}')
    return digest,size,st
   with mock.patch.object(driver,"hash_file",side_effect=mutate_after_old_hash) as old_path:
    obj,digest,size=driver.read_json(p,1024)
   self.assertFalse(old_path.called)
   self.assertEqual(obj,{"value":1}); self.assertEqual(digest,original); self.assertEqual(size,11)

 def test_toolchain_validation_maps_channel_cargo_metadata_to_actual_cli(self):
  with tempfile.TemporaryDirectory() as td:
   td=str(Path(td).resolve())
   lp,rp,pins=driver.validate_official_pins()
   rustlib=Path(td)/"rustlib"; rustlib.mkdir(); write(rustlib/"libstd-test.rlib",b"std")
   tools={}
   versions={"cargo":"cargo 1.96.0 (30a34c682 2026-05-25)",
    "rustc":rp["components"]["rustc"]["version"],"cargo_lambda":"cargo-lambda 1.9.2","zig":"0.14.1"}
   for role,version in versions.items():
    path=write(Path(td)/role,("#!/bin/sh\\nexit 0\\n").encode(),0o755)
    tools[role]={"path":str(path),"sha256":sha(path),"bytes":path.stat().st_size,"version":version}
   manifest={"schema":driver.TOOLCHAIN_SCHEMA,"status":driver.TOOLCHAIN_STATUS,"host_target":driver.TARGET,
    "official_pins":pins,"rust_target":driver.TARGET,"rust_std_archive_sha256":rp["components"]["rust-std"]["sha256"],"tools":tools}
   mp=write(Path(td)/"toolchain.json",json.dumps(manifest).encode()); msha=sha(mp)
   review={"schema":driver.TOOL_REVIEW_SCHEMA,"status":driver.TOOL_REVIEW_STATUS,"toolchain_manifest_sha256":msha,
    "host_target":driver.TARGET,"official_pins":pins,"tools":{k:{x:tools[k][x] for x in ("path","sha256","bytes","version")} for k in tools}}
   rpfile=write(Path(td)/"review.json",json.dumps(review).encode())
   def probe(argv):
    role=Path(argv[0]).name
    if role=="cargo": return versions["cargo"]
    if role=="rustc" and argv[1]=="--version": return versions["rustc"]
    if role=="rustc" and argv[1]=="-vV": return "rustc "+versions["rustc"]+"\\nhost: x86_64-unknown-linux-gnu"
    if role=="rustc" and argv[1]=="--print": return str(rustlib)
    if role=="cargo_lambda":
     self.assertEqual(argv[1:],["lambda","--version"])
     return versions["cargo_lambda"]
    if role=="zig": return versions["zig"]
    raise AssertionError(argv)
   checked=driver.validate_toolchain(mp,msha,rpfile,sha(rpfile),probe_fn=probe)
   self.assertEqual(checked["observed_versions"]["cargo"],"cargo 1.96.0 (30a34c682 2026-05-25)")
   self.assertEqual(checked["observed_versions"]["cargo_channel_package_version"],"0.97.0 (30a34c682 2026-05-25)")

 def test_recheck_tool_files_detects_postrun_mutation(self):
  with tempfile.TemporaryDirectory() as td:
   td=str(Path(td).resolve())
   tools={}
   for role in ("cargo","rustc","cargo_lambda","zig"):
    path=write(Path(td)/role,("#!/bin/sh\\nexit 0\\n").encode(),0o755)
    tools[role]={"path":str(path),"sha256":sha(path),"bytes":path.stat().st_size}
   ok,rows=driver.revalidate_tool_files(tools)
   self.assertTrue(ok); self.assertTrue(all(row["unchanged"] for row in rows.values()))
   (Path(td)/"cargo").write_bytes(b"changed")
   ok,rows=driver.revalidate_tool_files(tools)
   self.assertFalse(ok); self.assertFalse(rows["cargo"]["unchanged"])

 def test_log_completeness_refuses_truncated_evidence(self):
  result={"stdout":{"truncated":False,"bytes_seen":4,"bytes_saved":4},
   "stderr":{"truncated":False,"bytes_seen":0,"bytes_saved":0}}
  self.assertTrue(driver.command_logs_complete(result))
  result["stderr"]={"truncated":True,"bytes_seen":driver.LOG_CAP+1,"bytes_saved":driver.LOG_CAP}
  self.assertFalse(driver.command_logs_complete(result))

 def test_native_test_mode_is_separate_and_resets_only_test_profile(self):
  tools={k:{"path":"/tools/"+k} for k in ("cargo","rustc","cargo_lambda","zig")}
  self.assertEqual(driver.NATIVE_TEST_TIMEOUT,110*60)
  self.assertEqual(driver.BUILD_TIMEOUT,85*60)
  self.assertEqual(driver.native_test_command("/tools/cargo"),[
   "/tools/cargo","test","--offline","--locked","--workspace","--features","lambda","-j","2"])
  env=driver.native_test_env({"PATH":"/bin","CARGO_PROFILE_RELEASE_LTO":"off","CARGO_PROFILE_TEST_DEBUG":"8",
    "CARGO_INCREMENTAL":"1","RUSTFLAGS":"-C opt-level=0"},tools,"/out")
  self.assertNotIn("CARGO_PROFILE_RELEASE_LTO",env); self.assertNotIn("RUSTFLAGS",env)
  self.assertEqual(env["CARGO_PROFILE_TEST_DEBUG"],"0"); self.assertEqual(env["CARGO_INCREMENTAL"],"0")
  build_env=driver.sanitized_build_env({"PATH":"/bin","CARGO_PROFILE_TEST_DEBUG":"0","CARGO_INCREMENTAL":"0"},tools,"/out")
  self.assertNotIn("CARGO_PROFILE_TEST_DEBUG",build_env); self.assertNotIn("CARGO_INCREMENTAL",build_env)

 def test_test_source_supplement_requires_exact_three_pinned_members(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td); source={"manifest_sha256":"candidate-sha"}
   rows=[]; total=0
   for rel in driver.TEST_FILES:
    p=write(root/rel,("fixture:"+rel).encode()); data=p.read_bytes()
    row={"path":rel,"bytes":len(data),"sha256":sha(p),"mode":0o644}; rows.append(row); total+=len(data)
   manifest={"schema":driver.TEST_SUPPLEMENT_SCHEMA,"status":driver.TEST_SUPPLEMENT_STATUS,
    "candidate_manifest_sha256":"candidate-sha","base_freeze_sha256":driver.BASE_FREEZE,
    "members":rows,"member_count":3,"source_bytes":total}
   mp=write(root/"supplement.json",json.dumps(manifest).encode()); msha=sha(mp)
   review={"schema":driver.TEST_REVIEW_SCHEMA,"status":driver.TEST_SUPPLEMENT_STATUS,
    "supplement_sha256":msha,"candidate_manifest_sha256":"candidate-sha","base_freeze_sha256":driver.BASE_FREEZE,
    "members":rows,"member_count":3,"source_bytes":total}
   rp=write(root/"review.json",json.dumps(review).encode())
   checked=driver.inspect_test_supplement(root,source,mp,msha,rp,sha(rp))
   self.assertEqual(len(checked["members"]),3); self.assertTrue(driver.test_supplement_unchanged(root,checked))
   (root/driver.TEST_FILES[1]).write_bytes(b"changed")
   with self.assertRaisesRegex(driver.DriverError,"NATIVE_TEST_SUPPLEMENT_MEMBER_MISMATCH"):
    driver.inspect_test_supplement(root,source,mp,msha,rp,sha(rp))

 def test_real_fake_command_failure_retains_bounded_logs_and_exit(self):
  with tempfile.TemporaryDirectory() as td:
   logs=Path(td)/"logs"; logs.mkdir()
   result=driver.execute_command(["/bin/sh","-c","printf partial-out; printf partial-err >&2; exit 7"],
    td,os.environ,logs,"fake-failure",5,lambda:100*1024**3)
   self.assertEqual(result["exit_code"],7); self.assertIsNone(result["stop_reason"])
   self.assertTrue((logs/"fake-failure.stdout.log").is_file())
   self.assertTrue((logs/"fake-failure.stderr.log").is_file())
   self.assertEqual(result["stdout"]["bytes_seen"],11); self.assertEqual(result["stderr"]["bytes_seen"],11)

 def test_source_manifest_hash_and_closure_reject_drift(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td)/"tree"; root.mkdir()
   files={".cargo/config.toml":b"[source.crates-io]\n","config/campaign.json":b"{}","crates/granular-trace/src/lib.rs":b"//lib","crates/granular-trace/src/tests.rs":b"//test","src/bin/remote_trace_session.rs":b"//remote","src/bin/telemetry_limit_launcher.c":b"int main(void){return 0;}","src/bin/musl-COPYRIGHT.txt":b"license","vendor/registry-vendored/README":b"vendor","Cargo.toml":b'[package]\nname="edinburgh-granular-v3"\n[profile.release]\nlto="thin"\ncodegen-units=1\n',"Cargo.lock":b"# lock"}
   rows=[]
   for rel,data in sorted(files.items()):
    p=write(root/rel,data); rows.append({"path":rel,"bytes":len(data),"sha256":sha(p),"mode":0o644,"source_kind":"root_reviewed_overlay" if rel in ("crates/granular-trace/src/lib.rs","crates/granular-trace/src/tests.rs","src/bin/remote_trace_session.rs") else "cf_freeze"})
   overlays=[{"path":rel,"bytes":len(files[rel]),"sha256":sha(root/rel)} for rel in sorted(("crates/granular-trace/src/lib.rs","crates/granular-trace/src/tests.rs","src/bin/remote_trace_session.rs"))]
   driver.EXPECTED_OVERLAYS={row["path"]:{"sha256":row["sha256"],"bytes":row["bytes"]} for row in overlays}
   manifest={"schema":driver.SOURCE_SCHEMA,"classification":"CANDIDATE_BUILD_CLOSURE_NOT_CAMPAIGN_FREEZE_OR_ADMISSION","base_freeze_sha256":driver.BASE_FREEZE,"git_commit":driver.EXPECTED_COMMIT,"included_roots":list(driver.INCLUDED_ROOTS),"included_root_files":list(driver.ROOT_FILES),"path_count":len(rows),"path_bytes":sum(r["bytes"] for r in rows),"members":rows,"overlay_reviewed_sources":overlays}
   mp=Path(td)/"manifest.json"; mp.write_text(json.dumps(manifest)); mh=sha(mp)
   review={"schema":driver.SOURCE_REVIEW_SCHEMA,"status":driver.SOURCE_REVIEW_STATUS,"candidate_manifest_sha256":mh,"base_freeze_sha256":driver.BASE_FREEZE,"git_commit":driver.EXPECTED_COMMIT,"path_count":len(rows),"path_bytes":sum(r["bytes"] for r in rows),"overlay_reviewed_sources":overlays}
   rp=Path(td)/"review.json"; rp.write_text(json.dumps(review)); rh=sha(rp)
   info=driver.inspect_source(root.resolve(),mp,mh,rp,rh); self.assertEqual(info["path_count"],len(rows))
   (root/"src/extra.rs").write_bytes(b"extra")
   with self.assertRaisesRegex(driver.DriverError,"SOURCE_PATHSET_MISMATCH"): driver.inspect_source(root.resolve(),mp,mh,rp,rh)
 def test_static_and_dynamic_elf_validation(self):
  with tempfile.TemporaryDirectory() as td:
   p=write(Path(td)/"bin",fake_elf(),0o755)
   self.assertEqual(driver.elf_identity(p,static=True)["machine"],"EM_X86_64")
   b=bytearray(fake_elf()); b[120-56:120-52]=(3).to_bytes(4,"little"); p.write_bytes(b)
   with self.assertRaisesRegex(driver.DriverError,"PT_INTERP"): driver.elf_identity(p,static=True)
 def test_failure_receipt_retains_partial_logs_and_no_deploy_claim(self):
  with tempfile.TemporaryDirectory() as td:
   out=Path(td)/"out"; out.mkdir(); logs=out/"logs"; logs.mkdir()
   write(logs/"bootstrap.stdout.log",b"partial build log\n")
   terminal={"schema":"hosted-native-linux-build-terminal-v1","status":"BUILD_FAILED_COMMAND","commands":[{"name":"bootstrap","exit_code":1,"stop_reason":None}],"artifacts":[],"aws_called":False,"lambda_invoked":False,"deployed":False}
   driver.atomic_json(out/"terminal.json",terminal)
   got=json.loads((out/"terminal.json").read_text())
   self.assertEqual(got["status"],"BUILD_FAILED_COMMAND"); self.assertTrue((logs/"bootstrap.stdout.log").exists())
   self.assertFalse(got["lambda_invoked"]); self.assertFalse(got["deployed"])
 def test_linux_host_gate_is_fail_closed(self):
  with self.assertRaisesRegex(driver.DriverError,"LINUX_X86_64"):
   driver.build(type("Args",(),{"source_root":Path("/no"),"source_manifest":Path("/no"),"source_manifest_sha256":"","source_review":Path("/no"),"source_review_sha256":"","toolchain_manifest":Path("/no"),"toolchain_manifest_sha256":"","toolchain_review":Path("/no"),"toolchain_review_sha256":"","output":Path("/no")})(),platform_fn=lambda:("darwin","arm64"))
 def test_timeout_override_only_lowers_mode_cap(self):
  self.assertEqual(driver.driver_timeout("build",5100),5100)
  self.assertEqual(driver.driver_timeout("native-tests",5400),5400)
  self.assertEqual(driver.driver_timeout("native-tests",None),driver.NATIVE_TEST_TIMEOUT)
  for mode,value in (("build",5101),("native-tests",6601),("build",0),("build",True)):
   with self.assertRaisesRegex(driver.DriverError,"MAX_RUN_TIMEOUT_MUST_ONLY_LOWER_CAP"):
    driver.driver_timeout(mode,value)
if __name__=="__main__": unittest.main()
