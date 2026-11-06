"""Exact three-file native-readiness migration. Stage/dry-run default; no deployment."""
import argparse,ast,hashlib,importlib.util,json,os,subprocess,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
EPOCH=HERE.parent
PARENT_FREEZE="34dd29747ac0b9a93fa31ea5a7075d32fb61881d6bfde5a4bbdf8a89d3deab4d"
PARENT_BUILD="f834bf5bb8bafb006312251e60f827c6ed0d1289769b7c584b80cef862de125f"
MAP={"readiness_budget_epoch_policy_candidate.py":"readiness_budget_epoch_policy.py","readiness_budget_epoch_admission_candidate.py":"readiness_budget_epoch_admission.py","native_readiness_epoch_transition.py":"current_native_qualification_transition.py"}
def need(v,msg):
 if not v:raise ValueError(msg)
def digest(raw):return hashlib.sha256(raw).hexdigest()
def file_sha(p):
 h=hashlib.sha256()
 with p.open("rb") as f:
  for chunk in iter(lambda:f.read(1048576),b""):h.update(chunk)
 return h.hexdigest()
def encode(d):return (json.dumps(d,indent=2,sort_keys=True)+"\n").encode()
def transform(name,raw,authority=None):
 text=raw.decode()
 if name in ("readiness_budget_epoch_policy_candidate.py","readiness_budget_epoch_admission_candidate.py"):
  text=text.replace("readiness_budget_epoch_policy_candidate","readiness_budget_epoch_policy")
  text=text.replace("readiness_budget_epoch_admission_candidate","readiness_budget_epoch_admission")
 if name=="native_readiness_epoch_transition.py":
  need(text.splitlines().count("AUTHORITY_SHA256=None")==1,"EXACT_UNBOUND_GATE_PIN_REQUIRED")
  if authority:
   need(len(authority)==64 and all(c in "0123456789abcdef" for c in authority),"AUTHORITY_SHA")
   text=text.replace("\nAUTHORITY_SHA256=None\n",'\nAUTHORITY_SHA256="'+authority+'"\n',1)
 ast.parse(text);return text.encode()
def safe_target(root,relative):
 root=root.resolve();rel=Path(relative);need(not rel.is_absolute() and ".." not in rel.parts and rel.parts,"UNSAFE_PATCH_PATH")
 at=root
 for i,part in enumerate(rel.parts):
  at=at/part;need(not at.is_symlink(),"PATCH_SYMLINK_ANCESTOR")
  if i<len(rel.parts)-1:need(at.is_dir(),"PATCH_ANCESTOR_NOT_DIRECTORY")
 need(at.resolve().is_relative_to(root),"UNSAFE_PATCH_FILE")
 return at
def safe_file(root,relative):
 at=safe_target(root,relative);need(at.is_file(),"PATCH_FILE_MISSING");return at
def preserve_cas(root,backups,atomic_create):
 # Validate all existing objects BEFORE any installation or CAS creation.
 for digest_value,data in backups:
  path=safe_target(root,Path("evidence/source/objects")/digest_value)
  need(digest(data)==digest_value,"BACKUP_SHA_MISMATCH")
  if path.exists() or path.is_symlink():
   safe_file(root,path.relative_to(root));need(path.read_bytes()==data and file_sha(path)==digest_value,"BACKUP_CAS_CONFLICT")
 for digest_value,data in backups:
  path=root/"evidence/source/objects"/digest_value
  if not path.exists():atomic_create(path,data)
  need(safe_file(root,path.relative_to(root)).read_bytes()==data,"BACKUP_CAS_DRIFT")
 return [root/"evidence/source/objects"/digest_value for digest_value,_ in backups]
def prepare_tests(directory):
 raw={f.name:f.read_bytes() for f in sorted(directory.glob("test*.py"))}
 prepared=[]
 for name,data in raw.items():
  text=data.decode()
  for old,new in MAP.items():text=text.replace(old,new).replace(old.removesuffix(".py"),new.removesuffix(".py"))
  text=text.replace('HERE / "current_native_qualification_transition.py"','HERE.parent / "python" / "current_native_qualification_transition.py"')
  ast.parse(text,filename=name);prepared.append((name,data,text.encode()))
 for name,data in raw.items():need((directory/name).read_bytes()==data,"TEST_CHANGED_DURING_STAGE")
 need({f.name for f in directory.glob("test*.py")}==set(raw),"TEST_PATHSET_CHANGED_DURING_STAGE")
 return prepared
