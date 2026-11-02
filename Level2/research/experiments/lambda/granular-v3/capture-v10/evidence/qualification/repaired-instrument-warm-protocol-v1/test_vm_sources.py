import importlib.util, subprocess, tempfile, re, ast, hashlib, json, sys
from pathlib import Path
P=Path(__file__).with_name('prepare_vm_sources.py')
STAGE=Path(__file__).with_name('stage_input_bundle.py')
stage_spec=importlib.util.spec_from_file_location('stage_input_bundle',STAGE);stage_module=importlib.util.module_from_spec(stage_spec);stage_spec.loader.exec_module(stage_module)
spec=importlib.util.spec_from_file_location('prepare_vm_sources',P);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
class VmSourceTests(__import__('unittest').TestCase):
 def test_seed_is_one_known_scenario_and_mounts_readonly_inputs(self):
  seed=m.render_seed('on-warm20')
  self.assertIn('SCENARIO_ID=on-warm20',seed)
  self.assertIn('qual-input',seed);self.assertIn('qual-images',seed);self.assertIn('ro qual-diagnostic /mnt/qual-input',seed)
  with self.assertRaises(ValueError):m.render_seed('all-at-once')
 def test_guest_contract_is_pinned_no_network_and_records_runtime(self):
  guest=m.render_guest_run()
  self.assertIn('--network=none',guest);self.assertIn('--pull=never',guest)
  self.assertIn('/var/lang',guest);self.assertIn('runtime-os.txt',guest)
  self.assertIn('helper-ldd.txt',guest)
  self.assertIn('openssl-setup.json',guest);self.assertIn('server-key.pem',guest)
  self.assertIn('private_key_archived',guest)
  self.assertIn('36074d65f9fc0e374385509d21ec732c3f56fe08aa38de5943e313ba32faf091',guest)
  self.assertIn('44773d5ce97f8f5c015d5ba75a4b1f5d52fdb5796d092081c06f1ed97f02ca04',guest)
 def test_input_stager_manifest_is_valid_json_and_dependencies_are_present(self):
  value={'status':'INPUT_BUNDLE_STAGED_NOT_RUN','files':[{'path':'source-root/python/helper_capture.py','sha256':'a'*64,'bytes':1}]}
  with tempfile.TemporaryDirectory() as td:
   manifest_path=Path(td)/'input-manifest.json'
   parsed=stage_module.write_manifest(manifest_path,value)
   self.assertTrue(manifest_path.read_bytes().endswith(b'\n'))
   self.assertEqual(parsed['files'][0]['path'],'source-root/python/helper_capture.py')
  stage_source=STAGE.read_text()
  for name in ('python/','exporter_memory_fixture.py','helper_capture.py','telemetry_memory_fixture.py','actions.py','telemetry-limit-launcher'):
   self.assertIn(name,stage_source)
 def test_guest_input_verifier_round_trip_and_tamper_failure(self):
  verifier=Path(__file__).with_name('verify_input_bundle.py')
  with tempfile.TemporaryDirectory() as td:
   root=Path(td);payload=b'pinned input';(root/'sample.txt').write_bytes(payload)
   row={'path':'sample.txt','bytes':len(payload),'sha256':hashlib.sha256(payload).hexdigest()}
   (root/'input-manifest.json').write_text(json.dumps({'status':'INPUT_BUNDLE_STAGED_NOT_RUN','files':[row]}))
   subprocess.run([sys.executable,str(verifier),str(root)],check=True,capture_output=True)
   (root/'sample.txt').write_bytes(b'tampered')
   failed=subprocess.run([sys.executable,str(verifier),str(root)],capture_output=True)
   self.assertNotEqual(failed.returncode,0)
 def test_input_stager_refuses_existing_destination_before_copy(self):
  with tempfile.TemporaryDirectory() as td:
   dest=Path(td)/'existing';dest.mkdir()
   with self.assertRaises(ValueError):stage_module.stage(dest)
   self.assertEqual(list(dest.iterdir()),[])
 def test_qemu_no_nic_and_limits_are_bounded(self):
  run=m.render_run_vm()
  self.assertIn('-nic none',run)
  p=m.render_host_plan('on-warm20')
  self.assertEqual(p['vm_guard_seconds'],1800);self.assertEqual(p['disk_preflight_floor_plus_bytes'],3*1024**3)
  self.assertEqual(p['outer_guard_stop_headroom_bytes'],512*1024**2)
 def test_generated_shell_and_embedded_receipt_python_syntax(self):
  guest=m.render_guest_run()
  src=guest.split("<<'PYTLS'\n",1)[1].split('\nPYTLS',1)[0]
  ast.parse(src)
  subprocess.run(['/bin/bash','-n'],input=guest,text=True,check=True)
  host=m.render_host_launch();subprocess.run(['/bin/bash','-n'],input=host,text=True,check=True)
  self.assertIn('storage_guard.py',host);self.assertIn('vm_guard.py',host)
  self.assertIn('5a0a0321726472b76b64b16ec20838cf5d7410a1fbcf863e8719bbfbb831c5d7',host)
if __name__=='__main__':import unittest;unittest.main()
