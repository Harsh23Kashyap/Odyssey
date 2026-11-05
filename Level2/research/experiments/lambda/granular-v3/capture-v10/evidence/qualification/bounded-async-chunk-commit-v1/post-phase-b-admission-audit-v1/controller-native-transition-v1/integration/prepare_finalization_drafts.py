"""Derive unapproved finalization drafts only. Never signs, pins, publishes or admits."""
import argparse,hashlib,importlib.util,json,subprocess,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
PARENT_FREEZE="7b316c7d04ca2a7cc6ae1fe656ec9a4176aff6c481116c3e14ab06d883482e5d"
PARENT_BUILD="4dcfc75e032868568a72e37f04247dacb9c52db8e90602a9c08f9483e6725f17"
def need(v,msg):
 if not v:raise ValueError(msg)
def sha(p):
 h=hashlib.sha256()
 with p.open("rb") as f:
  for chunk in iter(lambda:f.read(1048576),b""):h.update(chunk)
 return h.hexdigest()
def ref(root,path):
 p=Path(path);need(not p.is_absolute() and ".." not in p.parts,"UNSAFE_PATH")
 f=root/p;need(f.is_file() and not f.is_symlink() and f.resolve().is_relative_to(root),"UNSAFE_FILE")
 return {"path":p.as_posix(),"bytes":f.stat().st_size,"sha256":sha(f)}
def doc(root,path):return json.loads((root/path).read_text())
def cas_ref(row):
 return dict(row,path="evidence/source/objects/"+row["sha256"])
def compare_result(rerun,saved,candidate_ref,validator_ref):
 need(saved.get("candidate_ref")==candidate_ref,"SAVED_CANDIDATE_REFERENCE_DRIFT")
 need(saved.get("validator_ref")==validator_ref,"SAVED_VALIDATOR_REFERENCE_DRIFT")
 need(rerun.get("candidate_ref")==candidate_ref and rerun.get("validator_ref")==validator_ref,"RERUN_PROOF_REFERENCES_REQUIRED")
 need(rerun==saved,"SAVED_VERIFIER_CORE_DIFFERS_FROM_RERUN")