def validate_staged(root,output):
 manifest_path=output/"patch-manifest.json";m=json.loads(manifest_path.read_text())
 need(m["test_files"],"STAGED_TESTS_EMPTY")
 expected={row["staged_path"] for row in m["files"]+m["test_files"]}|{str(manifest_path.relative_to(root))}
 actual={str(p.relative_to(root)) for p in output.rglob("*") if p.is_file() or p.is_symlink()}
 need(actual==expected,"STAGED_EXECUTABLE_PATHSET_DRIFT")
 for row in m["files"]+m["test_files"]:
  target=safe_file(root,row["staged_path"]);need(target.stat().st_size==row["after"]["bytes"] and file_sha(target)==row["after"]["sha256"],"STAGED_EXECUTABLE_DRIFT")
  ast.parse(target.read_text(),filename=str(target))
 return file_sha(manifest_path)
def run_staged_tests(root,output):
 before=validate_staged(root,output)
 env=os.environ.copy();env["PYTHONPATH"]=str(output/"python")+os.pathsep+str(root/"python")
 result=subprocess.run([sys.executable,"-B","-m","unittest","discover","-s",str(output/"tests"),"-p","test*.py","-v"],cwd=root,env=env)
 need(validate_staged(root,output)==before,"STAGED_MANIFEST_CHANGED_DURING_TESTS")
 result.check_returncode()
 return {"status":"STAGED_EXECUTABLE_CLOSURE_TESTED","manifest_sha256":before}
def snapshot(root,output,authority=None):
 need(not output.exists() and output.resolve().is_relative_to(HERE),"UNIQUE_MIGRATION_OUTPUT_REQUIRED")
 need(file_sha(root/"evidence/source/freeze.json")==PARENT_FREEZE and file_sha(root/"evidence/build/manifest.json")==PARENT_BUILD,"PARENT_IDENTITY_DRIFT")
 frozen=json.loads((root/"evidence/source/freeze.json").read_text())
 for row in frozen["artifacts"]:
  f=root/row["path"];need(f.is_file() and not f.is_symlink() and f.stat().st_size==row["bytes"] and file_sha(f)==row["sha256"],"PARENT_SOURCE_DRIFT:"+row["path"])
 raw={n:(EPOCH/"candidate"/n).read_bytes() for n in MAP}
 transformed={n:transform(n,v,authority) for n,v in raw.items()}
 tests=prepare_tests(EPOCH/"candidate")
 for n,v in raw.items():need((EPOCH/"candidate"/n).read_bytes()==v,"CANDIDATE_CHANGED_DURING_STAGE")
 output.mkdir(parents=True);(output/"python").mkdir();(output/"tests").mkdir();rows=[]
 for n,target in MAP.items():
  before=(root/"python"/target).read_bytes();after=transformed[n];(output/"python"/target).write_bytes(after)
  rows.append({"path":"python/"+target,"candidate_source":{"path":str((EPOCH/"candidate"/n).relative_to(root)),"bytes":len(raw[n]),"sha256":digest(raw[n])},"before":{"bytes":len(before),"sha256":digest(before)},"after":{"bytes":len(after),"sha256":digest(after)},"staged_path":str((output/"python"/target).relative_to(root))})
 # Tests are prepared/parsed before publishing any output directory.
 test_rows=[]
 for filename,data,after in tests:
  target=output/"tests"/filename
  target.write_bytes(after)
  test_rows.append({"candidate_source":{"path":str((EPOCH/"candidate"/filename).relative_to(root)),"bytes":len(data),"sha256":digest(data)},"after":{"bytes":len(after),"sha256":digest(after)},"staged_path":str(target.relative_to(root))})
 manifest={"schema":"native-readiness-exact-controller-patch-v1","status":"DRAFT_NOT_APPROVED","install_authorized":False,"parent_freeze_sha256":PARENT_FREEZE,"parent_build_sha256":PARENT_BUILD,"authority_sha256":authority,"files":rows,"test_files":test_rows,"source_paths_changed":[r["path"] for r in rows],"native_rebuild":False,"deployment_authorized":False}
 (output/"patch-manifest.json").write_bytes(encode(manifest));return manifest
