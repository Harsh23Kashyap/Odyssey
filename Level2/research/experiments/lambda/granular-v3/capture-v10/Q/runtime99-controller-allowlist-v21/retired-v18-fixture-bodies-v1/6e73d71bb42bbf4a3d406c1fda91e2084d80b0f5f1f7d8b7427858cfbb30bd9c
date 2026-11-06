"""Exact controller-only reuse of separately reviewed native-v3 qualification."""
import hashlib,json,re
from pathlib import Path
REVIEW_PATH="evidence/qualification/bounded-async-chunk-commit-v1/post-phase-b-admission-audit-v1/controller-native-transition-v1/root-review.json"
# This pin binds a pre-successor authority: never a successor freeze or build.
AUTHORITY_SHA256="b10cbb863a52be6191048f1ea09a5ff2bd9b074d17fe7c74cbf9ea8a05c1f291"
AUTHORITY_PATH=REVIEW_PATH.replace("root-review.json","parent-native-authority.json")
PARENT_FREEZE_SHA256="7b316c7d04ca2a7cc6ae1fe656ec9a4176aff6c481116c3e14ab06d883482e5d"
PARENT_BUILD_SHA256="4dcfc75e032868568a72e37f04247dacb9c52db8e90602a9c08f9483e6725f17"
class TransitionError(ValueError):pass
def need(value,reason):
 if not value:raise TransitionError(reason)
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def load(root,row):
 p=Path(row["path"]);need(not p.is_absolute() and ".." not in p.parts,"UNSAFE_PATH")
 p=root/p;need(p.is_file() and not p.is_symlink() and p.resolve().is_relative_to(root),"UNSAFE_FILE")
 need(p.stat().st_size==row["bytes"] and sha(p)==row["sha256"],"PROOF_DRIFT")
 return json.loads(p.read_text())
def rows(doc):
 result={}
 for row in doc["artifacts"]:
  p=row["path"];need(p not in result,"DUPLICATE_SOURCE")
  result[p]=(row["bytes"],row["sha256"])
 return result
def verify_source_transition(parent,current,patches):
 before,after=rows(parent),rows(current)
 need(len(patches)==2 and set(patches)=={"python/campaign.py","python/current_native_qualification_transition.py"},"EXACT_CONTROLLER_PATCH_REQUIRED")
 need(set(before)|set(patches)==set(after),"SOURCE_PATHSET_DRIFT")
 for p,row in after.items():
  if p in patches:
   spec=patches[p];need(spec["before"]==before.get(p) and spec["after"]==row,"DECLARED_PATCH_DRIFT")
  else:need(before.get(p)==row,"NON_CONTROLLER_SOURCE_DRIFT:"+p)
 return True
def normalized_gate_sha256(source):
 pattern=rb"(?m)^AUTHORITY_SHA256=(?:None|\"[0-9a-f]{64}\")$"
 normalized,count=re.subn(pattern,b"AUTHORITY_SHA256=None",source)
 need(count==1,"EXACT_AUTHORITY_LITERAL_REQUIRED")
 return hashlib.sha256(normalized).hexdigest()
def bind_authority(root):
 need(AUTHORITY_SHA256 is not None,"FINAL_PARENT_AUTHORITY_NOT_BOUND")
 authority=load(root,{"path":AUTHORITY_PATH,"bytes":(root/AUTHORITY_PATH).stat().st_size,"sha256":AUTHORITY_SHA256})
 need(authority["status"]=="ROOT_APPROVED_NATIVE_V3_CONTROLLER_AUTHORITY","AUTHORITY_NOT_APPROVED")
 need(not ({"successor_freeze","successor_build","successor_freeze_sha256","successor_build_sha256"} & set(authority)),"CYCLIC_AUTHORITY_FORBIDDEN")
 for key in ("parent_freeze","parent_build"):
  row=authority[key];need(row["path"]=="evidence/source/objects/"+row["sha256"],"IMMUTABLE_PARENT_REFERENCE_REQUIRED:"+key)
 gate=root/"python/current_native_qualification_transition.py"
 need(normalized_gate_sha256(gate.read_bytes())==authority["normalized_gate_sha256"],"GATE_SOURCE_DRIFT")
 return authority
