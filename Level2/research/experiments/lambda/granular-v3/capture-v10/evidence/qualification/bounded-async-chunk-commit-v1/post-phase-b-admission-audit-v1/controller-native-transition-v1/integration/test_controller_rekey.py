import importlib.util,unittest,json,copy
from pathlib import Path
s=importlib.util.spec_from_file_location("rekey",Path(__file__).with_name("controller_rekey.py"));m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
class Test(unittest.TestCase):
 def parent(self):return {"schema_version":5,"source_freeze_sha256":"a"*64,"verified_source_identity_sha256":"native-original","package_sha256":"worker","telemetry_layer_sha256":"layer","build_toolchain":{"host":"linux"},"worker_package_path":"parent/path"}
 def test_exact_three_field_rekey_and_native_provenance(self):
  p=self.parent();original=copy.deepcopy(p);raw=json.dumps(p).encode();out,receipt=m.derive_build(p,raw,"a"*64,"b"*64,"c"*64);v=json.loads(out)
  self.assertEqual(p,original);self.assertEqual(set(k for k in set(v)|set(p) if v.get(k)!=p.get(k)),set(m.FIELDS))
  self.assertEqual(v["verified_source_identity_sha256"],"native-original");self.assertEqual(v["worker_package_path"],"parent/path")
  self.assertEqual(receipt["native_parent_source_freeze_sha256"],"a"*64);self.assertFalse(receipt["native_recompiled"]);self.assertFalse(receipt["build_gate_written"])
 def test_deterministic(self):
  p=self.parent();raw=json.dumps(p).encode();self.assertEqual(m.derive_build(p,raw,"a"*64,"b"*64,"c"*64),m.derive_build(p,raw,"a"*64,"b"*64,"c"*64))
 def test_wrong_parent(self):
  with self.assertRaisesRegex(ValueError,"PARENT_FREEZE"):m.derive_build(self.parent(),b"x","d"*64,"b"*64,"c"*64)
 def test_unchanged_freeze(self):
  with self.assertRaisesRegex(ValueError,"SUCCESSOR_MUST"):m.derive_build(self.parent(),b"x","a"*64,"a"*64,"c"*64)
 def test_schema_and_digest_refusal(self):
  p=self.parent();p["schema_version"]=4
  with self.assertRaisesRegex(ValueError,"SCHEMA5"):m.derive_build(p,b"x","a"*64,"b"*64,"c"*64)
  with self.assertRaisesRegex(ValueError,"SHA256"):m.derive_build(self.parent(),b"x","a"*64,"bad","c"*64)
