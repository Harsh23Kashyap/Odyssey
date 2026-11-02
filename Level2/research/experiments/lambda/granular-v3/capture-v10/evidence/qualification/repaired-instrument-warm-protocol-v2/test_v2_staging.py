import ast,importlib.util,json,subprocess,sys,tempfile,hashlib
from pathlib import Path
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2]
v1=ROOT/"evidence/qualification/repaired-instrument-warm-protocol-v1"
def load(path,name):
 spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);sys.modules[name]=m;spec.loader.exec_module(m);return m
stage=load(HERE/"stage_input_bundle_v2.py","stage_v2_under_test")
prep=load(HERE/"prepare_vm_sources_v2.py","prep_v2_under_test")
fixture=v1/"source/pressure_fixture.py"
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
 def test_guest_sets_python_runtime_and_extension_mount(self):
  guest=prep.render_guest_run()
  self.assertIn("--env PYTHONHOME=/var/lang",guest);self.assertIn("--env LD_LIBRARY_PATH=/var/lang/lib",guest)
  self.assertIn("src=$CANDIDATE/telemetry-extension/bootstrap,dst=/opt/granular-telemetry/telemetry-extension,readonly",guest)
  self.assertIn("/qualification/source-root/python",guest)
 def test_generated_v10_shell_templates_are_syntax_valid_and_executable(self):
  root=HERE/"vm-source-templates-v10"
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
 def test_manifest_writer_emits_parseable_newline_terminated_json(self):
  with tempfile.TemporaryDirectory() as td:
   p=Path(td)/"input-manifest.json";got=stage.write_manifest(p,{"status":"INPUT_BUNDLE_STAGED_NOT_RUN","files":[]})
   self.assertTrue(p.read_bytes().endswith(b"\n"));self.assertEqual(json.loads(p.read_text()),got)
 def test_stager_requires_rebuilt_v2_binary_and_refuses_existing_destination(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td);binary=root/"probe";binary.write_bytes(b"tiny")
   with self.assertRaises(ValueError):stage.stage(root/"new",binary,hashlib.sha256(b"wrong").hexdigest())
   existing=root/"exists";existing.mkdir()
   with self.assertRaises(ValueError):stage.stage(existing,binary,hashlib.sha256(b"tiny").hexdigest())
if __name__=="__main__":import unittest;unittest.main()
