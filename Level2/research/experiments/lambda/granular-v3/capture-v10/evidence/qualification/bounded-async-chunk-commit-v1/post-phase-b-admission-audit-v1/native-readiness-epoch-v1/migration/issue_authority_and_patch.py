"""Reproducible root-reviewed status-only authority issuance and exact pin-stage approval."""
import argparse,ast,copy,hashlib,importlib.util,json,re,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
def need(v,msg):
 if not v:raise ValueError(msg)
def encoded(d):return (json.dumps(d,indent=2,sort_keys=True)+"\n").encode()
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def mod(path,name):
 s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
def ref(root,path):return {"path":str(path.relative_to(root)),"bytes":path.stat().st_size,"sha256":sha(path)}
def status_only(authority):
 need(authority.get("schema")=="native-qualified-readiness-epoch-authority-v1" and authority.get("status")=="DRAFT_NOT_APPROVED","AUTHORITY_DRAFT_REQUIRED")
 approved=copy.deepcopy(authority);approved["status"]="ROOT_APPROVED_NATIVE_READINESS_EPOCH_AUTHORITY"
 need({k:v for k,v in approved.items() if k!="status"}=={k:v for k,v in authority.items() if k!="status"},"NON_STATUS_AUTHORITY_CHANGE")
 forbidden={"successor_freeze","successor_build","successor_freeze_sha256","successor_build_sha256"}
 need(not (forbidden&set(approved)),"AUTHORITY_CYCLE")
 return approved
def pin(raw,digest):
 need(raw.splitlines().count(b"AUTHORITY_SHA256=None")==1,"ONE_UNBOUND_PIN")
 result=re.sub(rb"(?m)^AUTHORITY_SHA256=None$",('AUTHORITY_SHA256="'+digest+'"').encode(),raw)
 need(len(result)==len(raw)+62,"PIN_LENGTH")
 need(re.sub(rb'(?m)^AUTHORITY_SHA256="[0-9a-f]{64}"$',b"AUTHORITY_SHA256=None",result)==raw,"PIN_ONLY_CHANGE")
 return result
def check_authority_patch_table(authority,manifest,root,normalize):
 table=authority["readiness_epoch_controller_patches"]
 need(set(table)=={row["path"] for row in manifest["files"]} and len(table)==3,"AUTHORITY_EXACT_THREE_TABLE")
 for row in manifest["files"]:
  need(table[row["path"]]["before"]==row["before"],"AUTHORITY_BEFORE_ROW")
  raw=(root/row["staged_path"]).read_bytes()
  after=({"bytes":len(raw)+62,"normalized_sha256":normalize(raw)} if row["path"]=="python/current_native_qualification_transition.py" else row["after"])
  need(table[row["path"]]["after"]==after,"AUTHORITY_AFTER_ROW")
def adapt_pinned_test(name,raw):
 if name!="test_native_readiness_epoch_transition.py":return raw
 text=raw.decode()
 line='            gate_source = (HERE.parent / "python" / "current_native_qualification_transition.py").read_bytes()'
 need(text.count(line)==1,"EXACT_TEST_GATE_SOURCE_READ_REQUIRED")
 insertion=line+"""
            # Synthetic fixture authorities start from the exact normalized pin literal.
            import re
            gate_source, normalized_pin_count = re.subn(
                rb'(?m)^AUTHORITY_SHA256=(?:None|"[0-9a-f]{64}")$',
                b"AUTHORITY_SHA256=None", gate_source)
            self.assertEqual(normalized_pin_count, 1)
"""
 text=text.replace(line,insertion.rstrip(),1);ast.parse(text);return text.encode()
def successful_action(root,action):
 path=root/"evidence/actions"/action/"terminal.json";need(path.is_file() and not path.is_symlink(),"ACTION_TERMINAL_MISSING")
 doc=json.loads(path.read_text());need(doc["status"]=="SUCCEEDED" and doc["action_id"]==action,"ACTION_NOT_SUCCESSFUL")
 return doc,ref(root,path)
