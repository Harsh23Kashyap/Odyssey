"""Isolated gate candidate for a native-qualified readiness controller epoch.

The legacy 7b316->34dd native transition remains immutable. This gate requires a
separately reviewed pre-successor authority and proves exact source deltas,
unchanged qualified native artifacts, and the actual current deployment.
"""
from __future__ import annotations
import hashlib, importlib.util, json, re
from pathlib import Path, PurePosixPath

AUTHORITY_PATH = "evidence/qualification/readiness-budget-epoch-v1/native-epoch-successor-v1/model-cap-batched-transition-v1/native-transition-authority-v5.json"
CANDIDATE_PATH = "evidence/qualification/readiness-budget-epoch-v1/native-epoch-successor-v1/model-cap-batched-transition-v1/source-transition-candidate-v5.json"
REVIEW_PATH = "evidence/qualification/readiness-budget-epoch-v1/native-epoch-successor-v1/model-cap-batched-transition-v1/source-transition-root-review-v5.json"
READINESS_CANDIDATE_PATH = "evidence/qualification/readiness-budget-epoch-v1/native-epoch-successor-v1/candidate.json"
READINESS_REVIEW_PATH = "evidence/qualification/readiness-budget-epoch-v1/native-epoch-successor-v1/root-review-v1.json"
READINESS_ACTIVATION_PATH = "evidence/qualification/readiness-budget-epoch-v1/native-epoch-successor-v1/activation-v1.json"
AUTHORITY_SHA256="12fed5feae311cbf2f45a78c0e29c1541b301a0a06a8e140e062f8a7e7250322"
OLD_GATE_PATH = "evidence/qualification/bounded-async-chunk-commit-v1/post-phase-b-admission-audit-v1/native-readiness-epoch-v1/prior-qualified-gate-v1.py"
OLD_GATE_SHA256 = "6e73d71bb42bbf4a3d406c1fda91e2084d80b0f5f1f7d8b7427858cfbb30bd9c"
PARENT_FREEZE_SHA256 = "7b316c7d04ca2a7cc6ae1fe656ec9a4176aff6c481116c3e14ab06d883482e5d"
PARENT_BUILD_SHA256 = "4dcfc75e032868568a72e37f04247dacb9c52db8e90602a9c08f9483e6725f17"
ACTIVE_FREEZE_SHA256 = "34dd29747ac0b9a93fa31ea5a7075d32fb61881d6bfde5a4bbdf8a89d3deab4d"
ACTIVE_BUILD_SHA256 = "f834bf5bb8bafb006312251e60f827c6ed0d1289769b7c584b80cef862de125f"
ACTIVE_INDEX_SHA256 = "b3987cc20802f4afcccd161dfcc1538d2a5f44732d4a035569b640e3c740d80d"
MIB = 1024 * 1024
MEMORIES = (1769, 3072, 6144, 10240)
NATIVE_FIELDS = (
    "package_sha256", "telemetry_layer_sha256", "bootstrap_sha256",
    "extension_sha256", "launcher_sha256", "remote_trace_memory_identity",
    "build_toolchain", "architecture", "bootstrap_build_profile",
    "extension_build_profile", "extension_profile_override",
    "extension_payload_install_path", "launcher_rlimit_as_bytes",
)

class TransitionError(ValueError):
    pass

def need(ok, reason):
    if not ok:
        raise TransitionError(reason)

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def read_ref(root, ref, cap=32*MIB):
    need(isinstance(ref,dict) and set(ref)=={"path","bytes","sha256"},"REF_SHAPE")
    s=ref["path"]; q=PurePosixPath(s) if isinstance(s,str) else None
    need(q is not None and not q.is_absolute() and q.as_posix()==s
         and all(x not in ("",".","..") for x in q.parts),"REF_PATH")
    p=Path(root)
    for part in q.parts:
        p=p/part
        need(not p.is_symlink(),"REF_SYMLINK")
    need(p.is_file(),"REF_FILE")
    raw=p.read_bytes()
    need(len(raw)<=cap and type(ref["bytes"]) is int and len(raw)==ref["bytes"],"REF_BYTES")
    need(isinstance(ref["sha256"],str) and sha(raw)==ref["sha256"],"REF_SHA")
    return raw

