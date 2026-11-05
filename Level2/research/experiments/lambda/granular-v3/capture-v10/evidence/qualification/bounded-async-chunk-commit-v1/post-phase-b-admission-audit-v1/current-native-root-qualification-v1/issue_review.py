import json,hashlib,importlib.util,datetime,copy
from pathlib import Path
root=Path.cwd();base=Path("evidence/qualification/bounded-async-chunk-commit-v1/post-phase-b-admission-audit-v1")
draftpath=Path("evidence/actions/b694db43632d4f4ab950fa0c1ae32ca9/command.stdout.log")
draft=json.loads(draftpath.read_text())
assert draft["status"]=="FINALIZATION_DRAFT_ONLY_NOT_APPROVED" and draft["actual_verifier_rerun_equal"] is True
native=copy.deepcopy(draft["native_receipt_draft"]);authority=copy.deepcopy(draft["parent_authority_draft"])
def sha(p):
 h=hashlib.sha256()
 with p.open("rb") as f:
  for b in iter(lambda:f.read(1024**2),b""):h.update(b)
 return h.hexdigest()
def checked(row):
 p=Path(row["path"]);assert not p.is_absolute() and ".." not in p.parts
 p=root/p;assert p.is_file() and not p.is_symlink() and p.resolve().is_relative_to(root)
 assert p.stat().st_size==row["bytes"] and sha(p)==row["sha256"]
 return json.loads(p.read_text()) if p.suffix in (".json",) else None
assert sha(Path("evidence/source/freeze.json"))==native["source_freeze_sha256"]
assert sha(Path("evidence/build/manifest.json"))==native["build_manifest_sha256"]
for key in ("native_v3_verifier","native_v3_candidate","native_v3_verifier_result","full_archive_closure","source_control_archive_proof","remote_auditor","ownership_review"):checked(native[key])
for row in authority["runtime_artifacts"].values():checked(row)
for key in ("parent_freeze","parent_build"):checked(authority[key])
result=checked(native["native_v3_verifier_result"])
assert result["status"]=="READY_FOR_INDEPENDENT_REVIEW_NOT_ADMISSION" and result["pending_reasons"]==[]
assert len(result["category_results"])==8 and all(x["status"].startswith("SEMANTICS") for x in result["category_results"].values())
ownership=checked(native["ownership_review"]);allocation=json.loads(Path("config/telemetry-allocation-contract-v2.json").read_text())
assert native["covered_scope"]==allocation["requested_scope"]
assert {r["scope"] for r in ownership["six_requested_scopes"]}==set(native["covered_scope"])
frozen={r["path"]:r for r in json.loads(Path("evidence/source/freeze.json").read_text())["artifacts"]}
for row in ownership["source_rows"]:
 assert row["sha256"]==frozen[row["path"]]["sha256"] and row["bytes"]==frozen[row["path"]]["bytes"]
 assert sha(Path(row["path"]))==row["sha256"]
gatepath=base/"controller-native-transition-v1/current_native_qualification_transition.py"
spec=importlib.util.spec_from_file_location("gate",gatepath);gate=importlib.util.module_from_spec(spec);spec.loader.exec_module(gate)
assert gate.normalized_gate_sha256(gatepath.read_bytes())==authority["normalized_gate_sha256"]
assert gate.AUTHORITY_SHA256 is None
now=datetime.datetime.now(datetime.timezone.utc).isoformat()
native.pop("intended_approved_status");native.update(status="ROOT_REVIEWED_NATIVE_V3_QUALIFIED",reviewed_utc=now,
 qualification_scope="LOCAL_PINNED_X86_PROTOCOL_AND_ALLOCATION_NOT_LAMBDA",physical_rss_hard_cap=False,
 cap_semantics=allocation["cap_semantics"],producer_wait_evidence=result["category_results"]["producer_wait"],
 remaining_gates=["successor controller verification and source/build publication","fresh deployment/readiness/stress","matched tracing overhead and deployed fault controls","transfer and auxiliary calibration before discovery"],
 root_decision="Current local native evidence and bounded production ownership review support the declared six allocation scopes. This does not authorize Lambda deployment or main campaign dispatch.")
out=base/"current-native-root-qualification-v1";out.mkdir(exist_ok=True)
def write(p,doc):
 raw=(json.dumps(doc,indent=2,sort_keys=True)+"\n").encode()
 with p.open("xb") as f:f.write(raw)
 return {"path":p.as_posix(),"bytes":len(raw),"sha256":hashlib.sha256(raw).hexdigest()}
nref=write(out/"qualification-receipt-v1.json",native)
authority.pop("intended_approved_status");authority.update(status="ROOT_APPROVED_NATIVE_V3_CONTROLLER_AUTHORITY",issuance_pending=False,
 native_v3_qualification=nref,reviewed_utc=now,controller_transition_authorized=True,deployment_authorized=False,campaign_admission=False)
aref=write(base/"controller-native-transition-v1/parent-native-authority.json",authority)
review={"status":"ROOT_REVIEWED_LOCAL_NATIVE_QUALIFICATION_AND_CONTROLLER_AUTHORITY_ISSUED","utc":now,
 "native_qualification":nref,"controller_authority":aref,"derivation_action":"b694db43632d4f4ab950fa0c1ae32ca9",
 "source_archive_action":"b152e59c919e4273abb59087ff3d9235","actual_validation_action":"8e08a2a866a644ea8b2b291c8cd41947",
 "preserved_failure":"actual-validation-result-v1.json retains hardlink metadata refusal; source-only checker corrected without changing archive bytes",
 "reviewed_limitations":ownership["gaps_and_limits"],"producer_saturation_demonstrated":False,
 "old_canonical_6cc_receipt_unchanged":True,"active_source_changed":False,"lambda_invoked":False,"deployment_authorized":False,"campaign_admission":False}
write(out/"root-review-v1.json",review)
print(json.dumps({"native":nref,"authority":aref,"status":review["status"]},indent=2))
