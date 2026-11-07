from __future__ import annotations
import ast, hashlib, json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[3]
HERE=ROOT/"Q/runtime99-v8-controller-transition-v1/source-contract"
STAGE=HERE/"staged"
CONTROLLER_PARENT={
 "source_freeze_ref":{"path":"evidence/source/freeze.json","bytes":15145652,"sha256":"c0c072092a217efc6bf4edbcf8cbc90fcc6d0f4d18358edf190321114ae66e4c"},
 "build_manifest_ref":{"path":"evidence/build/manifest.json","bytes":12278,"sha256":"38aa24566e350c42ff88837f3419070cc0ab6c65f3adaf0ad7af179b8534ed0a"},
}
CONTROLLER_SNAPSHOTS={
 "source_freeze_ref":{"path":"Q/current-output-role-pretransition-source-bytes-v1/evidence/source/freeze.json","bytes":15145652,"sha256":"c0c072092a217efc6bf4edbcf8cbc90fcc6d0f4d18358edf190321114ae66e4c"},
 "build_manifest_ref":{"path":"Q/current-output-role-pretransition-source-bytes-v1/evidence/build/manifest.json","bytes":12278,"sha256":"38aa24566e350c42ff88837f3419070cc0ab6c65f3adaf0ad7af179b8534ed0a"},
}
RUNTIME_PARENT={
 "source_freeze_sha256":"99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084",
 "build_manifest_sha256":"2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b",
 "deployment_index_sha256":"ee0745761bfaf68125cf4051736e0e11ea2b5455d81b5fc21cee3af650ef7fee",
 "worker_package_sha256":"abb21034d154c6129e7dd73bfd63cc4e29f4f91759c0ac7245ac3daa375d1aad",
 "telemetry_layer_sha256":"eba0ae73fd2ec7a82d466fab5e705ae3e3a6ec94d5fdda2e679349fffe00224a",
 "function_prefix":"harsh-lambda-granular-v3-r10-g99a0fdc081f4-2731cf75",
}
V8_CANDIDATE="Q/t7-w-output-role-operator-map-integration-v8/source-candidate-v1.json"
V8_REVIEW="Q/t7-w-output-role-operator-map-integration-v8/root-independent-review-v1.json"
V23_BRIDGE=ROOT/"Q/runtime99-controller-allowlist-v23/candidate-v1/staged/python/runtime99_controller_bridge.py"
V23_MANIFEST="Q/runtime99-controller-allowlist-v23/candidate-v1/staged-manifest-v23.json"
V23_PREFLIGHT="Q/runtime99-controller-allowlist-v23/candidate-v1/preflight-metadata-v1.json"

def sha(b): return hashlib.sha256(b).hexdigest()
def ref(rel):
 b=(ROOT/rel).read_bytes();return {"path":rel,"bytes":len(b),"sha256":sha(b)}
def getset(path,name):
 for n in ast.parse(path.read_text()).body:
  if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id==name for t in n.targets):
   v=n.value
   if isinstance(v,ast.Call) and isinstance(v.func,ast.Name) and v.func.id=="frozenset":v=v.args[0]
   return set(ast.literal_eval(v))
 raise ValueError("SET_NOT_FOUND:"+name)
