"""Read-only transition planner. Never freezes, publishes, imports campaign, or deploys."""
import argparse,ast,difflib,hashlib,json
from pathlib import Path
PARENT_FREEZE="7b316c7d04ca2a7cc6ae1fe656ec9a4176aff6c481116c3e14ab06d883482e5d"
PARENT_BUILD="4dcfc75e032868568a72e37f04247dacb9c52db8e90602a9c08f9483e6725f17"
def digest(p):
 h=hashlib.sha256()
 with p.open("rb") as f:
  for chunk in iter(lambda:f.read(1048576),b""):h.update(chunk)
 return h.hexdigest()
def need(v,msg):
 if not v:raise ValueError(msg)
def plan(root,candidate):
 root=root.resolve();candidate=candidate.resolve()
 freeze=root/"evidence/source/freeze.json";build=root/"evidence/build/manifest.json"
 need(digest(freeze)==PARENT_FREEZE and digest(build)==PARENT_BUILD,"PARENT_IDENTITY_DRIFT")
 doc=json.loads(freeze.read_text());total=0
 for row in doc["artifacts"]:
  p=root/row["path"];need(not p.is_symlink() and p.is_file() and p.resolve().is_relative_to(root),"SOURCE_PATH_UNSAFE")
  need(p.stat().st_size==row["bytes"] and digest(p)==row["sha256"],"CURRENT_SOURCE_DRIFT:"+row["path"]);total+=row["bytes"]
 original=(root/"python/campaign.py").read_text();proposed=(candidate/"campaign.py.candidate").read_text()
 a=ast.parse(original);b=ast.parse(proposed)
 need(len(a.body)==len(b.body),"CAMPAIGN_TOPLEVEL_DRIFT")
 changed=[]
 for before,after in zip(a.body,b.body):
  if ast.dump(before)!=ast.dump(after):
   need(isinstance(before,ast.FunctionDef) and before.name=="require_telemetry_allocation_qualification" and isinstance(after,ast.FunctionDef) and after.name==before.name,"OUTSIDE_SINGLE_FUNCTION_CHANGE")
   # Original function body is byte-semantically retained after the four new statements.
   need(ast.dump(ast.Module(body=before.body,type_ignores=[]))==ast.dump(ast.Module(body=after.body[2:],type_ignores=[])),"OLD_ROUTE_CHANGED")
   changed.append(before.name)
 need(changed==["require_telemetry_allocation_qualification"],"EXACT_SINGLE_FUNCTION_REQUIRED")
 gate=(candidate/"current_native_qualification_transition.py").read_bytes()
 need(gate.count(b"\nAUTHORITY_SHA256=None\n")==1,"AUTHORITY_PIN_NOT_UNBOUND_ONCE")
 manifest=json.loads(build.read_text())
 return {"status":"DRY_RUN_PARENT_PARITY_VERIFIED_REKEY_BLOCKED","current_source_files":len(doc["artifacts"]),"current_source_bytes":total,"parent_freeze_sha256":digest(freeze),"parent_build_sha256":digest(build),"campaign_before_sha256":hashlib.sha256(original.encode()).hexdigest(),"campaign_candidate_sha256":hashlib.sha256(proposed.encode()).hexdigest(),"gate_unbound_sha256":hashlib.sha256(gate).hexdigest(),"authority_pin_insertions_permitted":1,"active_mutation":False,"freeze_executed":False,"build_executed":False,"blockers":["Actual root-qualified v3 receipt and immutable parent authority remain pending.","Existing hosted publisher changes artifact paths, verified source identity and contract provenance; current transition verifier only permits three deterministic identity/provenance fields. Exact schema5 rekey mapping must be reviewed before invoking publisher.","A fresh verify-local hosted contract/review must bind successor controller bytes; old contract cannot be silently reused.","No existing CLI directly performs the proposed three-field-only build rekey. A reviewed isolated rekey publisher or expanded exact hosted mapping is required."],"existing_routes":{"verify_local":"python3 -B python/campaign.py verify-local --hosted-native-evidence <successor-contract-relative-path> --hosted-native-evidence-sha256 <sha> --hosted-native-review <successor-review-relative-path> --hosted-native-review-sha256 <sha>","freeze":"python3 -B python/campaign.py freeze-source","hosted_build":"python3 -B python/campaign.py build --hosted-native-evidence <successor-contract-relative-path> --hosted-native-evidence-sha256 <sha> --hosted-native-review <successor-review-relative-path> --hosted-native-review-sha256 <sha>","full_python_tests":"python3 -B -m unittest discover -s python -p 'test*.py'"},"must_remain_identical":{k:manifest[k] for k in ("bootstrap_sha256","extension_sha256","launcher_sha256","package_sha256","telemetry_layer_sha256","build_toolchain","remote_trace_memory_identity","bootstrap_build_profile","extension_build_profile")} }
def main():
 p=argparse.ArgumentParser();p.add_argument("--root",type=Path,required=True);p.add_argument("--candidate",type=Path,required=True);a=p.parse_args();print(json.dumps(plan(a.root,a.candidate),indent=2,sort_keys=True))
if __name__=="__main__":main()
