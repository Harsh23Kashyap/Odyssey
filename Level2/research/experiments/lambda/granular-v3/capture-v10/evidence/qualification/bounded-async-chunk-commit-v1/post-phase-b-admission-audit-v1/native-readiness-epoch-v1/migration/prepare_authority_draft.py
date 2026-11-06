"""Prepare pre-successor authority DRAFT from immutable evidence and staged exact controller bytes."""
import argparse,hashlib,importlib.util,json
from pathlib import Path
HERE=Path(__file__).resolve().parent
def need(v,msg):
 if not v:raise ValueError(msg)
def digest(raw):return hashlib.sha256(raw).hexdigest()
def encode(d):return (json.dumps(d,indent=2,sort_keys=True)+"\n").encode()
def module(path,name):
 spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
def ref(root,path):
 p=path if path.is_absolute() else root/path
 need(p.is_file() and not p.is_symlink() and p.resolve().is_relative_to(root),"UNSAFE_REF")
 raw=p.read_bytes();return {"path":str(p.relative_to(root)),"bytes":len(raw),"sha256":digest(raw)}
def patch_tables(parent,active,staged,normalized_gate):
 paths={"python/readiness_budget_epoch_policy.py","python/readiness_budget_epoch_admission.py","python/current_native_qualification_transition.py"}
 need(set(staged)==paths,"EXACT_THREE_STAGED_PATHS")
 after={p:({"bytes":len(raw)+62,"normalized_sha256":normalized_gate} if p=="python/current_native_qualification_transition.py" else {"bytes":len(raw),"sha256":digest(raw)}) for p,raw in staged.items()}
 delta={p:{"before":active.get(p),"after":after[p]} for p in sorted(paths)}
 cumulative={p:{"before":parent.get(p),"after":after[p]} for p in sorted(paths)}
 need(parent.get("python/campaign.py")!=active.get("python/campaign.py"),"EXPECTED_PRIOR_CAMPAIGN_TRANSITION")
 cumulative["python/campaign.py"]={"before":parent["python/campaign.py"],"after":active["python/campaign.py"]}
 need(set(cumulative)==paths|{"python/campaign.py"},"CUMULATIVE_FOUR_PATHS")
 return delta,cumulative