def hash_ref(root, ref, cap=256*MIB):
    need(isinstance(ref,dict) and set(ref)=={"path","bytes","sha256"},"HASH_REF_SHAPE")
    q=PurePosixPath(ref["path"]) if isinstance(ref.get("path"),str) else None
    need(q is not None and not q.is_absolute() and q.as_posix()==ref["path"]
         and all(x not in ("",".","..") for x in q.parts),"HASH_REF_PATH")
    p=Path(root)
    for part in q.parts:
        p=p/part
        need(not p.is_symlink(),"HASH_REF_SYMLINK")
    need(p.is_file() and type(ref["bytes"]) is int and p.stat().st_size==ref["bytes"],"HASH_REF_SIZE")
    h=hashlib.sha256(); n=0
    with p.open("rb") as f:
        while True:
            block=f.read(1024*1024)
            if not block: break
            n+=len(block); h.update(block)
    need(n==ref["bytes"] and h.hexdigest()==ref["sha256"],"HASH_REF_DIGEST")
    return {"path":ref["path"],"bytes":n,"sha256":h.hexdigest()}

def read_json(root, ref, cap=32*MIB):
    try:
        value=json.loads(read_ref(root,ref,cap))
    except (UnicodeError,json.JSONDecodeError) as exc:
        raise TransitionError("REF_JSON") from exc
    need(isinstance(value,dict),"REF_JSON_OBJECT")
    return value

def source_rows(freeze):
    need(isinstance(freeze,dict) and isinstance(freeze.get("artifacts"),list),"FREEZE_SHAPE")
    rows={}
    for row in freeze["artifacts"]:
        need(isinstance(row,dict),"FREEZE_ROW")
        p,n,h=row.get("path"),row.get("bytes"),row.get("sha256")
        q=PurePosixPath(p) if isinstance(p,str) else None
        need(q is not None and not q.is_absolute() and q.as_posix()==p
             and all(x not in ("",".","..") for x in q.parts),"FREEZE_PATH")
        need(type(n) is int and n>=0 and isinstance(h,str)
             and re.fullmatch(r"[0-9a-f]{64}",h),"FREEZE_IDENTITY")
        need(p not in rows,"FREEZE_DUPLICATE")
        rows[p]={"bytes":n,"sha256":h}
    return rows

def exact_delta(before, after, patches, root):
    need(isinstance(patches,dict) and patches,"PATCHES_REQUIRED")
    actual=sorted(p for p in set(before)|set(after) if before.get(p)!=after.get(p))
    need(actual==sorted(patches),"PATCH_SET_NOT_EXACT")
    for p,row in patches.items():
        need(isinstance(row,dict) and set(row)=={"before","after"},"PATCH_SHAPE")
        need(row["before"]==before.get(p),"PATCH_BEFORE_NOT_DERIVED:"+p)
        declared=row["after"]
        if isinstance(declared,dict) and set(declared)=={"bytes","normalized_sha256"}:
            need(p=="python/current_native_qualification_transition.py","NORMALIZED_HASH_PATH")
            gate=(Path(root)/p)
            raw=gate.read_bytes()
            need(len(raw)==declared["bytes"]==after[p]["bytes"],f"NORMALIZED_GATE_BYTES:{len(raw)}:{declared['bytes']}:{after[p]['bytes']}")
            need(sha(raw)==after[p]["sha256"],"NORMALIZED_GATE_RAW_SHA")
            need(normalized_gate_sha256(raw)==declared["normalized_sha256"],"NORMALIZED_GATE_PATCH")
        else:
            need(declared==after.get(p),"PATCH_AFTER_NOT_DERIVED:"+p)
        need(row["after"] is not None,"PATCH_REMOVAL:"+p)
    return actual

def verify_changed_source_bytes(root, paths, after_rows):
    for relative in paths:
        expected = after_rows.get(relative)
        need(isinstance(expected, dict), "CHANGED_SOURCE_ROW_MISSING:" + relative)
        ref = {"path": relative, "bytes": expected["bytes"], "sha256": expected["sha256"]}
        try:
            hash_ref(root, ref, 256 * MIB)
        except TransitionError as exc:
            raise TransitionError("SUCCESSOR_CHANGED_SOURCE_BYTES:" + relative) from exc