def validate_baseline(root,baseline,manifest_sha,expected):
 need(baseline["status"]=="BASELINE_STAGED_MODULE_TESTS_PASSED" and baseline["tests_run"]==743 and baseline["failures"]==0 and baseline["errors"]==0 and baseline["skipped"]==0 and baseline["staged_manifest_sha256"]==manifest_sha,"BASELINE743_REQUIRED")
 need(baseline.get("offline_test_overlay_only") is True and all(baseline.get(k) is False for k in ("active_source_edited","runtime_gate_patched","lambda_invoked")),"BASELINE_OFFLINE_SCOPE")
 entry=HERE/"baseline_staged_tests.py"
 need(baseline["entrypoint"]=={"path":str(entry.resolve()),"bytes":entry.stat().st_size,"sha256":sha(entry)},"BASELINE_ENTRYPOINT_DRIFT")
 need(len(baseline["loaded_modules"])==3 and {row["canonical_name"] for row in baseline["loaded_modules"]}==set(expected),"BASELINE_OVERLAY_SET")
 for row in baseline["loaded_modules"]:
  target=expected[row["canonical_name"]];need(Path(row["loaded_file"]).resolve()==(root/target["staged_path"]).resolve() and row["sha256"]==target["after"]["sha256"] and row["bytes"]==target["after"]["bytes"],"BASELINE_EXECUTED_BYTES")
def safe_output(root,relative):
 rel=Path(relative);need(not rel.is_absolute() and ".." not in rel.parts and rel.parts,"OUTPUT_PATH")
 at=root
 for i,part in enumerate(rel.parts):
  at=at/part;need(not at.is_symlink(),"OUTPUT_SYMLINK_ANCESTOR")
  if at.exists() and i<len(rel.parts)-1:need(at.is_dir(),"OUTPUT_ANCESTOR_NOT_DIRECTORY")
 need(at.resolve().is_relative_to(root),"OUTPUT_OUTSIDE_ROOT");return at
def preflight_outputs(root,files):
 for rel,raw in files.items():
  target=safe_output(root,rel)
  if target.exists():need(target.is_file() and target.read_bytes()==raw,"EXISTING_OUTPUT_CONFLICT")
def root_local(root,path,kind):
 candidate=Path(path);relative=candidate.relative_to(root) if candidate.is_absolute() else candidate
 target=safe_output(root,relative)
 if kind=="file":need(target.is_file(),"ROOT_LOCAL_FILE_REQUIRED")
 elif kind=="directory":need(target.is_dir(),"ROOT_LOCAL_DIRECTORY_REQUIRED")
 return target
