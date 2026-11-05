import importlib.util,unittest,tempfile,json,sys,subprocess
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).parent
def load(path,name):
 s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
pub=load(HERE/"publish_transition.py","pub")
fixtures=load(HERE.parent/"test_transition.py","fixtures")
class Test(unittest.TestCase):
 def test_default_dry_run_does_not_create_root(self):
  with tempfile.TemporaryDirectory() as t:
   root=Path(t)/"absent";r=subprocess.run([sys.executable,"-B",str(HERE/"publish_transition.py"),"--root",str(root)],capture_output=True,check=True)
   self.assertEqual(json.loads(r.stdout)["status"],"DRY_RUN_NO_MUTATION");self.assertFalse(root.exists())
 def full(self,mutate=False):
  with tempfile.TemporaryDirectory() as t:
   root=Path(t).resolve();f=fixtures.FullVerify();allocation,authority,parent,build=f.fixture(root)
   m=fixtures.m;(root/"config").mkdir();(root/"config/telemetry-allocation-contract-v2.json").write_text(json.dumps(allocation))
   authority_doc=json.loads((root/m.AUTHORITY_PATH).read_text());desc=json.loads((root/m.REVIEW_PATH).read_text());raw=(root/"evidence/build/manifest.json").read_bytes()
   if mutate:(root/"runtime/helper").write_bytes(b"bad")
   before=(root/"evidence/build/manifest.json").read_bytes()
   with patch.object(m,"AUTHORITY_SHA256",authority),patch.object(m,"PARENT_FREEZE_SHA256",parent),patch.object(m,"PARENT_BUILD_SHA256",build):
    if mutate:
     with self.assertRaisesRegex(m.TransitionError,"RUNTIME_ARTIFACT_DRIFT"):pub.isolated_verify(root,m,authority_doc,raw,desc)
    else:self.assertEqual(pub.isolated_verify(root,m,authority_doc,raw,desc)["status"],"QUALIFIED_NATIVE_V3_CONTROLLER_ONLY_TRANSITION")
   self.assertEqual((root/"evidence/build/manifest.json").read_bytes(),before)
 def test_isolated_full_verify_before_publication(self):self.full()
 def test_isolated_runtime_corruption_refused(self):self.full(True)
 def test_publisher_retains_existing_action_and_gate_semantics(self):
  s=(HERE/"publish_transition.py").read_text()
  self.assertIn('run_action(root,"build"',s);self.assertIn('campaign.mark_gate(root,"build",receipt)',s)
  self.assertLess(s.index('isolated_verify(root,gate,authority,raw,desc)'),s.index('campaign.supersede_json(target'))
  self.assertIn('campaign.gate_is_current(root,"verify-local")',s);self.assertIn('campaign.require_verified_sources(root)',s)
