import importlib.util,json,unittest,subprocess
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
HERE=Path(__file__).resolve().parent
s=importlib.util.spec_from_file_location("ca_wrapper",HERE/"run_hosted_pressure.py");m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
class CanonicalCaTests(unittest.TestCase):
 def test_path_and_hash_match_actual_pinned_image_regular_file(self):
  proof=json.loads((HERE/"actual-ca-bundle-image-proof-v1.json").read_text())
  row=next(x for x in proof["paths"] if x["regular"])
  self.assertEqual(m.CA_BUNDLE,"/"+row["path"]);self.assertEqual(m.CA_SHA,row["sha256"]);self.assertEqual(m.CA_BYTES,row["bytes"]);self.assertFalse(row["symlink"])
  args=m.docker_base(Path("/stage"),Path("/source"),Path("/output"),Path("/q"),Path("binding-plan-v1.json"),Path("/tls"),"job")
  self.assertIn("QUALIFICATION_DEFAULT_CA_BUNDLE="+m.CA_BUNDLE,args)
 def test_guard_requires_regular_nonsymlink_size_and_sha(self):
  command=m.ca_preflight_command(m.IMAGE);script=command[command.index("-euc")+1]
  for required in ('test -f "$1"','test ! -L "$1"','wc -c','sha256sum "$1"'):self.assertIn(required,script)
  with patch.object(m,"run_command",return_value=SimpleNamespace(stdout=(m.CA_SHA+"  "+m.CA_BUNDLE+"\n").encode())):
   row=m.verify_ca_bundle(m.IMAGE);self.assertFalse(row["symlink"])
  with patch.object(m,"run_command",return_value=SimpleNamespace(stdout=("0"*64+"  "+m.CA_BUNDLE+"\n").encode())):
   with self.assertRaisesRegex(ValueError,"PINNED_REGULAR_CA_BUNDLE_SHA"):m.verify_ca_bundle(m.IMAGE)
  with patch.object(m,"run_command",side_effect=subprocess.CalledProcessError(1,command)):
   with self.assertRaises(subprocess.CalledProcessError):m.verify_ca_bundle(m.IMAGE)
 def test_fixture_strict_symlink_refusal_unchanged(self):
  new=HERE.parent/"current-native-pressure-qualification-v2/pressure_fixture.py";old=HERE.parent/"current-native-pressure-qualification-v1/pressure_fixture.py"
  self.assertEqual(new.read_bytes(),old.read_bytes())
  self.assertIn("not DEFAULT_CA_BUNDLE.is_file() or DEFAULT_CA_BUNDLE.is_symlink()",new.read_text())
if __name__=="__main__":unittest.main()