def prepare(root,stage,draft,derivation,baseline,baseline_action,suite_action,output):
 root=root.resolve();stage=root_local(root,stage,"directory")
 draft=root_local(root,draft,"file");derivation=root_local(root,derivation,"file");baseline=root_local(root,baseline,"file")
 output=root_local(root,output,"output")
 safe_output(root,output.relative_to(root))
 need(output.is_relative_to(HERE) and not output.exists(),"UNIQUE_PINNED_OUTPUT_REQUIRED")
 migration=mod(HERE/"migrate_exact_controller.py","exact_migration");generator=mod(HERE/"prepare_authority_draft.py","draft_derivation")
 manifest_sha=migration.validate_staged(root,stage);m=json.loads((stage/"patch-manifest.json").read_text())
 need(m["authority_sha256"] is None and m["status"]=="DRAFT_NOT_APPROVED","TESTED_UNBOUND_STAGE_REQUIRED")
 d=json.loads(draft.read_text());proof=json.loads(derivation.read_text())
 actual,actualproof=generator.prepare(root,stage);need(actual==d and actualproof==proof,"DRAFT_DERIVATION_CHANGED")
 need(proof["staged_manifest_sha256"]==manifest_sha and proof["staged_manifest"]==ref(root,stage/"patch-manifest.json"),"DRAFT_STAGE_BINDING")
 b=json.loads(baseline.read_text());expected={Path(row["path"]).stem:row for row in m["files"]}
 validate_baseline(root,b,manifest_sha,expected)
 baseline_terminal,bt=successful_action(root,baseline_action);suite_terminal,st=successful_action(root,suite_action)
 need(str(baseline.relative_to(root)) in baseline_terminal["argv"],"BASELINE_ACTION_RECEIPT_PATH")
 suite_dir=root/"evidence/actions"/suite_action
 summary=json.loads((suite_dir/"command.stdout.log").read_text());stderr=(suite_dir/"command.stderr.log").read_text()
 need(summary=={"status":"STAGED_EXECUTABLE_CLOSURE_TESTED","manifest_sha256":manifest_sha} and re.search(r"Ran 57 tests in [0-9.]+s\s+OK\s*$",stderr),"STAGED57_REQUIRED")
 need(str(stage.relative_to(root)) in suite_terminal["argv"],"SUITE_ACTION_STAGE")
 approved=status_only(d);authority_raw=encoded(approved);authority_sha=hashlib.sha256(authority_raw).hexdigest()
 gate=mod(stage/"python/current_native_qualification_transition.py","authority_target")
 need(d["normalized_gate_sha256"]==gate.normalized_gate_sha256((stage/"python/current_native_qualification_transition.py").read_bytes()),"NORMALIZED_GATE_BINDING")
 check_authority_patch_table(d,m,root,gate.normalized_gate_sha256)
 rows=copy.deepcopy(m["files"]);payload={}
 for row in rows:
  raw=(root/row["staged_path"]).read_bytes();name=Path(row["path"]).name
  if name=="current_native_qualification_transition.py":raw=pin(raw,authority_sha)
  dest=output/"python"/name;row["staged_path"]=str(dest.relative_to(root));row["after"]={"bytes":len(raw),"sha256":hashlib.sha256(raw).hexdigest()};payload[str(dest.relative_to(root))]=raw
 tests=copy.deepcopy(m["test_files"]);adaptations=[]
 for row in tests:
  raw=(root/row["staged_path"]).read_bytes();name=Path(row["staged_path"]).name;adapted=adapt_pinned_test(name,raw)
  if adapted!=raw:adaptations.append({"test":name,"before_sha256":hashlib.sha256(raw).hexdigest(),"after_sha256":hashlib.sha256(adapted).hexdigest(),"purpose":"Normalize only synthetic fixture gate pin before generating fixture authority; all tests retained; final pinned tests must run."})
  dest=output/"tests"/name;row["staged_path"]=str(dest.relative_to(root));row["after"]={"bytes":len(adapted),"sha256":hashlib.sha256(adapted).hexdigest()};payload[str(dest.relative_to(root))]=adapted
 patch=copy.deepcopy(m);patch.update(status="ROOT_APPROVED_EXACT_NATIVE_READINESS_CONTROLLER_PATCH",install_authorized=True,authority_sha256=authority_sha,installer_sha256=sha(HERE/"migrate_exact_controller.py"),files=rows,test_files=tests)
 inputs=[ref(root,draft),ref(root,derivation),ref(root,baseline),ref(root,stage/"patch-manifest.json"),bt,st,ref(root,suite_dir/"command.stdout.log"),ref(root,suite_dir/"command.stderr.log")]
 plan={"status":"AUTHORITY_AND_PATCH_ISSUANCE_PLAN_NOT_EXECUTED","authority_target":gate.AUTHORITY_PATH,"authority_sha256":authority_sha,"authority_bytes":len(authority_raw),"patch_manifest_target":str((output/"patch-manifest.json").relative_to(root)),"patch_manifest_sha256":hashlib.sha256(encoded(patch)).hexdigest(),"input_refs":inputs,"source_patch_paths":sorted(row["path"] for row in rows),"authority_status_only":True,"gate_change_pin_literal_only":True,"native_altered":False,"budget_extended":False,"installation_authorized_by_this_tool":False,"pinned_stage_tests_executed":False,"test_fixture_adaptations":adaptations,"final_pinned_stage_requires_full57_and_baseline743":True}
 need(migration.validate_staged(root,stage)==manifest_sha,"STAGE_CHANGED_DURING_ISSUANCE_PLAN")
 return plan,authority_raw,patch,payload
