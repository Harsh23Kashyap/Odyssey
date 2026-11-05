import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

RUNNER_PATH=Path(__file__).with_name("probe_build_runner.py")
import importlib.util
SPEC=importlib.util.spec_from_file_location("probe_build_runner_review_tests",RUNNER_PATH)
RUNNER=importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(RUNNER)

class ReviewedBoundaryRegressions(unittest.TestCase):
    def test_read_json_hashes_and_parses_the_same_bounded_buffer(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"pinned.json"
            body=json.dumps({"ok":True}).encode()
            path.write_bytes(body)
            expected=hashlib.sha256(body).hexdigest()
            with mock.patch("pathlib.Path.read_bytes",side_effect=AssertionError("second read forbidden")):
                self.assertEqual(RUNNER.read_json(path,expected),{"ok":True})

    def test_source_stage_deadline_midcopy_refuses_and_retains_partial(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            source=root/"source"
            source.mkdir()
            src=source/"many.bin"
            body=b"x"*(2*1024*1024)
            src.write_bytes(body)
            row={"path":"many.bin","bytes":len(body),"sha256":hashlib.sha256(body).hexdigest(),"mode":0o644}
            info={"root":source,"member_rows":[row],"path_count":1,"path_bytes":len(body)}
            class FakeDriver:
                @staticmethod
                def safe_relative(root_path,rel): return Path(root_path)/rel
            output=root/"staged"
            with mock.patch.object(RUNNER.time,"monotonic",side_effect=[0.0,0.0,2.0]):
                with self.assertRaisesRegex(RUNNER.Refusal,"BUILD_DEADLINE_DURING_SOURCE_STAGE"):
                    RUNNER.stage_source(FakeDriver,info,output,lambda:RUNNER.STOP_FREE+1,deadline=1.0)
            partial=output/"many.bin"
            self.assertTrue(partial.is_file())
            self.assertEqual(partial.stat().st_size,1024*1024)
            self.assertEqual(src.read_bytes(),body)

    def test_staged_source_tamper_refuses_before_build_command(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            source=root/"source"
            source.mkdir()
            probe=source/"src/bin/remote_trace_probe.rs"
            probe.parent.mkdir(parents=True)
            probe.write_bytes((RUNNER.ROOT/"src/bin/remote_trace_probe.rs").read_bytes())
            lock=source/"Cargo.lock"
            lock.write_bytes(b"exact lock bytes")
            rows=[]
            for path in (probe,lock):
                raw=path.read_bytes()
                rows.append({"path":path.relative_to(source).as_posix(),"bytes":len(raw),
                             "sha256":hashlib.sha256(raw).hexdigest(),"mode":0o644})
            source_info={"root":source,"member_rows":rows,"path_count":2,
                         "path_bytes":sum(row["bytes"] for row in rows)}
            class FakeDriver:
                MAX_SOURCE_BYTES=2*1024**3
                @staticmethod
                def safe_relative(root_path,rel): return Path(root_path)/rel
                @staticmethod
                def hash_file(path,limit=None):
                    path=Path(path); info=path.stat(); data=path.read_bytes()
                    return hashlib.sha256(data).hexdigest(),len(data),info
                @staticmethod
                def source_unchanged(_info): return True
                @staticmethod
                def sanitized_build_env(base,tools,out): return {"PATH":base.get("PATH","")}
                @staticmethod
                def atomic_json(path,value):
                    path=Path(path); path.parent.mkdir(parents=True,exist_ok=True)
                    path.write_text(json.dumps(value))
                @staticmethod
                def revalidate_tool_files(_tools): return True,{}
            tools={name:{"path":"/unused/"+name} for name in ("cargo","rustc","cargo_lambda","zig")}
            tool={"tools":tools,"manifest_sha256":"a"*64,"review_sha256":"b"*64}
            source_validator=lambda *args:(FakeDriver,source_info,tool)
            command_calls=[]
            def command_runner(*args):
                command_calls.append(args[0])
                return {"exit_code":0,"stop_reason":None,"logs_complete":True}
            real_overlay=RUNNER.overlay_probe
            def tamper_after_overlay(driver,info,staged,derived):
                result=real_overlay(driver,info,staged,derived)
                (Path(staged)/"Cargo.lock").write_bytes(b"tampered staged lock")
                return result
            output=root/"runs"/"one"
            output.parent.mkdir()
            disk=lambda _path:SimpleNamespace(free=RUNNER.START_FREE+1024**3)
            with mock.patch.object(RUNNER,"overlay_probe",side_effect=tamper_after_overlay):
                result=RUNNER.run_build(
                    SimpleNamespace(source_root=source,toolchain_manifest=Path("/unused"),
                        toolchain_review=Path("/unused"),toolchain_manifest_sha256="c"*64,
                        toolchain_review_sha256="d"*64,output=output),
                    platform_fn=lambda:("linux","x86_64"),disk_usage_fn=disk,
                    command_runner=command_runner,source_validator=source_validator)
            self.assertEqual(command_calls,[])
            self.assertEqual(result["status"],"SYNTHETIC_PROBE_BUILD_FAILED")
            self.assertIn("STAGED_SOURCE_DRIFT",result["failure"]["message"])
            self.assertTrue((output/"workspace/Cargo.lock").is_file())
            self.assertEqual(lock.read_bytes(),b"exact lock bytes")

if __name__=="__main__":
    unittest.main()
