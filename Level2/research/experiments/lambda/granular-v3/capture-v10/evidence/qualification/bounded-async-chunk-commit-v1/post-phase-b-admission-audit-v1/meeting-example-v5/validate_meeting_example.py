from __future__ import annotations
import hashlib
import json
from pathlib import Path

BASE = Path("evidence/qualification/bounded-async-chunk-commit-v1/post-phase-b-admission-audit-v1")
V4_JSON = BASE / "meeting-example-v4/meeting-example-v4.json"
V5_JSON = BASE / "meeting-example-v5/meeting-example-v5.json"
V5_MD = BASE / "meeting-example-v5/meeting-example-v5.md"
EXPECTED = {
 "offline_diagnostic_generator": ("evidence/qualification/bounded-async-chunk-commit-v1/post-phase-b-admission-audit-v1/current-bootstrap-qualification-v1/trace-diagnostic-run42088200661-v1/run_trace_diagnostic.py",15015,"8e31a04ebe3938a99b5a1b3e0e830825d931e7622d3e90bc92533a7504477b48"),
 "hosted_workflow": ("evidence/qualification/bounded-async-chunk-commit-v1/post-phase-b-admission-audit-v1/current-bootstrap-hosted-launch-v1/workflow-candidate.yml",8697,"186a5095f2fb65b63e8a32a7efeb66fb41a8d12ec9ac9b46a26bcb2ff3fb8c73"),
 "host_input_downloader": ("evidence/qualification/bounded-async-chunk-commit-v1/post-phase-b-admission-audit-v1/current-bootstrap-hosted-launch-v1/download_inputs.py",3374,"690bd244fd758fa1e574ac66422fa959d48143924ed96212a75dfc258b6e89a1"),
 "host_docker_fixture_driver": ("evidence/qualification/bounded-async-chunk-commit-v1/post-phase-b-admission-audit-v1/current-bootstrap-qualification-v1/execute_fixture.py",12835,"2f3c9da4b3d4c46955c80e889120457e9ede653e6ec7b55b335ca7322b625d16"),
 "container_loopback_fixture": ("evidence/qualification/bounded-async-chunk-commit-v1/post-phase-b-admission-audit-v1/current-bootstrap-qualification-v1/full_bootstrap_container-runtime-v4.py",43747,"a40e99ed6a2a74822d45283dab9800f917287a724380e7b78ed7407ac1a2aec6"),
 "host_fixture_runner": ("evidence/qualification/bounded-async-chunk-commit-v1/post-phase-b-admission-audit-v1/current-bootstrap-qualification-v1/run_current_bootstrap.py",6506,"472c02fa561449c6bd536d2e52a3dcd4e2591ea59908513aa8997b1e1d1775a5"),
 "run_execution": ("evidence/qualification/bounded-async-chunk-commit-v1/post-phase-b-admission-audit-v1/current-bootstrap-hosted-launch-v1/run-42088200661/verified-metadata/execution.json",1413,"6c720855f42184eb952095ef952ad34074d07de9aaca4d19b97378301b32eb29"),
}

def _read(root: Path, rel: str) -> bytes:
    path = root / rel
    if path.is_symlink() or not path.is_file():
        raise ValueError("SCOPE_EVIDENCE_NOT_REGULAR:" + rel)
    return path.read_bytes()

def _without_scope_fields(doc):
    result=json.loads(json.dumps(doc))
    result.pop("schema",None); result.pop("scope_provenance",None); result.pop("supersedes",None)
    cur=result["current_hosted_local_mock"]
    for key in ("external_effects_scope","fixture_reported_external_effects","offline_diagnostic_scope","offline_diagnostic_process_effects","hosted_fixture_effects","execution_evidence"):
        cur.pop(key,None)
    return result