def main():
 p=argparse.ArgumentParser();p.add_argument("--root",type=Path,required=True);p.add_argument("--stage",type=Path,required=True);p.add_argument("--draft",type=Path,required=True);p.add_argument("--derivation",type=Path,required=True);p.add_argument("--baseline",type=Path,required=True);p.add_argument("--baseline-action",required=True);p.add_argument("--suite-action",required=True);p.add_argument("--output",type=Path,required=True);p.add_argument("--issue",action="store_true");p.add_argument("--decision",type=Path);p.add_argument("--decision-sha256");a=p.parse_args();root=a.root.resolve()
 sys.path.insert(0,str(root/"python"));from actions import campaign_lock,run_action,atomic_create,atomic_create_json
 with campaign_lock(root):
  a.stage=root_local(root,a.stage,"directory");a.draft=root_local(root,a.draft,"file");a.derivation=root_local(root,a.derivation,"file");a.baseline=root_local(root,a.baseline,"file");a.output=root_local(root,a.output,"output")
  if a.decision is not None:a.decision=root_local(root,a.decision,"file")
  plan,authority,patch,payload=prepare(root,a.stage,a.draft,a.derivation,a.baseline,a.baseline_action,a.suite_action,a.output)
  if not a.issue:print(json.dumps(plan,indent=2));return
  need(a.decision and a.decision_sha256 and sha(a.decision)==a.decision_sha256,"ROOT_DECISION_PIN_REQUIRED");decision=json.loads(a.decision.read_text())
  need(decision["status"]=="ROOT_APPROVED_NATIVE_READINESS_AUTHORITY_AND_PATCH_ISSUANCE" and decision["script_sha256"]==sha(Path(__file__)) and decision["plan_sha256"]==hashlib.sha256(json.dumps(plan,sort_keys=True,separators=(",",":")).encode()).hexdigest(),"ROOT_DECISION_BINDING")
  def issue(directory):
   again,raw,pm,files=prepare(root,a.stage,a.draft,a.derivation,a.baseline,a.baseline_action,a.suite_action,a.output);need(again==plan and raw==authority and pm==patch,"ISSUANCE_INPUT_CHANGED")
   all_outputs={plan["authority_target"]:authority,**files,plan["patch_manifest_target"]:encoded(patch)}
   preflight_outputs(root,all_outputs)
   target=root/plan["authority_target"]
   for rel,raw in all_outputs.items():atomic_create(safe_output(root,rel),raw)
   manifest=root/plan["patch_manifest_target"]
   receipt=directory/"issuance.json";atomic_create_json(receipt,dict(plan,status="ROOT_REVIEWED_AUTHORITY_AND_EXACT_PATCH_ISSUED_NOT_INSTALLED",decision_ref=ref(root,a.decision),authority_ref=ref(root,target),patch_ref=ref(root,manifest)))
   return {"status":"AUTHORITY_AND_PATCH_ISSUED_NOT_INSTALLED","artifact_paths":[target,manifest,receipt,*[root/rel for rel in files]],"native_altered":False,"budget_extended":False,"source_installed":False}
  receipt=run_action(root,"native-readiness-authority-status-only-issuance",[sys.executable,__file__,*sys.argv[1:]],issue,inputs=[a.decision,Path(__file__),*[root/row["path"] for row in plan["input_refs"]]],why="Issue exact root-reviewed status-only pre-successor authority and pin-only staged three-file patch; no installation.")
  print(json.dumps({"action_id":receipt["action_id"],"status":receipt["status"],"result":receipt["result"]}))
if __name__=="__main__":main()
