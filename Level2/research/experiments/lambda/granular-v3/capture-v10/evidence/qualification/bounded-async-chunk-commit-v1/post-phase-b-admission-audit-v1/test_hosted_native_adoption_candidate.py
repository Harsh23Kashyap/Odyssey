import importlib.util,json,tempfile,unittest,copy,struct,hashlib
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).resolve().parent
s=importlib.util.spec_from_file_location("adoption",HERE/"hosted_native_adoption_candidate.py")
a=importlib.util.module_from_spec(s);s.loader.exec_module(a)
ROOT=HERE.parents[3]
class AdoptionTests(unittest.TestCase):
 def test_actual_full_source_and_evidence(self):
  r=a.inspect(ROOT)
  self.assertEqual(r["source"]["members"],24408)
  self.assertFalse(r["campaign_admission"]);self.assertFalse(r["execution_allowed"])
 def test_missing_phase_b_is_refused(self):
  with patch.object(a,"inspect",return_value={}):
   with self.assertRaisesRegex(a.Refused,"PHASE_B_REQUIRED"):a.verify_execution(ROOT,{})
 def test_candidate_never_authorizes_execution(self):
  with patch.object(a,"inspect",return_value={}):
   with self.assertRaisesRegex(a.Refused,"INACTIVE_CANDIDATE"):a.verify_execution(ROOT,{},phase_b={},root_review={})
 def test_changed_pin_and_traversal_refused(self):
  with tempfile.TemporaryDirectory() as d:
   r=Path(d);p=r/"x";p.write_text("{}")
   with self.assertRaisesRegex(a.Refused,"REFERENCE_IDENTITY"):a.pinned(r,{"path":"x","bytes":2,"sha256":"0"*64})
   with self.assertRaisesRegex(a.Refused,"UNSAFE_PATH"):a.regular(r,"../x")
 def test_symlink_refused(self):
  with tempfile.TemporaryDirectory() as d:
   r=Path(d);(r/"x").write_text("x");(r/"link").symlink_to(r/"x")
   with self.assertRaisesRegex(a.Refused,"SYMLINK"):a.regular(r,"link")
 def test_archive_full_get_mismatch(self):
  pins=json.loads((HERE/"adoption-pins-v1.json").read_text())
  r=json.loads((ROOT/pins["references"]["build_retention"]["path"]).read_text())
  r["get"]["sha256"]="0"*64
  with self.assertRaisesRegex(a.Refused,"ARCHIVE_FULL_GET"):a.retention(r,"build",[13417555770,111820620,"d4ca8ba0c46015091c524c84b89859d85eae32ffc6013d47b5ae98fa8f18f5bd"])
 def test_terminal_source_and_failed_command_refused(self):
  pins=json.loads((HERE/"adoption-pins-v1.json").read_text());r=json.loads((ROOT/pins["references"]["build_terminal"]["path"]).read_text())
  tool=r["toolchain_manifest_sha256"];review=r["source_review_sha256"]
  for field,value,reason in [("source_manifest_sha256","0"*64,"TERMINAL_BINDING"),("commands",[{"exit_code":1}],"COMMAND_FAILURE")]:
   bad=copy.deepcopy(r);bad[field]=value
   with self.assertRaisesRegex(a.Refused,reason):a.check_terminal(bad,"BUILT_NOT_DEPLOYED",tool,review)
 def test_wrong_elf_and_dynamic_launcher(self):
  with tempfile.TemporaryDirectory() as d:
   r=Path(d);p=r/"elf";h=bytearray(120);h[:7]=b"\x7fELF\x02\x01\x01";h[18:20]=(62).to_bytes(2,"little");h[32:40]=(64).to_bytes(8,"little");h[54:56]=(56).to_bytes(2,"little");h[56:58]=(1).to_bytes(2,"little");h[64:68]=(3).to_bytes(4,"little");p.write_bytes(h);p.chmod(0o755)
   row={"path":"elf","bytes":120,"sha256":a.digest(p)}
   with self.assertRaisesRegex(a.Refused,"LAUNCHER_PT_INTERP"):a.elf(r,row,"static-telemetry-launcher")
   h[18:20]=(183).to_bytes(2,"little");p.write_bytes(h);row["sha256"]=a.digest(p)
   with self.assertRaisesRegex(a.Refused,"ELF_ARCHITECTURE"):a.elf(r,row,"bootstrap")
if __name__=="__main__":unittest.main()
