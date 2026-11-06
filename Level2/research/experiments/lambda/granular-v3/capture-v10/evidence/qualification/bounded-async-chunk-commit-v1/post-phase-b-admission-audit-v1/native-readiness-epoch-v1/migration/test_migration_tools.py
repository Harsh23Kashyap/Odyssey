import importlib.util,unittest,tempfile,hashlib,json,os
from pathlib import Path
s=importlib.util.spec_from_file_location("m",Path(__file__).with_name("migrate_exact_controller.py"));m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
class Test(unittest.TestCase):
 def test_policy_admission_canonical_transform_only(self):
  raw=b'from readiness_budget_epoch_policy_candidate import validate_epoch\nPOLICY_REL="python/readiness_budget_epoch_policy_candidate.py"\n'
  out=m.transform("readiness_budget_epoch_admission_candidate.py",raw)
  self.assertEqual(out,b'from readiness_budget_epoch_policy import validate_epoch\nPOLICY_REL="python/readiness_budget_epoch_policy.py"\n')
 def test_one_gate_pin_only(self):
  raw=b'AUTHORITY_SHA256=None\nVALUE=42\n'
  # Production assignment is required on its own exact line.
  raw=b'"""gate"""\n'+raw
  out=m.transform("native_readiness_epoch_transition.py",raw,"a"*64)
  self.assertEqual(out.replace(b'"'+b'a'*64+b'"',b"None"),raw)
 def test_gate_duplicate_pin_refused(self):
  with self.assertRaises(ValueError):m.transform("native_readiness_epoch_transition.py",b"\nAUTHORITY_SHA256=None\nAUTHORITY_SHA256=None\n","a"*64)
 def test_invalid_python_refused(self):
  with self.assertRaises(SyntaxError):m.transform("readiness_budget_epoch_policy_candidate.py",b"def invalid(")

 def test_existing_identical_cas_accepted_no_atomic_create(self):
  with tempfile.TemporaryDirectory() as t:
   root=Path(t).resolve();raw=b"existing";h=m.digest(raw);p=root/"evidence/source/objects"/h;p.parent.mkdir(parents=True);p.write_bytes(raw)
   calls=[];m.preserve_cas(root,[(h,raw)],lambda *args:calls.append(args));self.assertEqual(calls,[]);self.assertEqual(p.read_bytes(),raw)
 def test_conflicting_cas_refuses_before_any_creation(self):
  with tempfile.TemporaryDirectory() as t:
   root=Path(t).resolve();raw=b"existing";h=m.digest(raw);p=root/"evidence/source/objects"/h;p.parent.mkdir(parents=True);p.write_bytes(b"conflict")
   calls=[]
   with self.assertRaisesRegex(ValueError,"CAS_CONFLICT"):m.preserve_cas(root,[(m.digest(b"missing"),b"missing"),(h,raw)],lambda *args:calls.append(args))
   self.assertEqual(calls,[]);self.assertEqual(p.read_bytes(),b"conflict")
 def test_ancestor_symlink_source_staged_and_manifest_refused(self):
  with tempfile.TemporaryDirectory() as t:
   root=Path(t).resolve();real=root/"real";real.mkdir();(real/"file").write_bytes(b"x");(root/"alias").symlink_to(real,target_is_directory=True)
   with self.assertRaisesRegex(ValueError,"SYMLINK"):m.safe_file(root,"alias/file")
 def test_authority_nonhex_refused(self):
  with tempfile.TemporaryDirectory() as t:
   with self.assertRaisesRegex(ValueError,"AUTHORITY_SHA"):m.rekey_plan(Path(t),"z"*64)
 def test_noop_rekey_refused_with_synthetic_parent_constants(self):
  from unittest.mock import patch
  with tempfile.TemporaryDirectory() as t:
   root=Path(t);freeze=b"currentfreeze";fh=m.digest(freeze);build=json.dumps({"source_freeze_sha256":fh}).encode();bh=m.digest(build);p=root/"evidence/source/objects"/bh;p.parent.mkdir(parents=True);p.write_bytes(build);(root/"evidence/source/freeze.json").write_bytes(freeze)
   with patch.object(m,"PARENT_BUILD",bh),patch.object(m,"PARENT_FREEZE",fh),self.assertRaisesRegex(ValueError,"NOOP_REKEY"):m.rekey_plan(root,"a"*64)

 def test_malformed_test_refuses_before_stage_exists(self):
  from unittest.mock import patch
  with tempfile.TemporaryDirectory() as t:
   root=Path(t).resolve();migration=root/"epoch/migration";migration.mkdir(parents=True);candidate=root/"epoch/candidate";candidate.mkdir();(root/"python").mkdir();(root/"evidence/source").mkdir(parents=True);(root/"evidence/build").mkdir()
   for n,target in m.MAP.items():
    (root/"python"/target).write_text("old=1\n")
    (candidate/n).write_text('"""gate"""\nAUTHORITY_SHA256=None\n' if n=="native_readiness_epoch_transition.py" else "new=2\n")
   (candidate/"test_bad.py").write_text("def malformed(")
   freeze=root/"evidence/source/freeze.json";freeze.write_text(json.dumps({"artifacts":[]}));build=root/"evidence/build/manifest.json";build.write_text("{}");output=migration/"stage"
   with patch.object(m,"HERE",migration),patch.object(m,"EPOCH",root/"epoch"),patch.object(m,"PARENT_FREEZE",m.file_sha(freeze)),patch.object(m,"PARENT_BUILD",m.file_sha(build)),self.assertRaises(SyntaxError):m.snapshot(root,output)
   self.assertFalse(output.exists())
 def staged_fixture(self,root):
  output=root/"stage";(output/"python").mkdir(parents=True);(output/"tests").mkdir()
  p=output/"python/gate.py";p.write_text("x=1\n");test=output/"tests/test_x.py";test.write_text("import unittest\n")
  def row(f):return {"staged_path":str(f.relative_to(root)),"after":{"bytes":f.stat().st_size,"sha256":m.file_sha(f)}}
  (output/"patch-manifest.json").write_text(json.dumps({"files":[row(p)],"test_files":[row(test)]}))
  return output,test
 def test_tampered_staged_test_refused_before_subprocess(self):
  from unittest.mock import patch
  with tempfile.TemporaryDirectory() as t:
   root=Path(t).resolve();output,test=self.staged_fixture(root);test.write_text("raise RuntimeError('tamper')\n")
   with patch.object(m.subprocess,"run") as run,self.assertRaisesRegex(ValueError,"EXECUTABLE_DRIFT"):m.run_staged_tests(root,output)
   run.assert_not_called()
 def test_unknown_staged_test_refused_before_subprocess(self):
  from unittest.mock import patch
  with tempfile.TemporaryDirectory() as t:
   root=Path(t).resolve();output,test=self.staged_fixture(root);(output/"tests/test_extra.py").write_text("raise RuntimeError('unreviewed')\n")
   with patch.object(m.subprocess,"run") as run,self.assertRaisesRegex(ValueError,"PATHSET_DRIFT"):m.run_staged_tests(root,output)
   run.assert_not_called()
 def test_during_execution_test_mutation_refused_after_subprocess(self):
  from unittest.mock import patch,Mock
  with tempfile.TemporaryDirectory() as t:
   root=Path(t).resolve();output,test=self.staged_fixture(root)
   def mutate(*a,**kw):test.write_text("changed=1\n");return Mock()
   with patch.object(m.subprocess,"run",side_effect=mutate),self.assertRaisesRegex(ValueError,"EXECUTABLE_DRIFT"):m.run_staged_tests(root,output)

 def test_short_writes_complete_and_temp_hash_checked(self):
  from unittest.mock import patch
  with tempfile.TemporaryDirectory() as t:
   temp=Path(t)/"written.tmp";raw=b"exact content across short writes";real=os.write;calls=[]
   def short(fd,data):calls.append(len(data));return real(fd,data[:3])
   with patch.object(m.os,"write",side_effect=short):m.write_checked_temp(temp,raw,m.digest(raw))
   self.assertEqual(temp.read_bytes(),raw);self.assertGreater(len(calls),1)
 def test_zero_write_refused(self):
  from unittest.mock import patch
  with tempfile.TemporaryDirectory() as t:
   with patch.object(m.os,"write",return_value=0),self.assertRaisesRegex(ValueError,"ZERO_WRITE"):m.write_checked_temp(Path(t)/"zero.tmp",b"abc",m.digest(b"abc"))
 def authority_fixture(self,root):
  authority=root/"evidence/authority.json";authority.parent.mkdir(parents=True);authority.write_text(json.dumps({"status":"ROOT_APPROVED_NATIVE_READINESS_EPOCH_AUTHORITY"}));h=m.file_sha(authority)
  gate=root/"staged/gate.py";gate.parent.mkdir();gate.write_text('AUTHORITY_PATH="evidence/authority.json"\nAUTHORITY_SHA256="'+h+'"\n')
  manifest={"authority_sha256":h,"files":[{"path":"python/current_native_qualification_transition.py","staged_path":"staged/gate.py"}],"issued_authority_ref":{"path":"evidence/authority.json","bytes":authority.stat().st_size,"sha256":h}}
  return authority,manifest
 def test_missing_or_drifted_authority_refused(self):
  with tempfile.TemporaryDirectory() as t:
   root=Path(t).resolve();a,d=self.authority_fixture(root);self.assertEqual(m.check_issued_authority(root,d),a)
   raw=a.read_bytes();a.write_bytes(raw+b" ")
   with self.assertRaisesRegex(ValueError,"AUTHORITY_DRIFT"):m.check_issued_authority(root,d)
   a.unlink()
   with self.assertRaises(ValueError):m.check_issued_authority(root,d)
 def test_manifest_test_drift_refused(self):
  from unittest.mock import patch
  with tempfile.TemporaryDirectory() as t:
   root=Path(t).resolve();a,d=self.authority_fixture(root);files=[]
   for target in m.MAP.values():
    before=root/"python"/target;before.parent.mkdir(exist_ok=True);before.write_text("old=1\n")
    after=root/"staged"/target;after.write_text("new=2\n")
    files.append({"path":"python/"+target,"staged_path":"staged/"+target,"before":{"bytes":before.stat().st_size,"sha256":m.file_sha(before)},"after":{"bytes":after.stat().st_size,"sha256":m.file_sha(after)}})
   test=root/"staged/test.py";test.write_text("oldtest=1\n");tr={"staged_path":"staged/test.py","after":{"bytes":test.stat().st_size,"sha256":m.file_sha(test)}};test.write_text("tamper=2\n")
   d.update(schema="native-readiness-exact-controller-patch-v1",status="ROOT_APPROVED_EXACT_NATIVE_READINESS_CONTROLLER_PATCH",install_authorized=True,parent_freeze_sha256=m.PARENT_FREEZE,parent_build_sha256=m.PARENT_BUILD,installer_sha256=m.file_sha(Path(m.__file__)),files=files,test_files=[tr])
   path=root/"review.json";path.write_text(json.dumps(d))
   with patch.object(m,"check_issued_authority"),self.assertRaisesRegex(ValueError,"TEST_CLOSURE_DRIFT"):m.verify_manifest(root,path,m.file_sha(path))
