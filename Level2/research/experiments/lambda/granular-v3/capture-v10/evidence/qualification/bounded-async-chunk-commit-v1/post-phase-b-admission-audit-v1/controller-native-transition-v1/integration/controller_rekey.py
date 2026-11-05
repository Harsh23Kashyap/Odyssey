"""Explicit controller-only rekey planner; returns bytes, never publishes canonical files."""
import copy,hashlib,json,importlib.util
from pathlib import Path
FIELDS=("source_freeze_sha256","previous_build_manifest_sha256","controller_transition")
def encoded(value):return (json.dumps(value,indent=2,sort_keys=True)+"\n").encode()
def sha(data):return hashlib.sha256(data).hexdigest()
def derive_build(parent,parent_bytes,parent_freeze_sha,successor_freeze_sha,authority_sha):
 if parent.get("schema_version")!=5:raise ValueError("PARENT_SCHEMA5_REQUIRED")
 if parent.get("source_freeze_sha256")!=parent_freeze_sha:raise ValueError("PARENT_FREEZE_MISMATCH")
 for digest in (parent_freeze_sha,successor_freeze_sha,authority_sha):
  if len(digest)!=64 or any(c not in "0123456789abcdef" for c in digest):raise ValueError("SHA256_REQUIRED")
 if successor_freeze_sha==parent_freeze_sha:raise ValueError("SUCCESSOR_MUST_CHANGE_CONTROLLER")
 result=copy.deepcopy(parent)
 result.update(source_freeze_sha256=successor_freeze_sha,previous_build_manifest_sha256=sha(parent_bytes),
               controller_transition={"authority_sha256":authority_sha,"parent_build_sha256":sha(parent_bytes)})
 for k in set(parent)|set(result):
  if k not in FIELDS and parent.get(k)!=result.get(k):raise ValueError("NON_CONTROLLER_BUILD_CHANGE")
 raw=encoded(result)
 provenance={"status":"CONTROLLER_ONLY_REKEY_PLANNED_NOT_PUBLISHED","parent_build_sha256":sha(parent_bytes),
  "successor_build_sha256":sha(raw),"native_parent_source_freeze_sha256":parent_freeze_sha,
  "native_parent_verified_source_identity_sha256":parent["verified_source_identity_sha256"],
  "successor_controller_source_freeze_sha256":successor_freeze_sha,"authority_sha256":authority_sha,
  "verified_source_identity_scope":"Original native build verification provenance; not a claim of native compilation against successor Python.",
  "unchanged_build_fields":sorted(set(parent)-set(FIELDS)),
  "native_recompiled":False,"packages_recompressed":False,"canonical_files_written":False,
  "build_gate_written":False,"memory_gate_written":False,"deployment_authorized":False,"campaign_admission":False}
 return raw,provenance
def prepare(root,gate_path):
 root=Path(root).resolve()
 spec=importlib.util.spec_from_file_location("reviewed_transition",gate_path);gate=importlib.util.module_from_spec(spec);spec.loader.exec_module(gate)
 authority=gate.bind_authority(root)
 parent=gate.load(root,authority["parent_freeze"]);old=gate.load(root,authority["parent_build"])
 gate.need(authority["parent_freeze"]["sha256"]==gate.PARENT_FREEZE_SHA256 and authority["parent_build"]["sha256"]==gate.PARENT_BUILD_SHA256,"WRONG_PARENT")
 freeze=root/"evidence/source/freeze.json";current=json.loads(freeze.read_text())
 cp=root/"python/campaign.py";gp=root/"python/current_native_qualification_transition.py"
 patches={"python/campaign.py":{"before":tuple(authority["campaign_patch"]["before"]),"after":tuple(authority["campaign_patch"]["after"])},"python/current_native_qualification_transition.py":{"before":None,"after":(gp.stat().st_size,gate.sha(gp))}}
 gate.need((cp.stat().st_size,gate.sha(cp))==patches["python/campaign.py"]["after"],"CAMPAIGN_PATCH_DRIFT")
 gate.verify_source_transition(parent,current,patches)
 for path,row in gate.rows(current).items():
  f=root/path;gate.need(f.is_file() and not f.is_symlink() and f.resolve().is_relative_to(root) and f.stat().st_size==row[0] and gate.sha(f)==row[1],"LIVE_SOURCE_DRIFT")
 # Existing native/proof/runtime authority must remain byte-identical; full semantic gate verification remains mandatory after isolated staging.
 for key in ("native_v3_qualification","native_v3_verifier_result","full_archive_closure"):gate.load(root,authority[key])
 for row in authority["runtime_artifacts"].values():
  f=root/row["path"];gate.need(f.is_file() and not f.is_symlink() and f.resolve().is_relative_to(root) and f.stat().st_size==row["bytes"] and gate.sha(f)==row["sha256"],"RUNTIME_ARTIFACT_DRIFT")
 raw=(root/authority["parent_build"]["path"]).read_bytes()
 return derive_build(old,raw,authority["parent_freeze"]["sha256"],gate.sha(freeze),gate.AUTHORITY_SHA256)
if __name__=="__main__":
 import argparse
 p=argparse.ArgumentParser();p.add_argument("--root",type=Path,required=True);p.add_argument("--gate",type=Path,required=True);a=p.parse_args()
 build,receipt=prepare(a.root,a.gate)
 print(json.dumps({"status":"DRY_RUN_ONLY_NO_PUBLICATION","provenance":receipt,"proposed_manifest":json.loads(build),"remaining":"Stage isolated successor descriptor then require full gate.verify success and fresh Python tests before separately reviewed canonical build gate issuance."},indent=2))