def source_map_sha256(rows):
    raw=json.dumps(rows,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()
    return sha(raw)

def normalized_gate_sha256(raw):
    normalized,count=re.subn(rb'(?m)^AUTHORITY_SHA256=(?:None|"[0-9a-f]{64}")$',
                             b"AUTHORITY_SHA256=None",raw)
    need(count==1,"AUTHORITY_LITERAL")
    return sha(normalized)

def load_authority(root):
    need(isinstance(AUTHORITY_SHA256,str) and re.fullmatch(r"[0-9a-f]{64}",AUTHORITY_SHA256),
         "AUTHORITY_NOT_PINNED")
    ref={"path":AUTHORITY_PATH,"bytes":(root/AUTHORITY_PATH).stat().st_size,"sha256":AUTHORITY_SHA256}
    raw=read_ref(root,ref,2*MIB)
    doc=json.loads(raw)
    need(doc.get("schema")=="native-qualified-readiness-epoch-authority-v1"
         and doc.get("status")=="ROOT_APPROVED_NATIVE_READINESS_EPOCH_AUTHORITY","AUTHORITY_STATUS")
    expected_keys={"schema","status","normalized_gate_sha256","parent_native_authority",
        "parent_transition_review","qualified_parent_source_map_sha256","active_source_map_sha256",
        "active_freeze","active_build","active_index","active_generation","deployment_identity",
        "original_budget_contract","original_budget_approval","approved_scope",
        "readiness_epoch_controller_patches","cumulative_controller_patches"}
    need(set(doc)==expected_keys,"AUTHORITY_FIELDS")
    need(not ({"successor_freeze","successor_build","successor_freeze_sha256","successor_build_sha256"}&set(doc)),
         "AUTHORITY_CYCLE")
    gate=root/"python/current_native_qualification_transition.py"
    if not gate.is_file():
        gate=root/Path(__file__).resolve().relative_to(root)
    need(normalized_gate_sha256(gate.read_bytes())==doc["normalized_gate_sha256"],"GATE_SOURCE_DRIFT")
    return doc

def load_old_gate(root):
    p=root/OLD_GATE_PATH
    need(p.is_file() and not p.is_symlink(),"PARENT_GATE_MISSING")
    raw=p.read_bytes()
    need(sha(raw)==OLD_GATE_SHA256,"PARENT_GATE_DRIFT")
    spec=importlib.util.spec_from_file_location("approved_native_transition_v1",p)
    need(spec and spec.loader,"PARENT_GATE_IMPORT")
    mod=importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    return mod

def verify_immutable_parent_chain(root, authority, active_freeze_ref, active_build_ref,
                                  native, native_result, archive, allocation):
    """Validate 7b->34dd from immutable evidence; never call the old gate against live source."""
    gate=load_old_gate(root)
    authority_ref={"path":gate.AUTHORITY_PATH,
                   "bytes":(root/gate.AUTHORITY_PATH).stat().st_size,
                   "sha256":gate.AUTHORITY_SHA256}
    need(authority.get("parent_native_authority")==authority_ref,"PARENT_AUTHORITY_REF")
    old_authority=read_json(root,authority_ref,2*MIB)
    need(old_authority.get("status")=="ROOT_APPROVED_NATIVE_V3_CONTROLLER_AUTHORITY"
         and old_authority.get("schema")=="current-native-v3-controller-authority-v1",
         "PARENT_AUTHORITY_STATUS")
    old_review_ref=authority.get("parent_transition_review")
    need(isinstance(old_review_ref,dict) and old_review_ref.get("path")==gate.REVIEW_PATH,
         "PARENT_REVIEW_PATH")
    old_review=read_json(root,old_review_ref,2*MIB)
    need(old_review.get("parent_freeze")==old_authority.get("parent_freeze")
         and old_review.get("parent_build")==old_authority.get("parent_build"),"PARENT_REVIEW_PARENT")
    for name in ("native_v3_qualification","native_v3_verifier_result","full_archive_closure","runtime_artifacts"):
        need(old_review.get(name)==old_authority.get(name),"PARENT_REVIEW_PROOF_REF:"+name)
    for name,review_key,expected_path,expected_sha,active_ref in (
        ("freeze","successor_freeze","evidence/source/freeze.json",ACTIVE_FREEZE_SHA256,active_freeze_ref),
        ("build","successor_build","evidence/build/manifest.json",ACTIVE_BUILD_SHA256,active_build_ref),
    ):
        old_ref=old_review.get(review_key)
        need(isinstance(old_ref,dict) and old_ref.get("path")==expected_path
             and old_ref.get("sha256")==expected_sha
             and active_ref.get("path")=="evidence/source/objects/"+expected_sha
             and active_ref.get("sha256")==old_ref.get("sha256")
             and active_ref.get("bytes")==old_ref.get("bytes"),
             "PARENT_SUCCESSOR_IMMUTABLE_CAS_REF:"+name)
    parent_freeze=read_json(root,old_authority["parent_freeze"],32*MIB)
    parent_build=read_json(root,old_authority["parent_build"],2*MIB)
    active_freeze=read_json(root,active_freeze_ref,32*MIB)
    active_build=read_json(root,active_build_ref,2*MIB)
    pmap=gate.rows(parent_freeze); amap=gate.rows(active_freeze)
    declared={}
    for path,row in old_review["controller_patches"].items():
        before=row.get("before"); after=row.get("after")
        declared[path]={"before":tuple(before) if before is not None else None,"after":tuple(after)}
        need(path!="python/campaign.py" or row==old_authority["campaign_patch"],
             "PARENT_CAMPAIGN_PATCH")
    gate.verify_source_transition(parent_freeze,active_freeze,declared)
    need(parent_freeze.get("schema_version")==active_freeze.get("schema_version"),"PARENT_FREEZE_SCHEMA")
    need(parent_freeze["artifacts"] and active_freeze["artifacts"],"PARENT_FREEZE_EMPTY")
    need(parent_build["source_freeze_sha256"]==PARENT_FREEZE_SHA256
         and active_build["source_freeze_sha256"]==ACTIVE_FREEZE_SHA256
         and sha(read_ref(root,old_authority["parent_build"],2*MIB))==PARENT_BUILD_SHA256,
         "PARENT_BUILD_IDENTITIES")
    expected=dict(parent_build)
    expected["source_freeze_sha256"]=ACTIVE_FREEZE_SHA256
    expected["previous_build_manifest_sha256"]=PARENT_BUILD_SHA256
    expected["controller_transition"]={"authority_sha256":gate.AUTHORITY_SHA256,
                                       "parent_build_sha256":PARENT_BUILD_SHA256}
    need(active_build==expected,"PARENT_BUILD_REKEY")
    for field in NATIVE_FIELDS:
        need(parent_build.get(field)==active_build.get(field),"PARENT_NATIVE_FIELD_CHANGED:"+field)
    runtime=old_authority.get("runtime_artifacts")
    need(isinstance(runtime,dict) and set(runtime)==
         {"worker_package","telemetry_layer","worker","helper","launcher"},"PARENT_RUNTIME_SET")
    build_fields={"worker_package":"package_sha256","telemetry_layer":"telemetry_layer_sha256",
                  "worker":"bootstrap_sha256","helper":"extension_sha256","launcher":"launcher_sha256"}
    for name,ref in runtime.items():
        hash_ref(root,ref)
        need(ref["sha256"]==parent_build.get(build_fields[name]),"PARENT_RUNTIME_BUILD_HASH:"+name)
    need(native.get("status")=="ROOT_REVIEWED_NATIVE_V3_QUALIFIED"
         and native.get("source_freeze_sha256")==PARENT_FREEZE_SHA256
         and native.get("build_manifest_sha256")==PARENT_BUILD_SHA256
         and native.get("verifier_result_sha256")==old_authority["native_v3_verifier_result"]["sha256"]
         and native.get("full_archive_closure_sha256")==old_authority["full_archive_closure"]["sha256"],
         "PARENT_NATIVE_RECEIPT")
    need(native_result.get("status")=="READY_FOR_INDEPENDENT_REVIEW_NOT_ADMISSION"
         and not native_result.get("pending_categories"),"PARENT_NATIVE_RESULT")
    need(archive.get("status")=="ALL_EIGHT_RAW_ARCHIVES_FULL_S3_READBACK_VERIFIED"
         and archive.get("artifact_count")==8 and archive.get("lambda_invoked") is False
         and archive.get("campaign_admission") is False,"PARENT_ARCHIVE_CLOSURE")
    need(all(isinstance(x,str) for x in allocation.get("requested_scope",[]))
         and allocation.get("contract_id")==native.get("contract_id")
         and set(allocation["requested_scope"])<=set(native.get("covered_scope",[])),
         "PARENT_NATIVE_SCOPE")
    need(source_map_sha256(source_rows(parent_freeze))==authority["qualified_parent_source_map_sha256"]
         and source_map_sha256(source_rows(active_freeze))==authority["active_source_map_sha256"],
         "PARENT_SOURCE_MAP_BINDING")
    return gate,old_authority,old_review,parent_build,active_build

def validate_deployment(root, ref, generation):
    index=json.loads(read_ref(root,ref,4*MIB))
    need(index.get("schema_version")==1 and index.get("generation")==generation,"INDEX_GENERATION")
    rows=index.get("functions")
    need(isinstance(rows,list) and len(rows)==4,"DEPLOYED_ROW_COUNT")
    need(sorted(r.get("memory_mb") for r in rows)==list(MEMORIES),"DEPLOYED_MEMORY_SET")
    for row in rows:
        need(row.get("source_freeze_sha256")==generation.get("source_freeze_sha256")
             and row.get("build_manifest_sha256")==generation.get("build_manifest_sha256")
             and row.get("package_sha256")==generation["worker_package_sha256"]
             and row.get("telemetry_layer_sha256")==generation["telemetry_layer_sha256"]
             and row.get("version")=="1" and row.get("telemetry_extension_status")=="DEPLOYED",
             "DEPLOYED_ROW_IDENTITY")
        c=row.get("configuration")
        need(isinstance(c,dict) and c.get("MemorySize")==row["memory_mb"]
             and c.get("Version")=="1" and c.get("State")=="Active"
             and c.get("LastUpdateStatus")=="Successful" and c.get("Runtime")=="provided.al2023"
             and c.get("PackageType")=="Zip","DEPLOYED_CONFIG")
    return index

def validate_native_bytes(parent_build, active_build, successor_build):
    for field in NATIVE_FIELDS:
        need(parent_build.get(field)==active_build.get(field)==successor_build.get(field),
             "QUALIFIED_NATIVE_BYTES_CHANGED:"+field)
    need(set(successor_build)==set(active_build),"BUILD_KEYSET_DRIFT")

def _verify_source_transition_candidate(root, allocation, candidate_ref):
    """Verify the source/native epoch before deployment; never admit or write."""
    root=Path(root).resolve()
    authority=load_authority(root)
    candidate=read_json(root,candidate_ref,2*MIB)
    need(candidate.get("schema")=="native-readiness-epoch-source-transition-candidate-v1"
         and candidate.get("status")=="READY_FOR_ROOT_SOURCE_TRANSITION_REVIEW","CANDIDATE_STATUS")
    for f in ("campaign_admission","deployment_authorized","scientific_qualification_reuse"):
        need(candidate.get(f) is False,"CANDIDATE_AUTH_FLAG:"+f)
    refs=candidate.get("refs")
    need(isinstance(refs,dict),"CANDIDATE_REFS")
    required=("contract","approval","qualified_native_receipt","native_result","full_archive",
              "active_freeze","active_build","active_index","successor_freeze","successor_build")
    need(all(k in refs for k in required),"CANDIDATE_REF_MISSING")
    contract=read_json(root,refs["contract"],2*MIB)
    approval=read_json(root,refs["approval"],1*MIB)
    need(refs["contract"]["sha256"]==authority["original_budget_contract"]["sha256"]
         and refs["approval"]["sha256"]==authority["original_budget_approval"]["sha256"],
         "ORIGINAL_APPROVAL_BYTES")
    need(contract.get("scope")==authority["approved_scope"]
         and approval.get("scope")=={
             "additional_limit_per_cell":2,"additional_shared_readiness_attempts":50,
             "cell_count":40,"global_attempt_ceiling":15584,
             "other_allocations_unchanged":True,"preserve_prior_charges":True,
             "shared_readiness_ceiling_after":231,"shared_readiness_ceiling_before":181
         }
         and approval.get("status")=="USER_APPROVED_RECORDED"
         and approval.get("cryptographic_consent_claimed") is False,
         "APPROVED_SCOPE_BINDING")
    need(contract.get("generation",{}).get("source_freeze_sha256")==
         "0f600b9cf95860030e78cbe7e6185b48375ae82c8960982322393a0e19f6c039"
         and contract.get("generation",{}).get("build_manifest_sha256")==
         "0e6407e2ea1166faad0e02eae50fda4177fc3460cc875f6a9ec7d57e12c01715",
         "ORIGINAL_BUDGET_BASELINE")
    scope=contract.get("scope",{})
    need(scope.get("shared_ceiling_after")==231 and scope.get("max_new_build_dispatches")==80
         and scope.get("max_additional_per_cell")==2
         and scope.get("global_attempt_ceiling_before")==15584
         and scope.get("global_attempt_ceiling_after")==15584,
         "APPROVED_CAPS_CHANGED")

    native=read_json(root,refs["qualified_native_receipt"],2*MIB)
    native_result=read_json(root,refs["native_result"],2*MIB)
    archive=read_json(root,refs["full_archive"],4*MIB)
    need(native.get("status")=="ROOT_REVIEWED_NATIVE_V3_QUALIFIED"
         and native.get("source_freeze_sha256")==PARENT_FREEZE_SHA256
         and native.get("build_manifest_sha256")==PARENT_BUILD_SHA256
         and native.get("verifier_result_sha256")==refs["native_result"]["sha256"]
         and native.get("full_archive_closure_sha256")==refs["full_archive"]["sha256"],
         "QUALIFIED_NATIVE_CHAIN")
    need(native_result.get("status")=="READY_FOR_INDEPENDENT_REVIEW_NOT_ADMISSION"
         and not native_result.get("pending_categories")
         and archive.get("status")=="ALL_EIGHT_RAW_ARCHIVES_FULL_S3_READBACK_VERIFIED"
         and archive.get("artifact_count")==8 and archive.get("campaign_admission") is False
         and archive.get("lambda_invoked") is False,"QUALIFICATION_OR_ARCHIVE_INCOMPLETE")

    active_freeze=read_json(root,refs["active_freeze"],32*MIB)
    active_build=read_json(root,refs["active_build"],2*MIB)
    successor_freeze=read_json(root,refs["successor_freeze"],32*MIB)
    successor_build=read_json(root,refs["successor_build"],2*MIB)
    need(refs["active_freeze"]["path"]=="evidence/source/objects/"+ACTIVE_FREEZE_SHA256
         and refs["active_freeze"]["sha256"]==ACTIVE_FREEZE_SHA256
         and refs["active_build"]["path"]=="evidence/source/objects/"+ACTIVE_BUILD_SHA256
         and refs["active_build"]["sha256"]==ACTIVE_BUILD_SHA256,"ACTIVE_NATIVE_PARENT_CAS")
    need(candidate.get("active_generation")==authority["active_generation"]
         and candidate.get("deployment_identity")==authority["deployment_identity"],"ACTIVE_DEPLOYMENT_BINDING")
    validate_deployment(root,refs["active_index"],authority["active_generation"])
    need(refs["active_index"]["sha256"]==ACTIVE_INDEX_SHA256==authority["active_index"]["sha256"],
         "ACTIVE_INDEX_SHA")

    parent_gate,old_authority,old_review,parent_build,active_build=verify_immutable_parent_chain(
        root,authority,refs["active_freeze"],refs["active_build"],native,native_result,archive,allocation)
    parent_freeze=read_json(root,old_authority["parent_freeze"],32*MIB)
    parent_map=source_rows(parent_freeze); active_map=source_rows(active_freeze)
    successor_map=source_rows(successor_freeze)
    need(source_map_sha256(active_map)==authority["active_source_map_sha256"],"ACTIVE_SOURCE_MAP")
    need(refs["active_freeze"]==authority["active_freeze"]
         and refs["active_build"]==authority["active_build"]
         and refs["active_index"]==authority["active_index"],"ACTIVE_AUTHORITY_REFS")
    need(refs["contract"]==authority["original_budget_contract"]
         and refs["approval"]==authority["original_budget_approval"],"BUDGET_AUTHORITY_REFS")
    need(refs["qualified_native_receipt"]==old_authority["native_v3_qualification"]
         and refs["native_result"]==old_authority["native_v3_verifier_result"]
         and refs["full_archive"]==old_authority["full_archive_closure"],"NATIVE_PROOF_REFS")
    # Derive old approved 7b->34dd rows from its preserved root review, then
    # require an exact new 34dd->successor patch and exact cumulative 7b->successor patch.
    old_rows={}
    for path,row in old_review["controller_patches"].items():
        before=row.get("before"); after=row.get("after")
        old_rows[path]={"before":None if before is None else {"bytes":before[0],"sha256":before[1]},
                        "after":{"bytes":after[0],"sha256":after[1]}}
    old_delta=exact_delta(parent_map,active_map,old_rows,root)
    new_rows=authority["readiness_epoch_controller_patches"]
    new_delta=exact_delta(active_map,successor_map,new_rows,root)
    cumulative=authority["cumulative_controller_patches"]
    cumulative_delta=exact_delta(parent_map,successor_map,cumulative,root)
    need(sorted(set(old_delta)|set(new_delta))==cumulative_delta,"CUMULATIVE_DELTA_COMPOSITION")
    verify_changed_source_bytes(root, cumulative_delta, successor_map)
    for p in active_map:
        if p not in new_rows:
            need(active_map[p]==successor_map.get(p),"UNDECLARED_SUCCESSOR_CHANGE:"+p)

    validate_native_bytes(parent_build,active_build,successor_build)
    expected=dict(active_build)
    expected["source_freeze_sha256"]=refs["successor_freeze"]["sha256"]
    expected["previous_build_manifest_sha256"]=ACTIVE_BUILD_SHA256
    expected["controller_transition"]={
        "authority_sha256":AUTHORITY_SHA256,
        "parent_build_sha256":ACTIVE_BUILD_SHA256,
    }
    need(successor_build==expected,"SUCCESSOR_BUILD_NOT_EXACT_REKEY")
    deployment=authority["deployment_identity"]
    need(deployment.get("memory_mb")==10240
         and deployment.get("source_freeze_sha256")==ACTIVE_FREEZE_SHA256
         and deployment.get("build_manifest_sha256")==ACTIVE_BUILD_SHA256,"CURRENT_10G_ROW")
    return {
        "status":"NATIVE_QUALIFIED_READINESS_EPOCH_TRANSITION_VERIFIED_NOT_ADMISSION",
        "qualified_parent":{"source_freeze_sha256":PARENT_FREEZE_SHA256,"build_manifest_sha256":PARENT_BUILD_SHA256},
        "active_current":{"source_freeze_sha256":ACTIVE_FREEZE_SHA256,"build_manifest_sha256":ACTIVE_BUILD_SHA256,
                          "deployment_index_sha256":refs["active_index"]["sha256"]},
        "successor":{"source_freeze_sha256":refs["successor_freeze"]["sha256"],
                     "build_manifest_sha256":refs["successor_build"]["sha256"]},
        "changed_paths":cumulative_delta,
        "native_artifacts":{field:active_build[field] for field in NATIVE_FIELDS},
        "scientific_qualification_reuse":False,
        "campaign_admission":False,
        "deployment_authorized":False,
        "proof_refs": _unique_refs([candidate_ref, refs["contract"], refs["approval"], refs["qualified_native_receipt"],
             refs["native_result"], refs["full_archive"], refs["active_freeze"], refs["active_build"],
             refs["active_index"], refs["successor_freeze"], refs["successor_build"],
             _ref_for(root, AUTHORITY_PATH), _ref_for(root, OLD_GATE_PATH),
             authority["parent_native_authority"], authority["parent_transition_review"],
             old_authority["parent_freeze"], old_authority["parent_build"],
             old_authority["native_v3_qualification"], old_authority["native_v3_verifier_result"],
             old_authority["full_archive_closure"]]),
    }


def _ref_for(root, path):
    p=root/path
    need(p.is_file() and not p.is_symlink(),"REQUIRED_REVIEW_FILE_MISSING:"+path)
    raw=p.read_bytes()
    return {"path":path,"bytes":len(raw),"sha256":sha(raw)}

def verify(root, allocation):
    """Campaign-compatible predeployment gate; no readiness activation required."""
    root=Path(root).resolve()
    candidate_ref=_ref_for(root,CANDIDATE_PATH)
    candidate=read_json(root,candidate_ref,2*MIB)
    review_ref=_ref_for(root,REVIEW_PATH)
    review=read_json(root,review_ref,2*MIB)
    need(review.get("schema")=="native-readiness-epoch-source-review-v1"
         and review.get("status")=="ROOT_REVIEWED_NATIVE_READINESS_SOURCE_TRANSITION",
         "SOURCE_TRANSITION_REVIEW_STATUS")
    need(review.get("candidate_ref")==candidate_ref
         and review.get("authority_sha256")==AUTHORITY_SHA256
         and review.get("successor_freeze_ref")==candidate.get("refs",{}).get("successor_freeze")
         and review.get("successor_build_ref")==candidate.get("refs",{}).get("successor_build")
         and review.get("scientific_qualification_reuse") is False
         and review.get("campaign_admission") is False
         and review.get("deployment_authorized") is False,"SOURCE_TRANSITION_REVIEW_BINDING")
    binding=_verify_source_transition_candidate(root,allocation,candidate_ref)
    return {"status":"QUALIFIED_NATIVE_READINESS_SOURCE_TRANSITION",
            "campaign_admission":False,"deployment_authorized":False,
            "scientific_qualification_reuse":False,"binding":binding}

def _unique_refs(rows):
    by_path = {}
    for row in rows:
        need(isinstance(row, dict) and set(row) == {"path", "bytes", "sha256"}, "PROOF_REF_SHAPE")
        previous = by_path.get(row["path"])
        need(previous is None or previous == row, "PROOF_REF_CONFLICT:" + row["path"])
        by_path[row["path"]] = row
    return [by_path[path] for path in sorted(by_path)]

def verify_native_epoch_transition(root, allocation, candidate_ref):
    """Postdeployment admission binding; separate review and activation required."""
    root=Path(root).resolve()
    candidate=read_json(root,candidate_ref,2*MIB)
    need(candidate.get("schema")=="readiness-budget-native-epoch-transition-candidate-v1"
         and candidate.get("status")=="NATIVE_READINESS_EPOCH_TRANSITION_CANDIDATE_NOT_ADMISSION",
         "READINESS_CANDIDATE_STATUS")
    source_ref=_ref_for(root,CANDIDATE_PATH)
    source_candidate=read_json(root,source_ref,2*MIB)
    source_refs=source_candidate.get("refs",{})
    gate_ref=_ref_for(root,"python/current_native_qualification_transition.py")
    need(candidate.get("contract_sha256")==source_refs.get("contract",{}).get("sha256")
         and candidate.get("approval_sha256")==source_refs.get("approval",{}).get("sha256")
         and candidate.get("native_transition_gate_ref")==gate_ref,"READINESS_SOURCE_REF_BINDING")
    review_ref=_ref_for(root,READINESS_REVIEW_PATH)
    review=read_json(root,review_ref,2*MIB)
    activation_ref=_ref_for(root,READINESS_ACTIVATION_PATH)
    activation=read_json(root,activation_ref,1*MIB)
    restart_ref=candidate.get("restart_review_ref")
    need(isinstance(restart_ref,dict),"READINESS_RESTART_REVIEW_REF")
    for name,doc in (("review",review),("activation",activation)):
        need(doc.get("candidate_ref")==candidate_ref
             and doc.get("restart_review_ref")==restart_ref
             and doc.get("scientific_qualification_reuse") is False
             and doc.get("campaign_admission") is False,"READINESS_"+name.upper()+"_BINDING")
    need(review.get("schema")=="readiness-budget-native-epoch-review-v1"
         and review.get("status")=="ROOT_REVIEWED_READINESS_NATIVE_EPOCH"
         and review.get("contract_sha256")==candidate.get("contract_sha256")
         and review.get("approval_sha256")==candidate.get("approval_sha256")
         and review.get("generation")==candidate.get("successor_generation")
         and review.get("generation_index_sha256")==candidate.get("successor_index_ref",{}).get("sha256")
         and review.get("deployment_identity")==candidate.get("successor_deployment_identity"),
         "READINESS_ROOT_REVIEW_FIELDS")
    need(activation.get("schema")=="readiness-budget-native-epoch-activation-v1"
         and activation.get("status")=="ACTIVE_FOR_READINESS_EPOCH"
         and activation.get("root_review_sha256")==review_ref["sha256"]
         and activation.get("contract_sha256")==candidate.get("contract_sha256")
         and activation.get("approval_sha256")==candidate.get("approval_sha256")
         and activation.get("generation")==candidate.get("successor_generation")
         and activation.get("generation_index_sha256")==candidate.get("successor_index_ref",{}).get("sha256")
         and activation.get("deployment_identity")==candidate.get("successor_deployment_identity")
         and activation.get("restart_review_ref")==restart_ref,
         "READINESS_ACTIVATION_FIELDS")
    source_result=verify(root,allocation)
    source_binding=source_result["binding"]
    source_review_ref=_ref_for(root,REVIEW_PATH)
    idx_ref=candidate.get("successor_index_ref")
    need(isinstance(idx_ref,dict),"READINESS_SUCCESSOR_INDEX_REF")
    successor_generation=candidate.get("successor_generation")
    need(isinstance(successor_generation,dict) and set(successor_generation)=={"source_freeze_sha256","build_manifest_sha256","worker_package_sha256","telemetry_layer_sha256","function_prefix"},"READINESS_SUCCESSOR_GENERATION")
    need(candidate.get("contract_sha256")==source_refs.get("contract",{}).get("sha256")
         and candidate.get("approval_sha256")==source_refs.get("approval",{}).get("sha256"),"READINESS_BUDGET_IDENTITY")
    index=validate_deployment(root,idx_ref,successor_generation)
    need(idx_ref["sha256"]==review.get("generation_index_sha256"),"READINESS_INDEX_REVIEW_BINDING")
    deployment=candidate.get("successor_deployment_identity")
    rows=[r for r in index["functions"] if r.get("memory_mb")==10240]
    need(len(rows)==1 and rows[0].get("function_name")==deployment.get("function_name")
         and rows[0].get("version")==deployment.get("version")
         and rows[0].get("package_sha256")==deployment.get("package_sha256"),
         "READINESS_DEPLOYMENT_IDENTITY")
    return {**source_binding,
        "status":"NATIVE_QUALIFIED_READINESS_EPOCH_TRANSITION_VERIFIED_NOT_ADMISSION",
        "active_current":{"source_freeze_sha256":successor_generation["source_freeze_sha256"],
                          "build_manifest_sha256":successor_generation["build_manifest_sha256"],
                          "deployment_index_sha256":idx_ref["sha256"]},
        "successor":{"source_freeze_sha256":successor_generation["source_freeze_sha256"],
                     "build_manifest_sha256":successor_generation["build_manifest_sha256"],
                     "deployment_index_sha256":idx_ref["sha256"]},
        "proof_refs": _unique_refs(source_binding.get("proof_refs",[])+[source_review_ref,candidate_ref,review_ref,activation_ref,restart_ref,idx_ref]),
        "campaign_admission":False,"deployment_authorized":False,"scientific_qualification_reuse":False}