def validate_payload(root: Path, doc: dict, markdown: str) -> dict:
    root=Path(root)
    if doc.get("schema") != "granular-v3-meeting-evidence-example-v5": raise ValueError("V5_SCHEMA")
    refs=doc.get("scope_provenance",{}).get("source_refs",[])
    by_role={r.get("role"):r for r in refs}
    if set(by_role) != set(EXPECTED) or len(refs)!=len(EXPECTED): raise ValueError("SOURCE_ROLE_SET")
    for role,(path,size,sha) in EXPECTED.items():
        ref=by_role[role]
        if ref.get("path")!=path or ref.get("bytes")!=size or ref.get("sha256")!=sha: raise ValueError("SOURCE_PIN:"+role)
        raw=_read(root,path)
        if len(raw)!=size or hashlib.sha256(raw).hexdigest()!=sha: raise ValueError("SOURCE_CHANGED:"+role)
    source_text={role:_read(root,path).decode("utf-8") for role,(path,_,_) in EXPECTED.items() if role!="run_execution"}
    if "actions/upload-artifact@" not in source_text["hosted_workflow"]: raise ValueError("WORKFLOW_UPLOAD_ACTION_MISSING")
    if "--proto\",\"=https" not in source_text["host_input_downloader"] and "--proto" not in source_text["host_input_downloader"]: raise ValueError("HTTPS_DOWNLOADER_MISSING")
    if "--network=none" not in source_text["host_docker_fixture_driver"]: raise ValueError("DOCKER_NETWORK_BOUNDARY_MISSING")
    if "start_server(" not in source_text["container_loopback_fixture"] or "127.0.0.1" not in source_text["container_loopback_fixture"]: raise ValueError("LOOPBACK_MOCK_MISSING")
    diagnostic_ref=doc["current_hosted_local_mock"]["diagnostic"]
    diagnostic_raw=_read(root,diagnostic_ref["path"])
    if len(diagnostic_raw)!=diagnostic_ref["bytes"] or hashlib.sha256(diagnostic_raw).hexdigest()!=diagnostic_ref["sha256"]: raise ValueError("DIAGNOSTIC_BYTES_CHANGED")
    diag=json.loads(diagnostic_raw)
    proof_ref=doc["current_hosted_local_mock"]["full_readback_proof"]
    proof_raw=_read(root,proof_ref["path"])
    if len(proof_raw)!=proof_ref["bytes"] or hashlib.sha256(proof_raw).hexdigest()!=proof_ref["sha256"]: raise ValueError("ARCHIVE_PROOF_BYTES_CHANGED")
    proof=json.loads(proof_raw)
    if proof.get("status")!="FULL_REMOTE_RAW_ARTIFACT_VERIFIED" or proof.get("put_performed") is not True or proof.get("lambda_invoked") is not False or proof.get("full_get",{}).get("bytes")!=doc["current_hosted_local_mock"]["artifact"]["bytes"] or proof.get("full_get",{}).get("sha256")!=doc["current_hosted_local_mock"]["artifact"]["sha256"]: raise ValueError("ARCHIVE_FULL_GET_PROOF")
    execution=json.loads(_read(root,EXPECTED["run_execution"][0]))
    current=doc["current_hosted_local_mock"]
    if current.get("offline_diagnostic_process_effects") != diag.get("external_effects"): raise ValueError("OFFLINE_DIAGNOSTIC_EFFECTS_MISMATCH")
    scope=current.get("offline_diagnostic_scope","").lower()
    if "offline" not in scope or "diagnostic process" not in scope: raise ValueError("OFFLINE_SCOPE_NOT_EXPLICIT")
    effects=current.get("hosted_fixture_effects",{})
    if effects.get("docker_invoked") is not True or "--network=none" not in effects.get("container_network",""): raise ValueError("HOSTED_DOCKER_SCOPE")
    if "HTTPS" not in effects.get("host_input_downloads","") or "loopback" not in effects.get("container_network",""): raise ValueError("HOSTED_NETWORK_SCOPE")
    if effects.get("lambda_invoked") is not False or "actions/upload-artifact" not in effects.get("github_artifact_upload",""): raise ValueError("HOSTED_EFFECTS_SCOPE")
    expected_execution={"status":"ACTUAL_BOOTSTRAP_FULL_TRACE_FIXTURE_SUCCEEDED_NOT_ADMISSION","scope":"LOCAL_ACTUAL_BOOTSTRAP_FULL_TRACE_ONLY","lambda_invoked":False,"query_launch_attempted":True,"query_started":True,"query_success":True,"container_exit_code":0,"cleanup_complete":True,"campaign_admission":False}
    for k,v in expected_execution.items():
        if execution.get(k) is not v and execution.get(k)!=v: raise ValueError("EXECUTION_FACT:"+k)
        if current.get("execution_evidence",{}).get(k)!=v: raise ValueError("DOCUMENTED_EXECUTION_FACT:"+k)
    er=current.get("execution_evidence",{})
    exec_ref=by_role["run_execution"]
    if er.get("path")!=exec_ref["path"] or er.get("bytes")!=exec_ref["bytes"] or er.get("sha256")!=exec_ref["sha256"]: raise ValueError("EXECUTION_REF")
    if not any(x in markdown for x in ("--network=none", "--network=none`")): raise ValueError("MARKDOWN_CONTAINER_NETWORK")
    if "offline" not in markdown.lower() or "diagnostic process" not in markdown.lower(): raise ValueError("MARKDOWN_DIAGNOSTIC_SCOPE")
    if "HTTPS" not in markdown or "loopback mock" not in markdown.lower(): raise ValueError("MARKDOWN_HOSTED_EFFECTS")
    if "lambda_invoked=false" not in markdown or "query_success=true" not in markdown: raise ValueError("MARKDOWN_EXECUTION_FACTS")
    if "meeting-example-v5.json" not in markdown: raise ValueError("MARKDOWN_JSON_LINK")
    old=json.loads(_read(root,str(V4_JSON)))
    if _without_scope_fields(old) != _without_scope_fields(doc): raise ValueError("TRACE_TIMING_OR_ID_CHANGED")
    v4sha=hashlib.sha256(_read(root,str(V4_JSON))).hexdigest()
    if doc.get("supersedes",{}).get("path")!=str(V4_JSON) or doc.get("supersedes",{}).get("sha256")!=v4sha: raise ValueError("V4_SUPERSESSION_REF")
    return {"status":"V5_SCOPE_CORRECTION_VALIDATED_NOT_ADMISSION","source_roles_verified":len(EXPECTED),"lambda_invoked":False,"query_started":True,"query_success":True,"trace_timing_ids_unchanged":True}

def validate(root: Path) -> dict:
    doc=json.loads(_read(root,str(V5_JSON)))
    md=_read(root,str(V5_MD)).decode("utf-8")
    return validate_payload(root,doc,md)

if __name__=="__main__":
    print(json.dumps(validate(Path.cwd()),sort_keys=True))