def literal_string(raw,name):
 tree=ast.parse(raw)
 values=[n.value.value for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id==name for t in n.targets) and isinstance(n.value,ast.Constant) and isinstance(n.value.value,str)]
 need(len(values)==1,"EXACT_LITERAL:"+name);return values[0]
def check_issued_authority(root,m):
 row=next(r for r in m["files"] if r["path"]=="python/current_native_qualification_transition.py")
 raw=safe_file(root,row["staged_path"]).read_bytes()
 path=literal_string(raw,"AUTHORITY_PATH");pin=literal_string(raw,"AUTHORITY_SHA256")
 need(pin==m["authority_sha256"],"GATE_AUTHORITY_PIN_MISMATCH")
 authority=safe_file(root,path);ref=m.get("issued_authority_ref")
 need(isinstance(ref,dict) and ref=={"path":path,"bytes":authority.stat().st_size,"sha256":file_sha(authority)} and ref["sha256"]==pin,"ISSUED_AUTHORITY_DRIFT")
 doc=json.loads(authority.read_text());need(doc["status"]=="ROOT_APPROVED_NATIVE_READINESS_EPOCH_AUTHORITY","AUTHORITY_NOT_APPROVED")
 return authority
def write_all(fd,data):
 remaining=memoryview(data)
 while remaining:
  n=os.write(fd,remaining);need(isinstance(n,int) and 0<n<=len(remaining),"SHORT_OR_ZERO_WRITE");remaining=remaining[n:]
def write_checked_temp(temp,data,expected):
 fd=os.open(temp,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o644)
 try:write_all(fd,data);os.fsync(fd)
 finally:os.close(fd)
 need(temp.stat().st_size==len(data) and file_sha(temp)==expected,"TEMP_WRITE_IDENTITY_MISMATCH")
