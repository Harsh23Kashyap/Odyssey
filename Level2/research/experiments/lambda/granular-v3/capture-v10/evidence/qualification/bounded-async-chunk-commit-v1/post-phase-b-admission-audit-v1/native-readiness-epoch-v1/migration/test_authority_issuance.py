import importlib.util,unittest
from pathlib import Path
spec=importlib.util.spec_from_file_location("i",Path(__file__).with_name("issue_authority_and_patch.py"));i=importlib.util.module_from_spec(spec);spec.loader.exec_module(i)
class Test(unittest.TestCase):
 def test_only_status_authority_changes_original_preserved(self):
  d={"schema":"native-qualified-readiness-epoch-authority-v1","status":"DRAFT_NOT_APPROVED","approved_scope":{"max":231}}
  out=i.status_only(d);self.assertEqual(d["status"],"DRAFT_NOT_APPROVED");self.assertEqual(out,{**d,"status":"ROOT_APPROVED_NATIVE_READINESS_EPOCH_AUTHORITY"})
 def test_cycle_refused(self):
  with self.assertRaisesRegex(ValueError,"CYCLE"):i.status_only({"schema":"native-qualified-readiness-epoch-authority-v1","status":"DRAFT_NOT_APPROVED","successor_build_sha256":"x"})
 def test_exact_pin_only_and_delta62(self):
  raw=b'"""gate"""\nAUTHORITY_SHA256=None\nX=1\n';out=i.pin(raw,"a"*64);self.assertEqual(len(out)-len(raw),62);self.assertEqual(out.replace(b'"'+b"a"*64+b'"',b"None"),raw)
 def test_duplicate_pin_refused(self):
  with self.assertRaises(ValueError):i.pin(b"AUTHORITY_SHA256=None\nAUTHORITY_SHA256=None\n","a"*64)

 def test_pinned_test_fixture_keeps_all_methods_and_normalizes_only_literal(self):
  raw=b'class Test:\n def test_example(self):\n            gate_source = (HERE.parent / "python" / "current_native_qualification_transition.py").read_bytes()\n            assert True\n'
  out=i.adapt_pinned_test("test_native_readiness_epoch_transition.py",raw)
  self.assertEqual(out.count(b"def test_"),raw.count(b"def test_"));self.assertIn(b"self.assertEqual(normalized_pin_count, 1)",out)
  self.assertIn(b"assert True",out)
 def test_missing_fixture_location_refused(self):
  with self.assertRaisesRegex(ValueError,"EXACT_TEST_GATE_SOURCE"):i.adapt_pinned_test("test_native_readiness_epoch_transition.py",b"no_known_fixture=1")
 def test_authority_table_rejects_modified_staged_code(self):
  import tempfile,json
  with tempfile.TemporaryDirectory() as t:
   root=Path(t);rows=[];table={}
   for name in ("policy","admission","current_native_qualification_transition"):
    p=root/(name+".py");p.write_bytes(b"X=1\n");path="python/"+name+".py";row={"path":path,"before":{"bytes":1,"sha256":"before"},"after":{"bytes":4,"sha256":i.sha(p)},"staged_path":p.name};rows.append(row);table[path]={"before":row["before"],"after":({"bytes":66,"normalized_sha256":"n"} if name=="current_native_qualification_transition" else row["after"])}
   i.check_authority_patch_table({"readiness_epoch_controller_patches":table},{"files":rows},root,lambda raw:"n")
   table["python/policy.py"]["after"]={"bytes":4,"sha256":"wrong"}
   with self.assertRaisesRegex(ValueError,"AFTER_ROW"):i.check_authority_patch_table({"readiness_epoch_controller_patches":table},{"files":rows},root,lambda raw:"n")

 def test_output_conflict_preflight_no_partial_writes(self):
  import tempfile
  with tempfile.TemporaryDirectory() as t:
   root=Path(t).resolve();(root/"conflict").write_bytes(b"existing")
   with self.assertRaisesRegex(ValueError,"CONFLICT"):i.preflight_outputs(root,{"newdir/new":b"new","conflict":b"different"})
   self.assertFalse((root/"newdir").exists())
 def test_output_symlink_ancestor_refused(self):
  import tempfile
  with tempfile.TemporaryDirectory() as t:
   root=Path(t).resolve();(root/"real").mkdir();(root/"alias").symlink_to(root/"real",target_is_directory=True)
   with self.assertRaisesRegex(ValueError,"SYMLINK"):i.preflight_outputs(root,{"alias/new":b"data"})
 def test_baseline_skip_or_scope_or_entrypoint_drift_refused(self):
  import tempfile,copy
  from unittest.mock import patch
  with tempfile.TemporaryDirectory() as t:
   root=Path(t).resolve();entry=root/"baseline_staged_tests.py";entry.write_text("testentry=1")
   expected={};base={"status":"BASELINE_STAGED_MODULE_TESTS_PASSED","tests_run":743,"failures":0,"errors":0,"skipped":0,"staged_manifest_sha256":"manifest","offline_test_overlay_only":True,"active_source_edited":False,"runtime_gate_patched":False,"lambda_invoked":False,"entrypoint":{"path":str(entry),"bytes":entry.stat().st_size,"sha256":i.sha(entry)},"loaded_modules":[]}
   for key,val,reason in (("skipped",1,"BASELINE743"),("offline_test_overlay_only",False,"OFFLINE_SCOPE"),("runtime_gate_patched",True,"OFFLINE_SCOPE"),("entrypoint",{},"ENTRYPOINT")):
    modified=copy.deepcopy(base);modified[key]=val
    with patch.object(i,"HERE",root),self.assertRaisesRegex(ValueError,reason):i.validate_baseline(root,modified,"manifest",expected)

 def test_cli_relative_inputs_normalized_before_prepare(self):
  import tempfile,contextlib,types,sys,json,io
  from unittest.mock import patch
  with tempfile.TemporaryDirectory() as t:
   root=Path(t).resolve();(root/"stage").mkdir()
   for name in ("draft.json","derivation.json","baseline.json"):(root/name).write_text("{}")
   seen={}
   def fake_prepare(r,stage,draft,derivation,baseline,ba,sa,output):
    seen.update(root=r,stage=stage,draft=draft,derivation=derivation,baseline=baseline,output=output);return {"status":"PATHS_CHECKED"},{},{},{}
   fakeactions=types.SimpleNamespace(campaign_lock=lambda root:contextlib.nullcontext(),run_action=None,atomic_create=None,atomic_create_json=None)
   argv=[str(Path(i.__file__)),"--root",str(root),"--stage","stage","--draft","draft.json","--derivation","derivation.json","--baseline","baseline.json","--baseline-action","a","--suite-action","b","--output","new-output"]
   with patch.object(sys,"argv",argv),patch.dict(sys.modules,{"actions":fakeactions}),patch.object(i,"prepare",side_effect=fake_prepare),contextlib.redirect_stdout(io.StringIO()) as out:i.main()
   self.assertEqual(json.loads(out.getvalue())["status"],"PATHS_CHECKED")
   for name,expected in (("stage","stage"),("draft","draft.json"),("derivation","derivation.json"),("baseline","baseline.json"),("output","new-output")):self.assertEqual(seen[name],root/expected)
   self.assertFalse((root/"new-output").exists())
 def test_root_local_relative_symlink_rejected(self):
  import tempfile
  with tempfile.TemporaryDirectory() as t:
   root=Path(t).resolve();(root/"real").write_text("{}");(root/"alias").symlink_to(root/"real")
   with self.assertRaisesRegex(ValueError,"SYMLINK"):i.root_local(root,"alias","file")
