"""Reviewed opt-in publisher. Default is a read-only plan; no native build or deployment."""
import argparse,hashlib,importlib.util,json,os,subprocess,sys,tempfile
from pathlib import Path
HERE=Path(__file__).resolve().parent
def module(path,name):
 s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
def descriptor(authority,root,gate,manifest_bytes):
 def ref(path):
  p=root/path;return {"path":path,"bytes":p.stat().st_size,"sha256":gate.sha(p)}
 d={k:authority[k] for k in ("parent_freeze","parent_build","native_v3_qualification","native_v3_verifier_result","full_archive_closure","runtime_artifacts")}
 d.update(successor_freeze=ref("evidence/source/freeze.json"),successor_build={"path":"evidence/build/manifest.json","bytes":len(manifest_bytes),"sha256":hashlib.sha256(manifest_bytes).hexdigest()},controller_patches={"python/campaign.py":authority["campaign_patch"],"python/current_native_qualification_transition.py":{"before":None,"after":[(root/"python/current_native_qualification_transition.py").stat().st_size,gate.sha(root/"python/current_native_qualification_transition.py")]}})
 return d
def isolated_verify(root,gate,authority,build_bytes,desc):
 # Hardlink exact immutable inputs into a temporary root; no expanded source copies.
 with tempfile.TemporaryDirectory(prefix="native-transition-verify-") as work:
  stage=Path(work).resolve();paths={gate.AUTHORITY_PATH,"python/current_native_qualification_transition.py","evidence/source/freeze.json"}
  paths.update(row["path"] for row in json.loads((root/"evidence/source/freeze.json").read_text())["artifacts"])
  paths.update(authority[k]["path"] for k in ("parent_freeze","parent_build","native_v3_qualification","native_v3_verifier_result","full_archive_closure"))
  paths.update(row["path"] for row in authority["runtime_artifacts"].values())
  for rel in paths:
   p=Path(rel)
   if p.is_absolute() or ".." in p.parts:raise ValueError("UNSAFE_STAGING_PATH")
   source=root/p
   if not source.is_file() or source.is_symlink() or not source.resolve().is_relative_to(root):raise ValueError("UNSAFE_STAGING_SOURCE")
   target=stage/p;target.parent.mkdir(parents=True,exist_ok=True);os.link(source,target)
  target=stage/"evidence/build/manifest.json";target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(build_bytes)
  target=stage/gate.REVIEW_PATH;target.parent.mkdir(parents=True,exist_ok=True);target.write_text(json.dumps(desc,indent=2,sort_keys=True)+"\n")
  return gate.verify(stage,json.loads((root/"config/telemetry-allocation-contract-v2.json").read_text()))
def publish(root):
 root=root.resolve();sys.path.insert(0,str(root/"python"));import campaign
 from actions import run_action
 gate=module(root/"python/current_native_qualification_transition.py","transition_active")
 rekey=module(HERE/"controller_rekey.py","controller_rekey")
 authority=gate.bind_authority(root)
 # All approvals/source checks precede first canonical mutation.
 for k in ("parent_freeze","parent_build","native_v3_qualification","native_v3_verifier_result","full_archive_closure"):gate.load(root,authority[k])
 if not campaign.gate_is_current(root,"verify-local"):raise ValueError("FRESH_VERIFY_LOCAL_GATE_REQUIRED")
 campaign.require_verified_sources(root)
 # Existing action writer creates STARTED first; supersede_json preserves prior bytes.
 def preserve(directory):
  outputs=[]
  for k in ("parent_freeze","parent_build"):
   row=authority[k];source=root/row["path"]
   campaign.atomic_create(root/"evidence/source/objects"/row["sha256"],source.read_bytes());outputs.append(root/"evidence/source/objects"/row["sha256"])
  return {"artifact_paths":outputs,"status":"PARENT_IDENTITIES_PRESERVED"}
 run_action(root,"controller-native-parent-preservation",[sys.executable,__file__,"--publish","--stage","parent"],preserve,inputs=[root/authority[k]["path"] for k in ("parent_freeze","parent_build")],why="Preserve exact reviewed native parent identities before controller-only freeze.")
 # Run fresh full suite through action recorder, then canonical freezer through existing CLI.
 def tests(directory):
  subprocess.run([sys.executable,"-B","-m","unittest","discover","-s","tests","-p","test*.py"],cwd=root,check=True,stdout=(directory/"tests.stdout").open("wb"),stderr=(directory/"tests.stderr").open("wb"))
  return {"artifact_paths":[directory/"tests.stdout",directory/"tests.stderr"],"status":"FRESH_PYTHON_TESTS_PASSED"}
 run_action(root,"controller-native-transition-tests",[sys.executable,__file__,"--publish","--stage","tests"],tests,inputs=sorted((root/"python").rglob("*.py")),why="Fresh actual Python suite before controller-only source freeze.")
 subprocess.run([sys.executable,"-B","python/campaign.py","freeze-source"],cwd=root,check=True)
 if not campaign.gate_is_current(root,"freeze-source"):raise ValueError("FRESH_FREEZE_GATE_REQUIRED")
 raw,provenance=rekey.prepare(root,root/"python/current_native_qualification_transition.py")
 desc=descriptor(authority,root,gate,raw)
 isolated_verify(root,gate,authority,raw,desc)
 def build(directory):
  # Recheck after isolated full verification and before each canonical write.
  current,again=rekey.prepare(root,root/"python/current_native_qualification_transition.py")
  if current!=raw or again!=provenance:raise ValueError("REKEY_INPUT_CHANGED")
  target=root/"evidence/build/manifest.json"
  campaign.supersede_json(target,json.loads(raw),root/"evidence/build/history")
  campaign.supersede_json(root/gate.REVIEW_PATH,desc,(root/gate.REVIEW_PATH).parent/"history")
  result=gate.verify(root,json.loads((root/"config/telemetry-allocation-contract-v2.json").read_text()))
  output=directory/"controller-rekey-provenance.json";campaign.atomic_create_json(output,provenance)
  return {"status":"CONTROLLER_ONLY_BUILD_REKEYED_NO_DEPLOYMENT","transition":result,"artifact_paths":[target,root/gate.REVIEW_PATH,root/"evidence/source/freeze.json",output]}
 inputs=[root/"config/campaign.json",root/"evidence/source/freeze.json",root/gate.AUTHORITY_PATH,*sorted((root/"python").rglob("*.py"))]
 receipt=run_action(root,"build",[sys.executable,__file__,"--publish","--stage","rekey"],build,inputs=inputs,why="Rekey controller source identity only; preserve native provenance and require full native-v3 transition verification.")
 campaign.mark_gate(root,"build",receipt)
 if not campaign.gate_is_current(root,"build"):raise ValueError("BUILD_GATE_NOT_CURRENT")
 return {"status":"CONTROLLER_ONLY_REKEY_PUBLISHED_NOT_DEPLOYED","action_id":receipt["action_id"],"campaign_admission":False,"deployment_authorized":False}
def main():
 p=argparse.ArgumentParser();p.add_argument("--root",type=Path,required=True);p.add_argument("--publish",action="store_true");a=p.parse_args()
 if not a.publish:
  print(json.dumps({"status":"DRY_RUN_NO_MUTATION","requirements":["final pinned authority","fresh verify-local gate","fresh complete Python suite","existing freezer action","isolated full transition verification","recorded build action and atomic history"],"native_build":False,"deployment":False}));return
 print(json.dumps(publish(a.root)))
if __name__=="__main__":main()