def prepare(root,args):
 root=root.resolve();freeze=ref(root,"evidence/source/freeze.json");buildref=ref(root,"evidence/build/manifest.json")
 need(freeze["sha256"]==PARENT_FREEZE and buildref["sha256"]==PARENT_BUILD,"PARENT_DRIFT")
 # Immutable parent capture is planned, never silently canonical-aliased or overwritten.
 cas=[]
 for row in (freeze,buildref):
  target=root/cas_ref(row)["path"]
  if target.exists():need(target.is_file() and not target.is_symlink() and sha(target)==row["sha256"] and target.stat().st_size==row["bytes"],"CAS_COLLISION")
  cas.append({"source":row,"destination":cas_ref(row),"write_semantics":"O_EXCL/atomic_create exact bytes only; existing equal permitted, differing refuse","created_by_this_dry_run":False})
 vr=ref(root,args.verifier);candidate=ref(root,args.candidate);saved=ref(root,args.result)
 # Actual verifier is executed, not replaced by a status assertion.
 completed=subprocess.run([sys.executable,"-B",str(root/args.verifier),str(root/args.candidate)],cwd=root,capture_output=True,timeout=600)
 need(completed.returncode==0,"ACTUAL_V3_RERUN_NOT_READY")
 rerun=json.loads(completed.stdout);result=doc(root,args.result)
 compare_result(rerun,result,candidate,vr)
 need(result["status"]=="READY_FOR_INDEPENDENT_REVIEW_NOT_ADMISSION" and len(result["category_results"])==8 and all(v["status"].startswith("SEMANTICS") for v in result["category_results"].values()),"EIGHT_READY_CATEGORIES_REQUIRED")
 references={key:ref(root,getattr(args,key)) for key in ("closure","ownership","source_control_proof","auditor")}
 closure=doc(root,args.closure);need(closure["status"]=="ALL_EIGHT_RAW_ARCHIVES_FULL_S3_READBACK_VERIFIED" and closure["artifact_count"]==8 and len(closure["artifacts"])==8 and closure["successful_run_id"]==42106583159,"RAW_CLOSURE_REQUIRED")
 ownership=doc(root,args.ownership);need(ownership["status"]=="BOUNDED_CURRENT_SOURCE_REVIEW_NOT_ADMISSION" and ownership["source_freeze_sha256"]==PARENT_FREEZE and ownership["build_manifest_sha256"]==PARENT_BUILD and len(ownership["six_requested_scopes"])==6,"CURRENT_OWNERSHIP_REQUIRED")
 allocation=doc(root,"config/telemetry-allocation-contract-v2.json");build=doc(root,"evidence/build/manifest.json")
 contract=doc(root,"evidence/qualification/bounded-async-chunk-commit-v1/post-phase-b-admission-audit-v1/actual-adoption-contracts-v1/build-contract-v3.json")
 roles={"worker":"bootstrap","helper":"telemetry-extension","launcher":"static-telemetry-launcher"}
 runtime={name:ref(root,contract["staged_elfs"][role]["path"]) for name,role in roles.items()}
 runtime["worker_package"]=ref(root,build["worker_package_path"]);runtime["telemetry_layer"]=ref(root,build["telemetry_layer_path"])
 fields={"worker":"bootstrap_sha256","helper":"extension_sha256","launcher":"launcher_sha256","worker_package":"package_sha256","telemetry_layer":"telemetry_layer_sha256"}
 for name,row in runtime.items():need(row["sha256"]==build[fields[name]],"RUNTIME_IDENTITY:"+name)
 fields_tuple=("package_sha256","telemetry_layer_sha256","bootstrap_sha256","extension_sha256","launcher_sha256","remote_trace_memory_identity","build_toolchain")
 native={"schema":"current-native-v3-root-qualification-receipt-v1","status":"DRAFT_NOT_APPROVED","intended_approved_status":"ROOT_REVIEWED_NATIVE_V3_QUALIFIED","contract_id":allocation["contract_id"],"covered_scope":allocation["requested_scope"],"source_freeze_sha256":PARENT_FREEZE,"build_manifest_sha256":PARENT_BUILD,"native_v3_verifier":vr,"native_v3_candidate":candidate,"native_v3_verifier_result":saved,"verifier_result_sha256":saved["sha256"],"full_archive_closure":references["closure"],"full_archive_closure_sha256":references["closure"]["sha256"],"source_control_archive_proof":references["source_control_proof"],"remote_auditor":references["auditor"],"ownership_review":references["ownership"],"ownership_limitations":ownership["gaps_and_limits"],"memory_accounting":ownership["accounting"],"parent_build_identities":{k:build[k] for k in fields_tuple},"remote_trace_memory_identity":build["remote_trace_memory_identity"],"architecture":"x86_64","runtime_artifacts":runtime,"campaign_admission":False,"deployment_authorized":False,"lambda_invoked":False}
 candidate_dir=HERE.parent
 spec=importlib.util.spec_from_file_location("unbound_gate",candidate_dir/"current_native_qualification_transition.py");gate=importlib.util.module_from_spec(spec);spec.loader.exec_module(gate)
 source=(candidate_dir/"current_native_qualification_transition.py").read_bytes()
 campaign_before=ref(root,"python/campaign.py");campaign_after=ref(root,(candidate_dir/"campaign.py.candidate").relative_to(root))
 authority={"schema":"current-native-v3-controller-authority-v1","status":"DRAFT_NOT_APPROVED","intended_approved_status":"ROOT_APPROVED_NATIVE_V3_CONTROLLER_AUTHORITY","parent_freeze":cas_ref(freeze),"parent_build":cas_ref(buildref),"native_v3_qualification":{"path":"FINAL_IMMUTABLE_NATIVE_RECEIPT_REQUIRED","bytes":None,"sha256":None},"native_v3_verifier_result":saved,"full_archive_closure":references["closure"],"runtime_artifacts":runtime,"normalized_gate_sha256":gate.normalized_gate_sha256(source),"campaign_patch":{"before":[campaign_before["bytes"],campaign_before["sha256"]],"after":[campaign_after["bytes"],campaign_after["sha256"]]},"issuance_pending":True}
 need(not ({"successor_freeze","successor_build"} & set(authority)),"AUTHORITY_CYCLE")
 return {"status":"FINALIZATION_DRAFT_ONLY_NOT_APPROVED","actual_verifier_rerun_equal":True,"native_receipt_draft":native,"parent_authority_draft":authority,"parent_cas_preservation_plan":cas,"authority_pin_inserted":False,"canonical_receipt_written":False}
def main():
 p=argparse.ArgumentParser();p.add_argument("--root",type=Path,required=True)
 for key in ("verifier","candidate","result","closure","ownership","source-control-proof","auditor"):p.add_argument("--"+key,required=True)
 a=p.parse_args();print(json.dumps(prepare(a.root,a),indent=2,sort_keys=True))
if __name__=="__main__":main()
