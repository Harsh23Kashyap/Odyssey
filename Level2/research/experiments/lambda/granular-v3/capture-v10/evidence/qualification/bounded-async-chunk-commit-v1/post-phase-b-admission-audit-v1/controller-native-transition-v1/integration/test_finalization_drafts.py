import importlib.util,unittest,tempfile,hashlib,subprocess,sys
from pathlib import Path
s=importlib.util.spec_from_file_location("draft",Path(__file__).with_name("prepare_finalization_drafts.py"));m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
class Test(unittest.TestCase):
 def test_cas_uses_digest_not_canonical_alias(self):
  r={"path":"evidence/source/freeze.json","bytes":3,"sha256":"a"*64};o=m.cas_ref(r)
  self.assertEqual(o["path"],"evidence/source/objects/"+("a"*64));self.assertEqual(r["path"],"evidence/source/freeze.json")
 def test_reference_rejects_traversal_and_symlink(self):
  with tempfile.TemporaryDirectory() as t:
   root=Path(t).resolve();(root/"data").write_bytes(b"proof");(root/"alias").symlink_to("data")
   for rel in ("../bad","alias"):
    with self.assertRaises(ValueError):m.ref(root,rel)
   self.assertEqual(m.ref(root,"data")["sha256"],hashlib.sha256(b"proof").hexdigest())
 def test_cli_requires_all_proofs_and_never_issues_by_default(self):
  r=subprocess.run([sys.executable,"-B",str(Path(m.__file__)),"--root","."],capture_output=True)
  self.assertNotEqual(r.returncode,0);self.assertIn(b"--verifier",r.stderr)
 def test_draft_statuses_and_no_pin_write(self):
  source=Path(m.__file__).read_text()
  self.assertIn('"status":"DRAFT_NOT_APPROVED"',source);self.assertIn('"authority_pin_inserted":False',source)
  self.assertNotIn(".write_text(",source);self.assertNotIn(".write_bytes(",source)

class ResultEnvelope(unittest.TestCase):
 def test_exact_core_and_both_proof_refs(self):
  core={"status":"READY","proof":"bound"};c={"path":"candidate","bytes":1,"sha256":"a"};v={"path":"verifier","bytes":2,"sha256":"b"}
  m.compare_result(dict(core,candidate_ref=c,validator_ref=v),dict(core,candidate_ref=c,validator_ref=v),c,v)
 def test_swapped_reference_refused(self):
  with self.assertRaisesRegex(ValueError,"CANDIDATE_REFERENCE"):m.compare_result({},{"candidate_ref":{"sha256":"wrong"},"validator_ref":{}},{},{})
 def test_changed_core_or_extra_unvalidated_metadata_refused(self):
  for saved in ({"status":"changed","candidate_ref":{},"validator_ref":{}},{"new_proof":"must_not_drop","candidate_ref":{},"validator_ref":{}}):
   with self.assertRaisesRegex(ValueError,"CORE_DIFFERS"):m.compare_result({"candidate_ref":{},"validator_ref":{}},saved,{},{})