def main():
 current_freeze_raw=(ROOT/CONTROLLER_PARENT["source_freeze_ref"]["path"]).read_bytes()
 current_build_raw=(ROOT/CONTROLLER_PARENT["build_manifest_ref"]["path"]).read_bytes()
 if len(current_freeze_raw)!=CONTROLLER_PARENT["source_freeze_ref"]["bytes"] or sha(current_freeze_raw)!=CONTROLLER_PARENT["source_freeze_ref"]["sha256"]:raise ValueError("CURRENT_C0C_FREEZE_CHANGED")
 if len(current_build_raw)!=CONTROLLER_PARENT["build_manifest_ref"]["bytes"] or sha(current_build_raw)!=CONTROLLER_PARENT["build_manifest_ref"]["sha256"]:raise ValueError("CURRENT_38AA_BUILD_CHANGED")
 cf=json.loads(current_freeze_raw); current_rows={r["path"]:{"bytes":r["bytes"],"sha256":r["sha256"]} for r in cf["artifacts"]}
 if json.loads(current_build_raw).get("source_freeze_sha256")!=CONTROLLER_PARENT["source_freeze_ref"]["sha256"]:raise ValueError("CURRENT_BUILD_SOURCE_BINDING")
 native_path=ROOT/"evidence/source/objects"/RUNTIME_PARENT["source_freeze_sha256"]
 nf=json.loads(native_path.read_bytes()); native_rows={r["path"]:{"bytes":r["bytes"],"sha256":r["sha256"]} for r in nf["artifacts"]}
 v8=json.loads((ROOT/V8_CANDIDATE).read_bytes()); v8_review=json.loads((ROOT/V8_REVIEW).read_bytes())
 if v8_review.get("manifest")!=ref(V8_CANDIDATE):raise ValueError("V8_REVIEW_BINDING")
 v8_paths={r["path"] for r in v8["files"]}; v23_paths=getset(V23_BRIDGE,"ALLOWED_CONTROLLER_PATCHES")
 allowed=v8_paths|v23_paths
 if len(v8_paths)!=14 or len(v23_paths)!=12 or len(allowed)!=25:raise ValueError("ALLOWLIST_COUNTS")
 files=[]; source_patch_map={}; preimage_delta=[]
 for path in sorted(allowed):
  live=ROOT/path; staged=STAGE/path
  if live.is_symlink() or staged.is_symlink() or not staged.is_file():raise ValueError("SOURCE_PATH_TYPE:"+path)
  c=current_rows.get(path); n=native_rows.get(path)
  if c is None:
   if live.exists():raise ValueError("NEW_CURRENT_PATH_EXISTS:"+path)
   current=None
  else:
   live_raw=live.read_bytes()
   if len(live_raw)!=c["bytes"] or sha(live_raw)!=c["sha256"]:raise ValueError("CURRENT_SOURCE_DRIFT:"+path)
   current={**c,"mode":live.stat().st_mode&0o777}
  staged_raw=staged.read_bytes(); after={"bytes":len(staged_raw),"sha256":sha(staged_raw),"mode":staged.stat().st_mode&0o777}
  files.append({"path":path,"parent_runtime_before":n,"current_controller_before":current,"after":after,"v8_overlay":path in v8_paths})
  native_after={"bytes":after["bytes"],"sha256":after["sha256"]}
  if n!=native_after:source_patch_map[path]={"before":n,"after":native_after}
  current_id=None if current is None else {"bytes":current["bytes"],"sha256":current["sha256"]}
  if current_id!=native_after:preimage_delta.append(path)
 if set(source_patch_map)!=allowed:raise ValueError("CUMULATIVE_99_DELTA_NOT_25")
 out={"schema":"runtime99-v8-controller-source-contract-v1","status":"CUMULATIVE_25_PARENT99_SOURCE_SCOPE_STAGED_NOT_INSTALLED",
  "controller_source_parent":CONTROLLER_PARENT,"immutable_controller_source_parent_snapshots":CONTROLLER_SNAPSHOTS,
  "parent_runtime":RUNTIME_PARENT,"v8_candidate_ref":ref(V8_CANDIDATE),"v8_root_review_ref":ref(V8_REVIEW),
  "v23_stage_manifest_ref":ref(V23_MANIFEST),"v23_preflight_metadata_ref":ref(V23_PREFLIGHT),
  "allowed_source_paths":sorted(allowed),"source_patch_paths":sorted(source_patch_map),
  "source_patch_map":source_patch_map,"controller_preimage_delta_paths":sorted(preimage_delta),"files":files,
  "campaign_admission":False,"deployment_authorized":False,"native_requalification_claimed":False,"canonical_changed":False}
 contract_path="Q/runtime99-v8-controller-transition-v1/source-contract/source-contract-v1.json"
 (ROOT/contract_path).write_text(json.dumps(out,sort_keys=True,indent=2)+"\n")
 manifest={"schema":"runtime99-v8-composite-source-staged-manifest-v1","status":"RUNTIME99_V8_COMPOSITE_SOURCE_CANDIDATE_PENDING_REVIEW",
  "parent_freeze_sha256":RUNTIME_PARENT["source_freeze_sha256"],"parent_build_sha256":RUNTIME_PARENT["build_manifest_sha256"],
  "controller_source_parent":CONTROLLER_PARENT,"immutable_controller_source_parent_snapshots":CONTROLLER_SNAPSHOTS,
  "files":[],"allowed_source_paths":sorted(allowed),"source_patch_paths":sorted(source_patch_map),"source_patch_map":source_patch_map,
  "campaign_admission":False,"deployment_authorized":False,"native_requalification_claimed":False}
 for row in files:
  before=row["parent_runtime_before"]; current=row["current_controller_before"]; after=row["after"]
  manifest["files"].append({"path":row["path"],"candidate_new_file":before is None,
   "parent_source_bytes":None if before is None else before["bytes"],"parent_source_sha256":None if before is None else before["sha256"],
   "current_controller_source":None if current is None else {"bytes":current["bytes"],"sha256":current["sha256"]},
   "staged_bytes":after["bytes"],"staged_sha256":after["sha256"],"staged_mode":after["mode"]})
 (HERE/"staged-manifest-v1.json").write_text(json.dumps(manifest,sort_keys=True,indent=2)+"\n")
 print(json.dumps({"status":"SOURCE_CONTRACT_REFRESHED","source_paths":len(files),"cumulative_delta":len(source_patch_map),
  "controller_preimage_delta":len(preimage_delta),"contract_path":contract_path},sort_keys=True))
if __name__=="__main__":main()