def verify_manifest(root,path,expected):
 path=safe_file(root,path.absolute().relative_to(root));need(file_sha(path)==expected,"PATCH_MANIFEST_PIN");m=json.loads(path.read_text())
 need(m["schema"]=="native-readiness-exact-controller-patch-v1" and m["status"]=="ROOT_APPROVED_EXACT_NATIVE_READINESS_CONTROLLER_PATCH" and m["install_authorized"] is True,"ROOT_PATCH_APPROVAL_REQUIRED")
 need(m["parent_freeze_sha256"]==PARENT_FREEZE and m["parent_build_sha256"]==PARENT_BUILD and m["installer_sha256"]==file_sha(Path(__file__)),"PATCH_PARENT_OR_INSTALLER_PIN")
 need(len(m["files"])==3 and {r["path"] for r in m["files"]}=={"python/"+x for x in MAP.values()},"EXACT_THREE_PATCHES_REQUIRED")
 for row in m["files"]:
  for which,pathkey in (("before","path"),("after","staged_path")):
   rel=Path(row[pathkey]);p=safe_file(root,rel)
   need(p.stat().st_size==row[which]["bytes"] and file_sha(p)==row[which]["sha256"],"PATCH_BYTE_DRIFT")
 need(m.get("authority_sha256"),"PINNED_AUTHORITY_REQUIRED")
 check_issued_authority(root,m)
 need(m.get("test_files"),"TEST_CLOSURE_REQUIRED")
 for row in m["test_files"]:
  f=safe_file(root,row["staged_path"]);need(f.stat().st_size==row["after"]["bytes"] and file_sha(f)==row["after"]["sha256"],"TEST_CLOSURE_DRIFT")
 if "original_pinned_manifest" in m:
  need(m.get("installer_review_status")=="ROOT_APPROVED_INSTALLER_ONLY_UPDATE","ROOT_INSTALLER_REVIEW_REQUIRED")
  ref=m["original_pinned_manifest"];original=safe_file(root,ref["path"]);need(original.stat().st_size==ref["bytes"] and file_sha(original)==ref["sha256"],"ORIGINAL_TESTED_MANIFEST_DRIFT")
  before=json.loads(original.read_text());expected_manifest=dict(before,installer_sha256=m["installer_sha256"])
  actual={k:v for k,v in m.items() if k not in ("original_pinned_manifest","issued_authority_ref","final_tests","installer_review_status")}
  need(actual==expected_manifest,"ONLY_INSTALLER_CHANGE_ALLOWED")
  tests=m["final_tests"];baseline=safe_file(root,tests["baseline_receipt"]["path"]);b=json.loads(baseline.read_text())
  need(baseline.stat().st_size==tests["baseline_receipt"]["bytes"] and file_sha(baseline)==tests["baseline_receipt"]["sha256"],"FINAL_BASELINE_REF")
  need(b["status"]=="BASELINE_STAGED_MODULE_TESTS_PASSED" and b["tests_run"]==743 and b["failures"]==b["errors"]==b["skipped"]==0 and b["staged_manifest_sha256"]==ref["sha256"],"FINAL_BASELINE743_REQUIRED")
  need(b.get("offline_test_overlay_only") is True and all(b.get(k) is False for k in ("active_source_edited","runtime_gate_patched","lambda_invoked")),"FINAL_BASELINE_SCOPE")
  entry=HERE/"baseline_staged_tests.py";need(b["entrypoint"]=={"path":str(entry.resolve()),"bytes":entry.stat().st_size,"sha256":file_sha(entry)},"FINAL_BASELINE_ENTRYPOINT")
  expected_rows={Path(row["path"]).stem:row for row in m["files"]}
  need(len(b["loaded_modules"])==3 and {row["canonical_name"] for row in b["loaded_modules"]}==set(expected_rows),"FINAL_BASELINE_MODULES")
  for observed in b["loaded_modules"]:
   row=expected_rows[observed["canonical_name"]];need(Path(observed["loaded_file"]).resolve()==(root/row["staged_path"]).resolve() and observed["sha256"]==row["after"]["sha256"] and observed["bytes"]==row["after"]["bytes"],"FINAL_BASELINE_EXECUTED_BYTES")
  for field in ("baseline_terminal","suite_terminal"):
   r=tests[field];f=safe_file(root,r["path"]);need(f.stat().st_size==r["bytes"] and file_sha(f)==r["sha256"] and json.loads(f.read_text())["status"]=="SUCCEEDED","FINAL_TEST_ACTION")
  baseline_terminal=json.loads(safe_file(root,tests["baseline_terminal"]["path"]).read_text())
  suite_terminal=json.loads(safe_file(root,tests["suite_terminal"]["path"]).read_text())
  need(tests["baseline_receipt"]["path"] in baseline_terminal["argv"],"BASELINE_ACTION_BINDING")
  need("test-staged" in suite_terminal["argv"] and str(Path(ref["path"]).parent) in suite_terminal["argv"],"SUITE_ACTION_BINDING")
  folder=Path(tests["suite_terminal"]["path"]).parent
  need(tests["suite_stdout"]["path"]==str(folder/"command.stdout.log") and tests["suite_stderr"]["path"]==str(folder/"command.stderr.log"),"SUITE_LOG_BINDING")
  r=tests["suite_stdout"];f=safe_file(root,r["path"]);need(f.stat().st_size==r["bytes"] and file_sha(f)==r["sha256"] and json.loads(f.read_text())=={"status":"STAGED_EXECUTABLE_CLOSURE_TESTED","manifest_sha256":ref["sha256"]},"FINAL57_STAGE_BINDING")
  r=tests["suite_stderr"];f=safe_file(root,r["path"]);need(f.stat().st_size==r["bytes"] and file_sha(f)==r["sha256"],"FINAL57_LOG_REF")
  import re
  need(re.search(r"Ran 57 tests in [0-9.]+s\s+OK\s*$",f.read_text()),"FINAL57_REQUIRED")
 return m