def verify(root,allocation):
 root=Path(root).resolve();authority=bind_authority(root)
 # Successor descriptor is untrusted: every authority/proof/patch identity is independently constrained.
 rp=root/REVIEW_PATH;need(rp.is_file() and not rp.is_symlink(),"SUCCESSOR_DESCRIPTOR_MISSING")
 r=json.loads(rp.read_text())
 for name in ("parent_freeze","parent_build","native_v3_qualification","native_v3_verifier_result","full_archive_closure","runtime_artifacts"):
  need(r[name]==authority[name],"AUTHORITY_BINDING_DRIFT:"+name)
 parent=load(root,r["parent_freeze"]);oldbuild=load(root,r["parent_build"])
 need(r["parent_freeze"]["sha256"]==PARENT_FREEZE_SHA256 and r["parent_build"]["sha256"]==PARENT_BUILD_SHA256,"WRONG_PARENT")
 current=load(root,r["successor_freeze"]);build=load(root,r["successor_build"])
 need(r["successor_freeze"]["path"]=="evidence/source/freeze.json" and r["successor_build"]["path"]=="evidence/build/manifest.json","NONCANONICAL_SUCCESSOR")
 patches={p:{"before":tuple(v["before"]) if v["before"] else None,"after":tuple(v["after"])} for p,v in r["controller_patches"].items()}
 need(patches["python/campaign.py"]=={"before":tuple(authority["campaign_patch"]["before"]),"after":tuple(authority["campaign_patch"]["after"])},"CAMPAIGN_PATCH_DRIFT")
 gate=root/"python/current_native_qualification_transition.py"
 need(patches["python/current_native_qualification_transition.py"]=={"before":None,"after":(gate.stat().st_size,sha(gate))},"GATE_PATCH_DRIFT")
 verify_source_transition(parent,current,patches)
 for p,row in rows(current).items():
  f=root/p;need(f.is_file() and not f.is_symlink() and f.stat().st_size==row[0] and sha(f)==row[1],"LIVE_SOURCE_DRIFT:"+p)
 # All build differences require exact before/after values; no field-name wildcards.
 changes={"source_freeze_sha256":r["successor_freeze"]["sha256"],
          "previous_build_manifest_sha256":r["parent_build"]["sha256"],
          "controller_transition":{"authority_sha256":AUTHORITY_SHA256,"parent_build_sha256":r["parent_build"]["sha256"]}}
 need(set(build)==set(oldbuild)|set(changes),"BUILD_PATHSET_DRIFT")
 for k,v in build.items():
  need(v==(changes[k] if k in changes else oldbuild[k]),"RUNTIME_BUILD_DRIFT:"+k)
 native=load(root,r["native_v3_qualification"]);result=load(root,r["native_v3_verifier_result"])
 need(result["status"]=="READY_FOR_INDEPENDENT_REVIEW_NOT_ADMISSION" and not result.get("pending_categories"),"NATIVE_VERIFIER_NOT_COMPLETE")
 need(len(result["category_results"])==8 and all(x["status"].startswith("SEMANTICS") for x in result["category_results"].values()),"EIGHT_CATEGORIES_REQUIRED")
 archive=load(root,r["full_archive_closure"])
 need(archive["status"]=="ALL_EIGHT_RAW_ARCHIVES_FULL_S3_READBACK_VERIFIED" and len(archive["artifacts"])==8 and archive["artifact_count"]==8 and archive["successful_run_id"]==42106583159 and archive["lambda_invoked"] is False and archive["campaign_admission"] is False,"FULL_ARCHIVE_CLOSURE_REQUIRED")
 need(native["status"]=="ROOT_REVIEWED_NATIVE_V3_QUALIFIED" and native["source_freeze_sha256"]==r["parent_freeze"]["sha256"] and native["build_manifest_sha256"]==r["parent_build"]["sha256"],"NATIVE_PARENT_MISMATCH")
 need(native["verifier_result_sha256"]==r["native_v3_verifier_result"]["sha256"] and native["full_archive_closure_sha256"]==r["full_archive_closure"]["sha256"],"NATIVE_PROOF_BINDING")
 need(native["contract_id"]==allocation["contract_id"] and set(allocation["requested_scope"])<=set(native["covered_scope"]),"SCOPE_NOT_PROVEN")
 for field in ("package_sha256","telemetry_layer_sha256","bootstrap_sha256","extension_sha256","launcher_sha256","remote_trace_memory_identity","build_toolchain"):
  need(build[field]==oldbuild[field] and native["parent_build_identities"][field]==oldbuild[field],"NATIVE_BINARY_IDENTITY:"+field)
 fields={"worker_package":"package_sha256","telemetry_layer":"telemetry_layer_sha256","worker":"bootstrap_sha256","helper":"extension_sha256","launcher":"launcher_sha256"}
 for name,row in r["runtime_artifacts"].items():
  need(name in fields and row["sha256"]==build[fields[name]],"RUNTIME_BUILD_HASH_MISMATCH")
  f=root/row["path"];need(f.is_file() and not f.is_symlink() and f.stat().st_size==row["bytes"] and sha(f)==row["sha256"],"RUNTIME_ARTIFACT_DRIFT:"+name)
 need(set(r["runtime_artifacts"])=={"worker_package","telemetry_layer","worker","helper","launcher"},"FIVE_RUNTIME_ARTIFACTS_REQUIRED")
 return {"status":"QUALIFIED_NATIVE_V3_CONTROLLER_ONLY_TRANSITION","campaign_admission":False,"deployment_authorized":False}