def prepare(root,stage):
 root=root.resolve();stage=stage.resolve()
 migration=module(HERE/"migrate_exact_controller.py","migration_plan")
 stage_sha=migration.validate_staged(root,stage)
 manifest=json.loads((stage/"patch-manifest.json").read_text());need(manifest["authority_sha256"] is None,"STAGE_MUST_BE_UNBOUND")
 staged={row["path"]:(root/row["staged_path"]).read_bytes() for row in manifest["files"]}
 gate_path=stage/"python/current_native_qualification_transition.py";gate=module(gate_path,"draft_native_epoch_gate")
 gate_raw=staged["python/current_native_qualification_transition.py"]
 need(gate_raw.splitlines().count(b"AUTHORITY_SHA256=None")==1,"ONE_UNBOUND_LITERAL")
 normalized=gate.normalized_gate_sha256(gate_raw)
 old=gate.load_old_gate(root)
 old_authority_ref=ref(root,Path(old.AUTHORITY_PATH));need(old_authority_ref["sha256"]==old.AUTHORITY_SHA256,"OLD_AUTHORITY_PIN")
 old_authority=gate.read_json(root,old_authority_ref,2*gate.MIB)
 old_review_ref=ref(root,Path(old.REVIEW_PATH))
 active_freeze_ref=ref(root,Path("evidence/source/objects")/gate.ACTIVE_FREEZE_SHA256)
 active_build_ref=ref(root,Path("evidence/source/objects")/gate.ACTIVE_BUILD_SHA256)
 need(active_freeze_ref["sha256"]==gate.ACTIVE_FREEZE_SHA256 and active_build_ref["sha256"]==gate.ACTIVE_BUILD_SHA256,"ACTIVE_CAS")
 active_freeze=gate.read_json(root,active_freeze_ref,32*gate.MIB);active_build=gate.read_json(root,active_build_ref,2*gate.MIB)
 parent_freeze=gate.read_json(root,old_authority["parent_freeze"],32*gate.MIB)
 parent_map=gate.source_rows(parent_freeze);active_map=gate.source_rows(active_freeze)
 contract_ref=ref(root,Path("python/readiness_budget_epoch_contract.json"));approval_ref=ref(root,Path("python/readiness_budget_epoch_approval.json"))
 contract=gate.read_json(root,contract_ref,2*gate.MIB)
 index_path=Path("evidence/deployment/generations")/gate.ACTIVE_FREEZE_SHA256/gate.ACTIVE_BUILD_SHA256/"index.json"
 index_ref=ref(root,index_path);need(index_ref["sha256"]==gate.ACTIVE_INDEX_SHA256,"ACTIVE_INDEX_PIN")
 index=gate.read_json(root,index_ref,2*gate.MIB);generation=index["generation"]
 gate.validate_deployment(root,index_ref,generation)
 rows=[r for r in index["functions"] if r["memory_mb"]==10240];need(len(rows)==1,"ONE_10G_ROW")
 deployment={k:rows[0][k] for k in ("function_name","version","package_sha256","memory_mb","source_freeze_sha256","build_manifest_sha256")}
 delta,cumulative=patch_tables(parent_map,active_map,staged,normalized)
 authority={"schema":"native-qualified-readiness-epoch-authority-v1","status":"DRAFT_NOT_APPROVED","normalized_gate_sha256":normalized,
 "parent_native_authority":old_authority_ref,"parent_transition_review":old_review_ref,"qualified_parent_source_map_sha256":gate.source_map_sha256(parent_map),"active_source_map_sha256":gate.source_map_sha256(active_map),
 "active_freeze":active_freeze_ref,"active_build":active_build_ref,"active_index":index_ref,"active_generation":generation,"deployment_identity":deployment,
 "original_budget_contract":contract_ref,"original_budget_approval":approval_ref,"approved_scope":contract["scope"],
 "readiness_epoch_controller_patches":delta,"cumulative_controller_patches":cumulative}
 allocation=json.loads((root/"config/telemetry-allocation-contract-v2.json").read_text())
 native=gate.read_json(root,old_authority["native_v3_qualification"],2*gate.MIB);result=gate.read_json(root,old_authority["native_v3_verifier_result"],8*gate.MIB);archive=gate.read_json(root,old_authority["full_archive_closure"],8*gate.MIB)
 # Reuse actual parent-chain verifier; no fake successor, no authority issuance.
 gate.verify_immutable_parent_chain(root,authority,active_freeze_ref,active_build_ref,native,result,archive,allocation)
 need(migration.validate_staged(root,stage)==stage_sha,"STAGE_CHANGED_DURING_DRAFT")
 provenance={"status":"PRE_SUCCESSOR_AUTHORITY_DRAFT_NOT_ISSUED","intended_authority_status":"ROOT_APPROVED_NATIVE_READINESS_EPOCH_AUTHORITY","staged_manifest_sha256":stage_sha,"staged_manifest":ref(root,stage/"patch-manifest.json"),
 "raw_input_refs":[old_authority_ref,old_review_ref,old_authority["parent_freeze"],old_authority["parent_build"],active_freeze_ref,active_build_ref,index_ref,contract_ref,approval_ref,old_authority["native_v3_qualification"],old_authority["native_v3_verifier_result"],old_authority["full_archive_closure"],ref(root,root/gate.OLD_GATE_PATH)],
 "qualified_parent_source_map_sha256":authority["qualified_parent_source_map_sha256"],"active_source_map_sha256":authority["active_source_map_sha256"],"unbound_gate_bytes":len(gate_raw),"final_pinned_gate_bytes":len(gate_raw)+62,"pin_literal_delta_bytes":62,"authority_issued":False,"gate_pin_inserted":False,"successor_identity_created":False,"active_source_changed":False}
 need(not ({"successor_freeze","successor_build","successor_freeze_sha256","successor_build_sha256"}&set(authority)),"AUTHORITY_CYCLE")
 return authority,provenance
def main():
 p=argparse.ArgumentParser();p.add_argument("--root",type=Path,required=True);p.add_argument("--stage",type=Path,required=True);p.add_argument("--output",type=Path,required=True);a=p.parse_args()
 out=a.output.resolve();need(out.is_relative_to(HERE) and not out.exists(),"UNIQUE_MIGRATION_DRAFT_OUTPUT")
 authority,provenance=prepare(a.root,a.stage);out.mkdir(parents=True)
 (out/"authority-draft.json").write_bytes(encode(authority));(out/"derivation.json").write_bytes(encode(provenance))
 print(json.dumps({"status":"DRAFT_NOT_APPROVED","output":str(out),"authority_draft_sha256":digest(encode(authority)),"provenance_sha256":digest(encode(provenance))}))
if __name__=="__main__":main()