def install(root,path,expected):
 sys.path.insert(0,str(root/"python"));from actions import run_action,atomic_create,atomic_create_json
 m=verify_manifest(root,path,expected)
 need(file_sha(root/"evidence/source/freeze.json")==PARENT_FREEZE and file_sha(root/"evidence/build/manifest.json")==PARENT_BUILD,"PARENT_DRIFT")
 def owned(directory):
  verify_manifest(root,path,expected)
  backup_rows=[(row["before"]["sha256"],safe_file(root,row["path"]).read_bytes()) for row in m["files"]]
  backups=preserve_cas(root,backup_rows,atomic_create)
  # Every old/new file verified and all backups persisted before first replacement.
  for row in m["files"]:
   dest=root/row["path"];tmp=dest.with_name(dest.name+".native-readiness-"+directory.name+".tmp")
   data=(root/row["staged_path"]).read_bytes()
   write_checked_temp(tmp,data,row["after"]["sha256"])
   os.replace(tmp,dest);fd=os.open(dest.parent,os.O_RDONLY);os.fsync(fd);os.close(fd)
  receipt=directory/"installed-exact-three.json";atomic_create_json(receipt,{"status":"EXACT_THREE_CONTROLLER_FILES_INSTALLED_NOT_FROZEN","files":m["files"],"source_freeze_changed":False,"build_changed":False,"deployment_authorized":False})
  return {"artifact_paths":[*backups,*[root/r["path"] for r in m["files"]],receipt],"status":"SOURCE_INSTALLED_REQUIRES_FRESH_VERIFY_LOCAL_FREEZE_REKEY"}
 return run_action(root,"native-readiness-controller-exact-install",[sys.executable,__file__,"install"],owned,inputs=[path,Path(__file__),*[root/r["path"] for r in m["files"]],*[root/r["staged_path"] for r in m["files"]]],why="Install exact root-reviewed three-file controller delta; preserve all native compiler/package identities.")
def rekey_plan(root,authority):
 need(isinstance(authority,str) and len(authority)==64 and all(c in "0123456789abcdef" for c in authority),"AUTHORITY_SHA_REQUIRED")
 parent=root/"evidence/source/objects"/PARENT_BUILD;need(file_sha(parent)==PARENT_BUILD,"PARENT_BUILD_CAS")
 old=json.loads(parent.read_text());new=dict(old);new["source_freeze_sha256"]=file_sha(root/"evidence/source/freeze.json");need(new["source_freeze_sha256"]!=PARENT_FREEZE,"NOOP_REKEY_FORBIDDEN");new["previous_build_manifest_sha256"]=PARENT_BUILD;new["controller_transition"]={"authority_sha256":authority,"parent_build_sha256":PARENT_BUILD}
 for key in set(old)|set(new):
  if key not in ("source_freeze_sha256","previous_build_manifest_sha256","controller_transition"):need(old.get(key)==new.get(key),"NATIVE_BUILD_DRIFT")
 return {"status":"EXACT_BUILD_REKEY_PLAN_NOT_PUBLISHED","manifest":new,"manifest_sha256":digest(encode(new)),"native_recompiled":False,"original_native_verified_source_identity_preserved":True,"deployment_authorized":False}
def main():
 p=argparse.ArgumentParser();p.add_argument("operation",choices=("stage","test-staged","install","rekey-plan"));p.add_argument("--root",type=Path,required=True);p.add_argument("--output",type=Path);p.add_argument("--authority-sha256");p.add_argument("--manifest",type=Path);p.add_argument("--manifest-sha256");p.add_argument("--execute",action="store_true");a=p.parse_args();root=a.root.resolve()
 if a.operation=="stage":need(a.output is not None,"OUTPUT_REQUIRED");print(json.dumps(snapshot(root,a.output.resolve(),a.authority_sha256),indent=2));return
 if a.operation=="test-staged":
  need(a.output is not None,"STAGED_OUTPUT_REQUIRED")
  print(json.dumps(run_staged_tests(root,a.output.resolve())));return
 if a.operation=="rekey-plan":print(json.dumps(rekey_plan(root,a.authority_sha256),indent=2));return
 need(a.manifest and a.manifest_sha256,"EXACT_MANIFEST_REQUIRED")
 if not a.execute:print(json.dumps({"status":"INSTALL_DRY_RUN_ONLY","manifest":verify_manifest(root,a.manifest,a.manifest_sha256)}));return
 sys.path.insert(0,str(root/"python"));from actions import campaign_lock
 with campaign_lock(root):print(json.dumps(install(root,a.manifest,a.manifest_sha256),default=str))
if __name__=="__main__":main()
