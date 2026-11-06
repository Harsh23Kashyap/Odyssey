"""Offline baseline unittest overlay: staged exact modules only; never a runtime gate override."""
import argparse,hashlib,importlib.util,json,os,sys,unittest
from pathlib import Path
HERE=Path(__file__).resolve().parent
NAMES=("readiness_budget_epoch_policy","current_native_qualification_transition","readiness_budget_epoch_admission")
def need(v,msg):
 if not v:raise ValueError(msg)
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def load_module(name,path):
 spec=importlib.util.spec_from_file_location(name,path);need(spec and spec.loader,"MODULE_SPEC")
 mod=importlib.util.module_from_spec(spec)
 sys.modules[name]=mod  # dataclasses resolve their own canonical module during exec.
 try:spec.loader.exec_module(mod)
 except BaseException:
  sys.modules.pop(name,None);raise
 return mod
def overlay(root,stage):
 spec=importlib.util.spec_from_file_location("staging_integrity",HERE/"migrate_exact_controller.py");integrity=importlib.util.module_from_spec(spec);spec.loader.exec_module(integrity)
 manifest_sha=integrity.validate_staged(root,stage);manifest=json.loads((stage/"patch-manifest.json").read_text())
 expected={Path(row["path"]).stem:row for row in manifest["files"]}
 need(set(expected)==set(NAMES),"EXACT_OVERLAY_THREE_MODULES")
 sys.path.insert(0,str(root/"python"));sys.path.insert(0,str(stage/"python"))
 records=[]
 for name in NAMES:
  path=(root/expected[name]["staged_path"]).resolve();mod=load_module(name,path)
  need(Path(mod.__file__).resolve()==path and digest(path)==expected[name]["after"]["sha256"],"LOADED_MODULE_IDENTITY")
  records.append({"canonical_name":name,"loaded_file":str(path),"bytes":path.stat().st_size,"sha256":digest(path)})
 return integrity,manifest_sha,records
def verify_loaded(records):
 for row in records:
  mod=sys.modules.get(row["canonical_name"])
  need(mod is not None and Path(mod.__file__).resolve()==Path(row["loaded_file"]) and digest(Path(mod.__file__))==row["sha256"],"OVERLAY_REPLACED_OR_CHANGED")
def main():
 p=argparse.ArgumentParser();p.add_argument("--root",type=Path,required=True);p.add_argument("--stage",type=Path,required=True);p.add_argument("--receipt",type=Path,required=True);a=p.parse_args()
 root=a.root.resolve();stage=a.stage.resolve();need(not a.receipt.exists(),"RECEIPT_EXISTS")
 need(a.receipt.resolve().is_relative_to(HERE),"RECEIPT_OUTSIDE_MIGRATION")
 integrity,before,records=overlay(root,stage)
 entry={"path":str(Path(__file__).resolve()),"sha256":digest(Path(__file__)),"bytes":Path(__file__).stat().st_size}
 old_cwd=Path.cwd();os.chdir(root)
 try:
  suite=unittest.defaultTestLoader.discover(str(root/"tests"),pattern="test*.py",top_level_dir=str(root/"tests"))
  verify_loaded(records);result=unittest.TextTestRunner(verbosity=2).run(suite)
 finally:os.chdir(old_cwd)
 verify_loaded(records);need(integrity.validate_staged(root,stage)==before,"STAGE_CHANGED_DURING_BASELINE")
 record={"status":"BASELINE_STAGED_MODULE_TESTS_PASSED" if result.wasSuccessful() else "BASELINE_STAGED_MODULE_TESTS_FAILED","entrypoint":entry,"staged_manifest_sha256":before,"loaded_modules":records,"tests_run":result.testsRun,"failures":len(result.failures),"errors":len(result.errors),"skipped":len(result.skipped),"offline_test_overlay_only":True,"active_source_edited":False,"runtime_gate_patched":False,"lambda_invoked":False}
 a.receipt.write_text(json.dumps(record,indent=2,sort_keys=True)+"\n");print(json.dumps(record))
 return 0 if result.wasSuccessful() else 2
if __name__=="__main__":raise SystemExit(main())
