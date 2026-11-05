"""Focused current Phase B runtime closure tests; temporary sources only."""
import hashlib,importlib.util,json,shutil,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location("current_phase_b_orchestrator",HERE/"phase_b_orchestrator.py")
o=importlib.util.module_from_spec(spec);spec.loader.exec_module(o)
class RuntimeClosureTests(unittest.TestCase):
 def test_actual_package_contains_nonimport_probe_and_missing_copy_refused(self):
  manifest=json.loads((HERE/"runtime-package-manifest-v3.json").read_bytes());rows={r["path"]:r for r in manifest["files"]}
  rel="probe/src/bin/remote_trace_probe.rs";self.assertIn(rel,rows)
  self.assertEqual((rows[rel]["sha256"],rows[rel]["bytes"]),("fdf62ef60cad6203bd81afcd98337fe94e67653a8bdc71f782ca4e14cf35701a",7265))
  with tempfile.TemporaryDirectory() as td:
   temp=Path(td);shutil.copytree(HERE/"runtime-package-v3",temp/"runtime-package-v3");shutil.copyfile(HERE/"runtime-package-manifest-v3.json",temp/"runtime-package-manifest-v3.json")
   review={"runtime_package_manifest_sha256":hashlib.sha256((temp/"runtime-package-manifest-v3.json").read_bytes()).hexdigest()}
   with patch.object(o,"HERE",temp):
    self.assertEqual(o.verify_runtime_package(review),temp/"runtime-package-v3")
    (temp/"runtime-package-v3"/rel).unlink()
    with self.assertRaisesRegex(o.Refusal,"RUNTIME_PACKAGE_SOURCE_IDENTITY"):o.verify_runtime_package(review)
 def overlay(self,temp):
  root=temp/"overlay";root.mkdir();root.chmod(0o755)
  paths=["bin","lib","lib/python3.12","lib/python3.12/empty"]
  for name in paths:(root/name).mkdir(exist_ok=True);(root/name).chmod(0o755)
  body=b"synthetic-python-only-for-metadata";file=root/"bin/python3.12";file.write_bytes(body);file.chmod(0o755)
  file_row={"path":"bin/python3.12","bytes":len(body),"sha256":hashlib.sha256(body).hexdigest(),"mode":0o755}
  manifest={"entries":[{**file_row,"type":"file","mode":"0o755"},{"path":"lib/python3.12/empty","type":"directory","bytes":0,"sha256":None,"mode":"0o755"}]}
  raw=(json.dumps(manifest,sort_keys=True)+"\n").encode();(root/"overlay-files.sha256.json").write_bytes(raw)
  dirs=[{"path":name,"mode":0o755} for name in paths]
  return root,file_row,dirs,hashlib.sha256(raw).hexdigest()
 def test_synthetic_original_entries_directory_normalization_passes(self):
  with tempfile.TemporaryDirectory() as td:
   temp=Path(td);root,row,dirs,pin=self.overlay(temp)
   with patch.object(o,"OVERLAY_SHA256",pin):self.assertEqual(o.verify_overlay(temp,"overlay",[row],dirs),root.resolve())
 def test_wrong_directory_mode_refused(self):
  with tempfile.TemporaryDirectory() as td:
   temp=Path(td);root,row,dirs,pin=self.overlay(temp);(root/"lib/python3.12/empty").chmod(0o700)
   with patch.object(o,"OVERLAY_SHA256",pin):
    with self.assertRaisesRegex(o.Refusal,"OVERLAY_DIRECTORY_SET_OR_MODE_CHANGED"):o.verify_overlay(temp,"overlay",[row],dirs)
 def test_missing_declared_directory_refused(self):
  with tempfile.TemporaryDirectory() as td:
   temp=Path(td);root,row,dirs,pin=self.overlay(temp);(root/"lib/python3.12/empty").rmdir()
   with patch.object(o,"OVERLAY_SHA256",pin):
    with self.assertRaisesRegex(o.Refusal,"OVERLAY_DIRECTORY_SET_OR_MODE_CHANGED"):o.verify_overlay(temp,"overlay",[row],dirs)
 def test_extra_directory_refused(self):
  with tempfile.TemporaryDirectory() as td:
   temp=Path(td);root,row,dirs,pin=self.overlay(temp);(root/"unexpected-empty").mkdir()
   with patch.object(o,"OVERLAY_SHA256",pin):
    with self.assertRaisesRegex(o.Refusal,"OVERLAY_DIRECTORY_SET_OR_MODE_CHANGED"):o.verify_overlay(temp,"overlay",[row],dirs)
 def test_overlay_root_mode_refused(self):
  with tempfile.TemporaryDirectory() as td:
   temp=Path(td);root,row,dirs,pin=self.overlay(temp);root.chmod(0o750)
   with patch.object(o,"OVERLAY_SHA256",pin):
    with self.assertRaisesRegex(o.Refusal,"OVERLAY_DIRECTORY_SET_OR_MODE_CHANGED"):o.verify_overlay(temp,"overlay",[row],dirs)
 def test_container_caps_and_protocol_rounds_unchanged(self):
  args=o.docker_run_argv(o.CONTAINER_IMAGE_ID,helper=Path("/helper"),launcher=Path("/launcher"),probe=Path("/probe"),package=Path("/package"),source_root=Path("/source"),overlay=Path("/overlay"),tls_dir=Path("/tls"),output=Path("/out"),name="fixture-only-no-run")
  for flag,want in (("--memory","192m"),("--memory-swap","192m"),("--cpus","2"),("--pids-limit","96"),("--user","65534:65534"),("--network","none")):self.assertIn(flag+"="+want,args)
  self.assertIn("/tmp:rw,nosuid,nodev,size=96m",args);self.assertIn("--read-only",args);self.assertIn("PYTHONDONTWRITEBYTECODE=1",args);self.assertEqual(o.CONTAINER_TIMEOUT_SECONDS,300)
  self.assertIn("--rounds 2;",args[-1]);self.assertIn("--rounds 1 --fault-case trace_cap",args[-1])
  candidate=json.loads((HERE/"candidate.json").read_bytes());self.assertEqual(candidate["launcher_rlimit_as_bytes"],40*1024**2)
if __name__=="__main__":unittest.main()
