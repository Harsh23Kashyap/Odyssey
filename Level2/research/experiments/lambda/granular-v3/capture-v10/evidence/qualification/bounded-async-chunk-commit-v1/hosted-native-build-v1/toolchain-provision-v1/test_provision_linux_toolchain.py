#!/usr/bin/env python3
import hashlib, importlib.util, io, json, tarfile, tempfile, unittest
from pathlib import Path
HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location("provision",HERE/"provision_linux_toolchain.py")
m=importlib.util.module_from_spec(spec); spec.loader.exec_module(m)

def make_tar(path, entries):
    with tarfile.open(path,"w:gz") as tf:
        for name,kind,data in entries:
            ti=tarfile.TarInfo(name)
            if kind=="file":
                ti.size=len(data); tf.addfile(ti,io.BytesIO(data))
            elif kind=="symlink":
                ti.type=tarfile.SYMTYPE; ti.linkname=data; tf.addfile(ti)
            elif kind=="dir":
                ti.type=tarfile.DIRTYPE; tf.addfile(ti)

class ProvisionTests(unittest.TestCase):
    def test_rejects_traversal(self):
        with tempfile.TemporaryDirectory() as d:
            tar=Path(d)/"x.tar.gz"; make_tar(tar,[("../escape", "file", b"x")])
            with self.assertRaisesRegex(m.ProvisionError,"TRAVERSAL"):
                m.safe_extract(tar,Path(d)/"out")
    def test_rejects_links(self):
        with tempfile.TemporaryDirectory() as d:
            tar=Path(d)/"x.tar.gz"; make_tar(tar,[("root/link","symlink","../../outside")])
            with self.assertRaisesRegex(m.ProvisionError,"LINK_REJECTED"):
                m.safe_extract(tar,Path(d)/"out")
    def test_rejects_oversized_expansion(self):
        with tempfile.TemporaryDirectory() as d:
            tar=Path(d)/"x.tar.gz"; make_tar(tar,[("root/a","file",b"12345")])
            with self.assertRaisesRegex(m.ProvisionError,"EXPANDED_SIZE_LIMIT"):
                m.safe_extract(tar,Path(d)/"out",max_expanded=4)
    def test_rejects_archive_hash_mismatch_before_extract(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"body"; p.write_bytes(b"body")
            with self.assertRaisesRegex(m.ProvisionError,"SHA256_MISMATCH"):
                m.verify_archive(p,hashlib.sha256(b"wrong").hexdigest(),4,64)
    def test_cargo_channel_metadata_maps_to_cli_release(self):
        self.assertEqual(m.expected_cargo_cli_version(
            "1.96.0 (ac68faa20 2026-05-25)","0.97.0 (30a34c682 2026-05-25)"),
            "1.96.0 (30a34c682 2026-05-25)")
    def test_extracts_normal_small_fixture(self):
        with tempfile.TemporaryDirectory() as d:
            tar=Path(d)/"x.tar.gz"; make_tar(tar,[("root/bin/tool","file",b"ok")])
            result=m.safe_extract(tar,Path(d)/"out")
            self.assertEqual(result["expanded_bytes"],2)
            self.assertEqual((Path(d)/"out/root/bin/tool").read_bytes(),b"ok")
    def test_plan_is_bound_to_script_and_pins(self):
        plan=m.recipe_identity()
        self.assertEqual(plan["host_target"],"x86_64-unknown-linux-gnu")
        self.assertEqual(len(plan["recipe_sha256"]),64)
        self.assertEqual(set(plan["archives"]),{"rustc","cargo","rust-std","zig","cargo_lambda"})


    def test_provision_mocked_writes_pending_driver_manifest(self):
        import os
        from unittest.mock import patch
        target="x86_64-unknown-linux-gnu"
        lp={"zig":{"version":"0.14.1"},"cargo_lambda":{"version":"1.9.2"}}
        rp={"components":{"rustc":{"version":"1.96.0 (ac68faa20 2026-05-25)"},
                         "cargo":{"version":"0.97.0 (30a34c682 2026-05-25)"},
                         "rust-std":{"sha256":"stdhash"}}}
        official={"linux_tool_pins_sha256":"l","rust_pins_sha256":"r",
                  "channel_manifest_sha256":"c","channel_manifest_bytes":4}
        archives={n:{"url":"https://example.invalid/"+n,"sha256":n,"bytes":1}
                  for n in ("rustc","cargo","rust-std","zig","cargo_lambda")}
        recipe={"recipe_sha256":"recipesha"}
        def fake_download(url,dest,sha,n,cap,deadline=None,minimum_free=1024**3):
            Path(dest).write_bytes(b"x"); return {"path":str(Path(dest).resolve()),"bytes":1,"sha256":sha,"url":url}
        def fake_extract(archive,dest,**kwargs):
            dest=Path(dest); dest.mkdir(parents=True)
            if dest.name in ("rustc","cargo","rust-std"):
                pkg=dest/"pkg"; pkg.mkdir(); (pkg/"install.sh").write_text("#!/bin/sh\\n")
            elif dest.name=="zig":
                tool=dest/"zig-linux"; tool.mkdir(); z=tool/"zig"; z.write_text("#!/bin/sh\\n"); z.chmod(0o755)
            else:
                tool=dest/"pkg"; tool.mkdir(); z=tool/"cargo-lambda"; z.write_text("#!/bin/sh\\n"); z.chmod(0o755)
            return {"members":1,"expanded_bytes":1}
        def fake_install(tree,prefix):
            b=Path(prefix)/"bin"; b.mkdir(exist_ok=True)
            for name in ("cargo","rustc"):
                f=b/name; f.write_text("#!/bin/sh\\n"); f.chmod(0o755)
            lib=Path(prefix)/"lib/rustlib"/target/"lib"; lib.mkdir(parents=True,exist_ok=True)
            (lib/"libstd-test.rlib").write_bytes(b"std")
            return {"argv0":"install.sh","stdout_bytes":0,"stderr_bytes":0,"stdout_truncated":False,"stderr_truncated":False}
        version_calls=[]
        def fake_version(path,args,output_dir=None,log_prefix=None):
            version_calls.append((str(output_dir),log_prefix))
            if path.name=="cargo": return "1.96.0 (30a34c682 2026-05-25)"
            if path.name=="rustc" and args==["--version"]: return rp["components"]["rustc"]["version"]
            if path.name=="rustc" and args==["-vV"]: return "rustc 1.96.0\\nhost: "+target
            if path.name=="rustc" and args[:3]==["--print","target-libdir","--target"]: return str(prefix/"lib/rustlib"/target/"lib")
            if path.name=="cargo-lambda":
                self.assertEqual(args,["lambda","--version"])
                return "cargo-lambda 1.9.2"
            if path.name=="zig": return "0.14.1"
            raise AssertionError((path,args))
        with tempfile.TemporaryDirectory() as d:
            prefix=Path(d).resolve()/"isolated"
            review=Path(d)/"review.json"; review.write_text("{}")
            from contextlib import ExitStack
            with ExitStack() as stack:
                stack.enter_context(patch.object(m.platform,"system",return_value="Linux"))
                stack.enter_context(patch.object(m.platform,"machine",return_value="x86_64"))
                stack.enter_context(patch.object(m,"pins",return_value=(lp,rp,official,archives)))
                stack.enter_context(patch.object(m,"recipe_identity",return_value=recipe))
                stack.enter_context(patch.object(m,"check_review",return_value="reviewsha"))
                stack.enter_context(patch.object(m,"download",side_effect=fake_download))
                stack.enter_context(patch.object(m,"safe_extract",side_effect=fake_extract))
                stack.enter_context(patch.object(m,"install_component",side_effect=fake_install))
                stack.enter_context(patch.object(m,"run_version",side_effect=fake_version))
                result=m.provision(prefix,review,"reviewsha")
            self.assertEqual(result["status"],m.TOOLCHAIN_STATUS)
            self.assertEqual(set(result["tools"]),{"cargo","rustc","cargo_lambda","zig"})
            self.assertEqual(Path(result["tools"]["zig"]["path"]).parent.name,"zig-linux")
            self.assertTrue((prefix/"archives/zig.archive").is_file())
            self.assertTrue((prefix/"provision-progress.json").is_file())
            self.assertEqual(result["tools"]["cargo"]["version"],"1.96.0 (30a34c682 2026-05-25)")
            self.assertEqual(len(version_calls),6)
            self.assertEqual(len({label for _,label in version_calls}),6)
            self.assertTrue(all(Path(outdir)==prefix/"logs" for outdir,_ in version_calls))

    def test_bounded_installer_output_fails_with_typed_limit(self):
        import os, sys
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaisesRegex(m.ProvisionError,"INSTALL_OUTPUT_LIMIT"):
                m.run_bounded([sys.executable,"-c","import sys; sys.stdout.write('x'*10000)"],
                              d,os.environ,timeout=5,cap=100)


    def test_bounded_runner_kills_timeout_process_group_and_saves_logs(self):
        import os, sys, time, json
        from pathlib import Path
        with tempfile.TemporaryDirectory() as d:
            marker=Path(d)/"survived"
            child="import signal,time,pathlib; signal.signal(signal.SIGTERM,signal.SIG_IGN); time.sleep(1.2); pathlib.Path("+repr(str(marker))+").write_text('bad')"
            parent="import subprocess,sys,time; subprocess.Popen([sys.executable,'-c',"+repr(child)+"]); print('installer-started',flush=True); time.sleep(10)"
            with self.assertRaisesRegex(m.ProvisionError,"INSTALL_COMMAND_TIMEOUT") as caught:
                m.run_bounded([sys.executable,"-c",parent],d,os.environ,timeout=0.4,cap=1024,
                              output_dir=Path(d)/"logs",log_prefix="timeout")
            self.assertTrue(caught.exception.detail["logs"]["stdout"]["path"].endswith("timeout.stdout.log"))
            self.assertEqual((Path(d)/"logs/timeout.stdout.log").read_text(),"installer-started\n")
            self.assertEqual(caught.exception.detail["logs"]["stdout"]["sha256_saved_prefix"],
                             hashlib.sha256(b"installer-started\n").hexdigest())
            time.sleep(1.3)
            self.assertFalse(marker.exists())

    def test_version_probe_uses_bounded_runner(self):
        import sys
        self.assertIn("Python",m.run_version(sys.executable,["--version"]))


    def test_failed_version_probe_persists_raw_stdout_stderr(self):
        import sys
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaisesRegex(m.ProvisionError,"TOOL_VERSION_PROBE_FAILED") as caught:
                m.run_version(sys.executable,["-c","import sys; print('probe-start'); print('probe-error',file=sys.stderr); sys.exit(7)"],
                              Path(d)/"logs","failed-probe")
            detail=caught.exception.detail
            self.assertEqual((Path(d)/"logs/failed-probe.stdout.log").read_text(),"probe-start\n")
            self.assertEqual((Path(d)/"logs/failed-probe.stderr.log").read_text(),"probe-error\n")
            self.assertEqual(detail["logs"]["stderr"]["sha256_saved_prefix"],hashlib.sha256(b"probe-error\n").hexdigest())

if __name__=="__main__": unittest.main(verbosity=2)
