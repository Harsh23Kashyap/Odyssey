"""Isolated gate candidate for a native-qualified readiness controller epoch.

The legacy 7b316->34dd native transition remains immutable. This gate requires a
separately reviewed pre-successor authority and proves exact source deltas,
unchanged qualified native artifacts, and the actual current deployment.
"""
from __future__ import annotations
import hashlib, importlib.util, json, re
from pathlib import Path, PurePosixPath

AUTHORITY_PATH = "evidence/qualification/readiness-budget-epoch-v1/native-epoch-successor-v1/model-cap-batched-transition-v1/native-transition-authority-v6.json"
CANDIDATE_PATH = "evidence/qualification/readiness-budget-epoch-v1/native-epoch-successor-v1/model-cap-batched-transition-v1/source-transition-candidate-v6.json"
REVIEW_PATH = "evidence/qualification/readiness-budget-epoch-v1/native-epoch-successor-v1/model-cap-batched-transition-v1/source-transition-root-review-v6.json"
READINESS_CANDIDATE_PATH = "evidence/qualification/readiness-budget-epoch-v1/native-epoch-successor-v1/candidate.json"
READINESS_REVIEW_PATH = "evidence/qualification/readiness-budget-epoch-v1/native-epoch-successor-v1/root-review-v1.json"
READINESS_ACTIVATION_PATH = "evidence/qualification/readiness-budget-epoch-v1/native-epoch-successor-v1/activation-v1.json"
AUTHORITY_SHA256="f3acc167b7bf6e3539815b6fc6c45568978ca9d15c3aa1c0bf6460fd84fc8dc4"
OLD_GATE_PATH = "evidence/qualification/bounded-async-chunk-commit-v1/post-phase-b-admission-audit-v1/native-readiness-epoch-v1/prior-qualified-gate-v1.py"
OLD_GATE_SHA256 = "6e73d71bb42bbf4a3d406c1fda91e2084d80b0f5f1f7d8b7427858cfbb30bd9c"
PARENT_FREEZE_SHA256 = "7b316c7d04ca2a7cc6ae1fe656ec9a4176aff6c481116c3e14ab06d883482e5d"
PARENT_BUILD_SHA256 = "4dcfc75e032868568a72e37f04247dacb9c52db8e90602a9c08f9483e6725f17"
ACTIVE_FREEZE_SHA256 = "34dd29747ac0b9a93fa31ea5a7075d32fb61881d6bfde5a4bbdf8a89d3deab4d"
ACTIVE_BUILD_SHA256 = "f834bf5bb8bafb006312251e60f827c6ed0d1289769b7c584b80cef862de125f"
ACTIVE_INDEX_SHA256 = "b3987cc20802f4afcccd161dfcc1538d2a5f44732d4a035569b640e3c740d80d"

SOURCE16_AUTHORITY_PATH = "evidence/qualification/readiness-budget-epoch-v1/native-epoch-successor-v1/model-cap-batched-transition-v1/native-transition-authority-v5.json"
SOURCE16_CANDIDATE_PATH = "evidence/qualification/readiness-budget-epoch-v1/native-epoch-successor-v1/model-cap-batched-transition-v1/source-transition-candidate-v5.json"
SOURCE16_REVIEW_PATH = "evidence/qualification/readiness-budget-epoch-v1/native-epoch-successor-v1/model-cap-batched-transition-v1/source-transition-root-review-v5.json"
SOURCE16_MANIFEST_PATH = "evidence/qualification/readiness-budget-epoch-v1/native-epoch-successor-v1/controller-config-native-bridge-v1/issued-source-sixteen-v5/manifest.json"
SOURCE16_GATE_PATH = "evidence/qualification/readiness-budget-epoch-v1/native-epoch-successor-v1/controller-config-native-bridge-v1/issued-source-sixteen-v5/staged/python/current_native_qualification_transition.py"
SOURCE16_AUTHORITY_SHA256 = "12fed5feae311cbf2f45a78c0e29c1541b301a0a06a8e140e062f8a7e7250322"
SOURCE16_CANDIDATE_SHA256 = "e859d1dfef0d1e2081ec3b3880c3f280008e181defdc133c1dcd72818220cae7"
SOURCE16_REVIEW_SHA256 = "99b3379b3c77536dc319bd2f094fea8a863df934a54de265a100c1a76c9d7242"
SOURCE16_MANIFEST_SHA256 = "67a8aa8fb418345d8a990d97f623c9a3cb907662f7549180d63a3c328d8878b4"
SOURCE16_GATE_SHA256 = "37dbb7d186312673933d751d9de574ecd8fa129aa46285edd5501e125a614058"
CAP_V1_DIR = "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-q3-sf2-n1-v1"
CAP_V1_CANDIDATE_SHA256 = "d696d5a8b621057a2c522abf02e2685fc1a61bc81f28fc87eddf2301cd0ba3b9"
CAP_V1_OWNER_CONSENT_SHA256 = "b180f6232e1c4c637b39df5228061dfcc6c4115668f6fcb5dda18d63e5073bef"
CAP_V1_REVIEW_SHA256 = "9e406220ac36e8db685d806adf33984279385ac927981c7cd591622e2ea190a1"
CAP_V1_ACTIVATION_SHA256 = "6b4d4c8f511ee1b79122ae730f662887db0bfdb4e01b49d7954b386ffce4719b"
CAP_V1_APPROVAL_ID = "q3-sf2-n1-plus-two-20261106-call-1a4931a9"
CAP_V1_CALL_ID = "call_1a4931a90f07419ba05b739a20d3f6e3"
CURRENT_FREEZE_SHA256 = "551bea9dfff1b32bdbfe7fe1531cb9009a4797bcb40563885949c106c588a4b0"
CURRENT_BUILD_SHA256 = "e2a178a23c76b881cfd607a17c5a8d742ef9e7222ff8b79c5bbd5b83d15e0cfb"
CURRENT_INDEX_SHA256 = "38551cf73f56fa5ca0079f0758e899ae5848d8bbfadd10ce49afccd0629677a0"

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
            if RUNTIME99_USE_PARENT_GATE_SNAPSHOT:
                # Historical parent-chain replay must use the exact archived
                # successor gate bytes named by its after-row.  The live gate
                # is the new controller successor after materialization.
                after_row=after.get(p)
                need(isinstance(after_row,dict) and type(after_row.get("bytes")) is int
                     and isinstance(after_row.get("sha256"),str),"PARENT_GATE_AFTER_ROW")
                gate_ref={"path":"evidence/source/objects/"+after_row["sha256"],
                          "bytes":after_row["bytes"],"sha256":after_row["sha256"]}
                raw=read_ref(root,gate_ref,256*MIB)
            else:
                gate=(Path(root)/p)
                raw=gate.read_bytes()
            need(len(raw)==declared["bytes"]==after[p]["bytes"],f"NORMALIZED_GATE_BYTES:{len(raw)}:{declared['bytes']}:{after[p]['bytes']}")
            need(sha(raw)==after[p]["sha256"],"NORMALIZED_GATE_RAW_SHA")
            need(normalized_gate_sha256(raw)==declared["normalized_sha256"],"NORMALIZED_GATE_PATCH")
        else:
            need(declared==after.get(p),"PATCH_AFTER_NOT_DERIVED:"+p)
        need(row["after"] is not None,"PATCH_REMOVAL:"+p)
    return actual

def exact_delta_from_snapshot(before, after, patches, root, gate_ref):
    """Validate a historical normalized gate patch using its pinned staged bytes."""
    need(isinstance(patches,dict) and patches,"PATCHES_REQUIRED")
    actual=sorted(path for path in set(before)|set(after) if before.get(path)!=after.get(path))
    need(actual==sorted(patches),"PATCH_SET_NOT_EXACT")
    gate_raw=read_ref(root,gate_ref,256*MIB)
    for path,row in patches.items():
        need(isinstance(row,dict) and set(row)=={"before","after"},"PATCH_SHAPE")
        need(row["before"]==before.get(path),"PATCH_BEFORE_NOT_DERIVED:"+path)
        declared=row["after"]
        if isinstance(declared,dict) and set(declared)=={"bytes","normalized_sha256"}:
            need(path=="python/current_native_qualification_transition.py" and len(gate_raw)==declared["bytes"]==after[path]["bytes"]
                 and normalized_gate_sha256(gate_raw)==declared["normalized_sha256"],"HISTORICAL_GATE_PATCH")
        else:
            need(declared==after.get(path),"PATCH_AFTER_NOT_DERIVED:"+path)
    return actual

def verify_changed_source_bytes(root, paths, after_rows, *, source_objects=False):
    """Verify changed bytes live, or from the immutable content-addressed source CAS.

    Parent-chain replay may run after a reviewed successor has been materialized,
    so its predecessor rows must be checked against their retained source objects.
    New successor rows continue to use the live path by default.
    """
    source_objects = source_objects or RUNTIME99_VERIFY_PARENT_SOURCE_OBJECTS
    for relative in paths:
        expected = after_rows.get(relative)
        need(isinstance(expected, dict), "CHANGED_SOURCE_ROW_MISSING:" + relative)
        ref = {"path": ("evidence/source/objects/" + expected["sha256"] if source_objects else relative),
               "bytes": expected["bytes"], "sha256": expected["sha256"]}
        try:
            hash_ref(root, ref, 256 * MIB)
        except TransitionError as exc:
            reason = "PARENT_SOURCE_OBJECT_BYTES:" if source_objects else "SUCCESSOR_CHANGED_SOURCE_BYTES:"
            raise TransitionError(reason + relative) from exc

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
        "readiness_epoch_controller_patches","cumulative_controller_patches",
        "source16_authority_ref","source16_candidate_ref","source16_review_ref","source16_manifest_ref","source16_gate_ref","owner_cap_chain","owner_cap_scope"}
    need(set(doc)==expected_keys,"AUTHORITY_FIELDS")
    need(not ({"successor_freeze","successor_build","successor_freeze_sha256","successor_build_sha256"}&set(doc)),
         "AUTHORITY_CYCLE")
    expected_cap_refs={
        "candidate_ref":{"path":CAP_V1_DIR+"/candidate.json","sha256":CAP_V1_CANDIDATE_SHA256},
        "owner_consent_ref":{"path":CAP_V1_DIR+"/owner-consent.json","sha256":CAP_V1_OWNER_CONSENT_SHA256},
        "root_review_ref":{"path":CAP_V1_DIR+"/root-review.json","sha256":CAP_V1_REVIEW_SHA256},
        "activation_ref":{"path":CAP_V1_DIR+"/activation.json","sha256":CAP_V1_ACTIVATION_SHA256},
    }
    need(isinstance(doc.get("owner_cap_chain"),dict) and set(doc["owner_cap_chain"])==set(expected_cap_refs),"CAP_AUTHORITY_CHAIN_SHAPE")
    for key,expected in expected_cap_refs.items():
        need(isinstance(doc["owner_cap_chain"][key],dict)
             and doc["owner_cap_chain"][key].get("path")==expected["path"]
             and doc["owner_cap_chain"][key].get("sha256")==expected["sha256"],"CAP_AUTHORITY_CHAIN_REF:"+key)
    need(doc.get("owner_cap_scope")=={"cell_id":"Q3-sf2-m10240-n1","old_absolute_cap":7,"new_absolute_cap":9,
         "additional_attempts":2,"shared_ceiling":231,"global_ceiling":15584,
         "all_prior_dispatches_remain_charged":True,"dispatch_refunds":False,"other_cells_unchanged":True},"CAP_AUTHORITY_SCOPE")
    if RUNTIME99_USE_PARENT_GATE_SNAPSHOT:
        gate=root/RUNTIME99_PARENT_GATE_SNAPSHOT_REL
        need(gate.is_file() and not gate.is_symlink(),"PARENT_GATE_SNAPSHOT_MISSING")
    else:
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
    mod=importlib.util.module_from_spec(spec)
    exec(compile(raw,str(p),"exec"),mod.__dict__)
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

def _verify_approved_cell_cap_v1(root, source16_manifest, authority_cap_chain):
    """Revalidate exact owner consent and reviewed activation against source16 bodies."""
    name_to_key={"candidate.json":"candidate_ref","owner-consent.json":"owner_consent_ref",
                 "root-review.json":"root_review_ref","activation.json":"activation_ref"}
    expected_docs={"candidate.json":CAP_V1_CANDIDATE_SHA256,"owner-consent.json":CAP_V1_OWNER_CONSENT_SHA256,
                   "root-review.json":CAP_V1_REVIEW_SHA256,"activation.json":CAP_V1_ACTIVATION_SHA256}
    refs=[]; raw_docs={}
    for name,digest in expected_docs.items():
        ref=authority_cap_chain.get(name_to_key[name])
        need(isinstance(ref,dict) and ref.get("path")==CAP_V1_DIR+"/"+name and ref.get("sha256")==digest,
             "CELL_CAP_V1_DOC_PIN:"+name)
        raw=read_ref(root,ref,256*1024)
        refs.append(ref);raw_docs[name]=raw
    rows={row["path"]:row for row in source16_manifest["files"]}
    module_row=rows.get("python/readiness_cell_cap_extension.py")
    need(isinstance(module_row,dict),"CELL_CAP_V1_MODULE_ROW")
    module_path=root/module_row["after"]["path"]
    module_raw=read_ref(root,{"path":module_row["after"]["path"],"bytes":module_row["after"]["bytes"],"sha256":module_row["after"]["sha256"]},256*1024)
    need(sha(module_raw)=="7a05511ddc1a0620a5a26ec5fe1741fd7cefe3ea1e2f34e2cd37eaa00a92e183","CELL_CAP_V1_MODULE_SHA")
    spec=importlib.util.spec_from_file_location("approved_cell_cap_extension_v1",module_path)
    need(spec and spec.loader,"CELL_CAP_V1_IMPORT")
    capmod=importlib.util.module_from_spec(spec)
    exec(compile(module_raw,str(module_path),"exec"),capmod.__dict__)
    original_read=capmod._read
    def staged_read(root_arg,rel,limit=256*1024):
        if rel=="python/budget_policy.py":
            return read_ref(root,{"path":"Q/source-seventeen-v1/immutable-predecessors/6130423f649d79c34faeb071c686effa243c2a70e44f54bd508871b138198f26.py",
                                  "bytes":40440,"sha256":"6130423f649d79c34faeb071c686effa243c2a70e44f54bd508871b138198f26"},limit)
        row=rows.get(rel)
        if row is None:
            return original_read(root_arg,rel,limit)
        return read_ref(root,{"path":row["after"]["path"],"bytes":row["after"]["bytes"],"sha256":row["after"]["sha256"]},limit)
    capmod._read=staged_read
    candidate_raw=raw_docs["candidate.json"]
    consent=json.loads(raw_docs["owner-consent.json"])
    need(consent.get("approval_id")==CAP_V1_APPROVAL_ID and consent.get("approval_source")=={
        "answer":"Approve up to 2 additional attempts for this cell","approved_date":"2026-11-06",
        "call_id":CAP_V1_CALL_ID,"question_scope":"Q3/SF2/10240 MB/N1 only; absolute cap7 to9; shared231/global15584 unchanged; all previous dispatches remain charged","response_index":0},"CELL_CAP_V1_OWNER_APPROVAL")
    contract=json.loads(original_read(root,"python/readiness_budget_epoch_contract.json",2*MIB))
    base=contract["scope"]["baseline_current_campaign_dispatches"]
    current={cell:count+2 for cell,count in base.items()}
    prior_doc=json.loads(original_read(root,"python/readiness_cell_cap_amendment.json",128*1024))
    prior={row["cell_id"]:row["new_cell_cap"] for row in prior_doc.get("cells",[])}
    config=json.loads(original_read(root,"config/campaign.json",2*MIB))
    proposed=capmod.apply_readiness_cell_cap_extension(root,config,current,prior)
    need(proposed.get("Q3-sf2-m10240-n1")==9 and len(proposed)==40
         and {key:value for key,value in proposed.items() if key!="Q3-sf2-m10240-n1"}==
             {key:value for key,value in current.items() if key!="Q3-sf2-m10240-n1"},"CELL_CAP_V1_LIMITS")
    need(contract.get("scope",{}).get("shared_ceiling_after")==231
         and contract.get("scope",{}).get("global_attempt_ceiling_after")==15584,"CELL_CAP_V1_SHARED_GLOBAL")
    return refs,proposed

def _verify_source16_link(root, authority, native, native_result, archive, allocation):
    """Replay the reviewed 34dd->551 source delta from pinned v5 artifacts."""
    expected_source16 = {
        "source16_authority_ref": (SOURCE16_AUTHORITY_PATH,SOURCE16_AUTHORITY_SHA256),
        "source16_candidate_ref": (SOURCE16_CANDIDATE_PATH,SOURCE16_CANDIDATE_SHA256),
        "source16_review_ref": (SOURCE16_REVIEW_PATH,SOURCE16_REVIEW_SHA256),
        "source16_manifest_ref": (SOURCE16_MANIFEST_PATH,SOURCE16_MANIFEST_SHA256),
        "source16_gate_ref": (SOURCE16_GATE_PATH,SOURCE16_GATE_SHA256),
    }
    for key, (expected_path,expected_sha) in expected_source16.items():
        need(isinstance(authority.get(key),dict) and authority[key].get("path")==expected_path
             and authority[key].get("sha256")==expected_sha,"SOURCE16_PINNED_REF:"+key)
    aref=authority["source16_authority_ref"]
    cref=authority["source16_candidate_ref"]
    rref=authority["source16_review_ref"]
    mref=authority["source16_manifest_ref"]
    gref=authority["source16_gate_ref"]
    a16=read_json(root,aref,2*MIB); c16=read_json(root,cref,2*MIB)
    r16=read_json(root,rref,2*MIB); m16=read_json(root,mref,2*MIB)
    gate_raw=read_ref(root,gref,256*1024)
    need(sha(gate_raw)==SOURCE16_GATE_SHA256,"SOURCE16_GATE_SHA")
    need(normalized_gate_sha256(gate_raw)==a16.get("normalized_gate_sha256"),"SOURCE16_GATE_AUTHORITY_PIN")
    need(a16.get("status")=="ROOT_APPROVED_NATIVE_READINESS_EPOCH_AUTHORITY"
         and a16.get("schema")=="native-qualified-readiness-epoch-authority-v1","SOURCE16_AUTHORITY_STATUS")
    need(c16.get("status")=="READY_FOR_ROOT_SOURCE_TRANSITION_REVIEW"
         and c16.get("schema")=="native-readiness-epoch-source-transition-candidate-v1"
         and c16.get("campaign_admission") is False and c16.get("deployment_authorized") is False
         and c16.get("scientific_qualification_reuse") is False,"SOURCE16_CANDIDATE_STATUS")
    need(r16.get("status")=="ROOT_REVIEWED_NATIVE_READINESS_SOURCE_TRANSITION"
         and r16.get("schema")=="native-readiness-epoch-source-review-v1"
         and r16.get("candidate_ref")==cref and r16.get("authority_sha256")==aref["sha256"]
         and r16.get("campaign_admission") is False and r16.get("deployment_authorized") is False
         and r16.get("scientific_qualification_reuse") is False,"SOURCE16_REVIEW_BINDING")
    need(m16.get("status")=="ROOT_ISSUED_SIXTEEN_SOURCE_PINNED_NOT_INSTALLED"
         and m16.get("authority_sha256")==aref["sha256"] and len(m16.get("files",[]))==16,"SOURCE16_MANIFEST_STATUS")
    cap_refs,approved_caps=_verify_approved_cell_cap_v1(root,m16,authority["owner_cap_chain"])
    need(approved_caps.get("Q3-sf2-m10240-n1")==9,"APPROVED_CELL_CAP_NOT_PROVEN")
    refs=c16.get("refs",{})
    need(a16.get("parent_native_authority")==authority.get("parent_native_authority")
         and a16.get("parent_transition_review")==authority.get("parent_transition_review")
         and a16.get("original_budget_contract")==authority.get("original_budget_contract")
         and a16.get("original_budget_approval")==authority.get("original_budget_approval")
         and a16.get("approved_scope")==authority.get("approved_scope"),"SOURCE16_PARENT_AND_BUDGET")
    need(c16.get("active_generation")==a16.get("active_generation")
         and c16.get("deployment_identity")==a16.get("deployment_identity"),"SOURCE16_DEPLOYMENT")
    need(refs.get("active_freeze")==a16.get("active_freeze")
         and refs.get("active_build")==a16.get("active_build")
         and refs.get("active_index")==a16.get("active_index")
         and refs.get("successor_freeze")==r16.get("successor_freeze_ref")
         and refs.get("successor_build")==r16.get("successor_build_ref"),"SOURCE16_REFS")
    need(refs["active_freeze"]["sha256"]==ACTIVE_FREEZE_SHA256
         and refs["active_build"]["sha256"]==ACTIVE_BUILD_SHA256
         and refs["active_index"]["sha256"]==ACTIVE_INDEX_SHA256
         and refs["successor_freeze"].get("path")=="evidence/source/freeze.json"
         and refs["successor_freeze"]["sha256"]==CURRENT_FREEZE_SHA256
         and refs["successor_build"].get("path")=="evidence/build/manifest.json"
         and refs["successor_build"]["sha256"]==CURRENT_BUILD_SHA256,"SOURCE16_GENERATION_LINK")
    need(r16.get("successor_freeze_ref")==refs["successor_freeze"]
         and r16.get("successor_build_ref")==refs["successor_build"]
         and r16.get("candidate_ref")==cref and r16.get("authority_sha256")==aref["sha256"],"SOURCE16_REVIEW_SUCCESSOR")
    validate_deployment(root,refs["active_index"],a16["active_generation"])
    # Check first native-qualified link using the immutable source16 parent (34dd).
    parent_ref=a16["parent_native_authority"]
    p_auth=read_json(root,parent_ref,2*MIB)
    old_review=read_json(root,a16["parent_transition_review"],2*MIB)
    old_freeze=read_json(root,p_auth["parent_freeze"],32*MIB)
    mid_ref=old_review["successor_freeze"]
    mid_freeze=read_json(root,{"path":"evidence/source/objects/"+ACTIVE_FREEZE_SHA256,
                               "bytes":refs["active_freeze"]["bytes"],"sha256":ACTIVE_FREEZE_SHA256},32*MIB)
    final_freeze=read_json(root,authority["active_freeze"],32*MIB)
    need(refs["successor_freeze"]["bytes"]==authority["active_freeze"]["bytes"]
         and refs["successor_build"]["bytes"]==12278,"SOURCE16_GENERATION_BYTES")
    expected_current_refs={
        "active_freeze":{"path":"Q/source-seventeen-v1/immutable-predecessors/"+CURRENT_FREEZE_SHA256+".json","bytes":authority["active_freeze"]["bytes"],"sha256":CURRENT_FREEZE_SHA256},
        "active_build":{"path":"Q/source-seventeen-v1/immutable-predecessors/"+CURRENT_BUILD_SHA256+".json","bytes":12278,"sha256":CURRENT_BUILD_SHA256},
        "active_index":{"path":"Q/source-seventeen-v1/immutable-predecessors/"+CURRENT_INDEX_SHA256+".json","bytes":13755,"sha256":CURRENT_INDEX_SHA256},
    }
    for name,expected_ref in expected_current_refs.items():
        need(authority.get(name)==expected_ref,"CURRENT_551_REF:"+name)
        hash_ref(root,expected_ref,32*MIB)
    current_index=validate_deployment(root,authority["active_index"],authority["active_generation"])
    need(authority["active_generation"].get("source_freeze_sha256")==CURRENT_FREEZE_SHA256
         and authority["active_generation"].get("build_manifest_sha256")==CURRENT_BUILD_SHA256
         and current_index.get("generation")==authority["active_generation"],"CURRENT_551_GENERATION")
    pmap=source_rows(old_freeze); midmap=source_rows(mid_freeze); fmap=source_rows(final_freeze)
    # v5's immutable review must bind the 7b->551 composition, while its authority
    # separately proves the 34dd->551 patch. Exact path/value equality is derived.
    need(a16.get("parent_native_authority")==authority.get("parent_native_authority")
         and a16.get("parent_transition_review")==authority.get("parent_transition_review"),"SOURCE16_ORIGINAL_PARENT")
    # The original v1 gate still verifies its qualified 7b->34dd proof and native artifacts.
    v1_authority=dict(authority); v1_authority["active_source_map_sha256"]=a16["active_source_map_sha256"]
    v1_gate,v1_authority_doc,v1_review,parent_build,mid_build=verify_immutable_parent_chain(root,v1_authority,
        {"path":"evidence/source/objects/"+ACTIVE_FREEZE_SHA256,"bytes":refs["active_freeze"]["bytes"],"sha256":ACTIVE_FREEZE_SHA256},
        refs["active_build"],native,native_result,archive,allocation)
    # Verify the reviewed source16 build rekey into the 551 source snapshot.
    expected_551_build=dict(mid_build)
    expected_551_build["source_freeze_sha256"]=CURRENT_FREEZE_SHA256
    expected_551_build["previous_build_manifest_sha256"]=ACTIVE_BUILD_SHA256
    expected_551_build["controller_transition"]={"authority_sha256":aref["sha256"],"parent_build_sha256":ACTIVE_BUILD_SHA256}
    current_source16_build=read_json(root,{"path":"Q/source-seventeen-v1/immutable-predecessors/"+CURRENT_BUILD_SHA256+".json",
        "bytes":refs["successor_build"]["bytes"],"sha256":CURRENT_BUILD_SHA256},2*MIB)
    need(current_source16_build==expected_551_build,"SOURCE16_BUILD_REKEY")
    # Replay source16's exact 34dd->551 and cumulative 7b->551 path maps.
    manifest_rows={r["path"]:r for r in m16["files"]}
    need(len(manifest_rows)==16,"SOURCE16_MANIFEST_ROW_COUNT")
    gate_row=manifest_rows.get("python/current_native_qualification_transition.py")
    need(isinstance(gate_row,dict),"SOURCE16_GATE_ROW")
    staged_gate_ref={"path":gate_row["after"]["path"],"bytes":gate_row["after"]["bytes"],"sha256":gate_row["after"]["sha256"]}
    delta16=exact_delta_from_snapshot(midmap,fmap,a16["readiness_epoch_controller_patches"],root,staged_gate_ref)
    cumulative16=exact_delta_from_snapshot(pmap,fmap,a16["cumulative_controller_patches"],root,staged_gate_ref)
    old_rows={}
    for path,row in old_review["controller_patches"].items():
        before=row.get("before"); after=row.get("after")
        old_rows[path]={"before":None if before is None else {"bytes":before[0],"sha256":before[1]},
                        "after":{"bytes":after[0],"sha256":after[1]}}
    olddelta=exact_delta(pmap,midmap,old_rows,root)
    need(sorted(set(olddelta)|set(delta16))==cumulative16,"SOURCE16_DELTA_COMPOSITION")
    need(set(manifest_rows)==set(cumulative16),"SOURCE16_MANIFEST_PATHSET")
    for path,row in manifest_rows.items():
        declared=a16["cumulative_controller_patches"][path]["after"]
        need(row["after"]["bytes"]==fmap[path]["bytes"] and row["after"]["sha256"]==fmap[path]["sha256"],"SOURCE16_STAGED_ROW:"+path)
        if path=="python/current_native_qualification_transition.py":
            staged=read_ref(root,{"path":row["after"]["path"],"bytes":row["after"]["bytes"],"sha256":row["after"]["sha256"]},256*1024)
            need(declared=={"bytes":len(staged),"normalized_sha256":normalized_gate_sha256(staged)},"SOURCE16_GATE_PATCH")
        else:
            need(declared==fmap[path],"SOURCE16_PATCH_AFTER:"+path)
    need(authority["active_source_map_sha256"]==source_map_sha256(fmap),"CURRENT_SOURCE_MAP")
    need(source_map_sha256(midmap)==a16["active_source_map_sha256"],"SOURCE16_ACTIVE_MAP")
    need(source_map_sha256(pmap)==authority["qualified_parent_source_map_sha256"],"ORIGINAL_PARENT_MAP")
    return p_auth,old_review,parent_build,mid_build,old_freeze,mid_freeze,final_freeze,pmap,midmap,fmap,cumulative16,delta16,cap_refs

def _verify_source_transition_candidate(root, allocation, candidate_ref):
    """Verify source17 as a narrowly reviewed continuation; no admission or writes."""
    root=Path(root).resolve()
    authority=load_authority(root)
    candidate=read_json(root,candidate_ref,2*MIB)
    need(candidate.get("schema")=="native-readiness-epoch-source-transition-candidate-v1"
         and candidate.get("status")=="READY_FOR_ROOT_SOURCE_TRANSITION_REVIEW","CANDIDATE_STATUS")
    for f in ("campaign_admission","deployment_authorized","scientific_qualification_reuse"):
        need(candidate.get(f) is False,"CANDIDATE_AUTH_FLAG:"+f)
    refs=candidate.get("refs"); need(isinstance(refs,dict),"CANDIDATE_REFS")
    required=("contract","approval","qualified_native_receipt","native_result","full_archive","active_freeze","active_build","active_index","successor_freeze","successor_build")
    need(all(k in refs for k in required),"CANDIDATE_REF_MISSING")
    contract=read_json(root,refs["contract"],2*MIB); approval=read_json(root,refs["approval"],1*MIB)
    need(refs["contract"]["sha256"]==authority["original_budget_contract"]["sha256"] and refs["approval"]["sha256"]==authority["original_budget_approval"]["sha256"],"ORIGINAL_APPROVAL_BYTES")
    need(contract.get("scope")==authority["approved_scope"]
         and approval.get("scope")=={
             "additional_limit_per_cell":2,"additional_shared_readiness_attempts":50,
             "cell_count":40,"global_attempt_ceiling":15584,
             "other_allocations_unchanged":True,"preserve_prior_charges":True,
             "shared_readiness_ceiling_after":231,"shared_readiness_ceiling_before":181
         }
         and approval.get("status")=="USER_APPROVED_RECORDED"
         and approval.get("cryptographic_consent_claimed") is False,"APPROVED_SCOPE_BINDING")
    need(contract.get("generation",{}).get("source_freeze_sha256")=="0f600b9cf95860030e78cbe7e6185b48375ae82c8960982322393a0e19f6c039"
         and contract.get("generation",{}).get("build_manifest_sha256")=="0e6407e2ea1166faad0e02eae50fda4177fc3460cc875f6a9ec7d57e12c01715","ORIGINAL_BUDGET_BASELINE")
    scope=contract.get("scope",{})
    need(scope.get("shared_ceiling_after")==231 and scope.get("max_new_build_dispatches")==80
         and scope.get("max_additional_per_cell")==2 and scope.get("global_attempt_ceiling_before")==15584
         and scope.get("global_attempt_ceiling_after")==15584,"APPROVED_CAPS_CHANGED")
    native=read_json(root,refs["qualified_native_receipt"],2*MIB); native_result=read_json(root,refs["native_result"],2*MIB); archive=read_json(root,refs["full_archive"],4*MIB)
    need(native.get("status")=="ROOT_REVIEWED_NATIVE_V3_QUALIFIED" and native.get("source_freeze_sha256")==PARENT_FREEZE_SHA256 and native.get("build_manifest_sha256")==PARENT_BUILD_SHA256 and native.get("verifier_result_sha256")==refs["native_result"]["sha256"] and native.get("full_archive_closure_sha256")==refs["full_archive"]["sha256"],"QUALIFIED_NATIVE_CHAIN")
    need(native_result.get("status")=="READY_FOR_INDEPENDENT_REVIEW_NOT_ADMISSION" and not native_result.get("pending_categories") and archive.get("status")=="ALL_EIGHT_RAW_ARCHIVES_FULL_S3_READBACK_VERIFIED" and archive.get("artifact_count")==8 and archive.get("campaign_admission") is False and archive.get("lambda_invoked") is False,"QUALIFICATION_OR_ARCHIVE_INCOMPLETE")
    need(all(isinstance(x,str) for x in allocation.get("requested_scope",[]))
         and allocation.get("contract_id")==native.get("contract_id")
         and set(allocation["requested_scope"])<=set(native.get("covered_scope",[])),"NATIVE_SCOPE")
    # Validate original qualified 7b->34dd and reviewed source16 34dd->551 before current 551->17.
    (p_auth,old_review,parent_build,mid_build,parent_freeze,mid_freeze,active_freeze,
     pmap,midmap,active_map,source16_cumulative,source16_delta,cap_refs) = _verify_source16_link(
         root,authority,native,native_result,archive,allocation)
    active_build=read_json(root,refs["active_build"],2*MIB); successor_freeze=read_json(root,refs["successor_freeze"],32*MIB); successor_build=read_json(root,refs["successor_build"],2*MIB)
    need(refs["active_freeze"]==authority["active_freeze"] and refs["active_build"]==authority["active_build"] and refs["active_index"]==authority["active_index"],"ACTIVE_AUTHORITY_REFS")
    need(refs["active_freeze"]["sha256"]==CURRENT_FREEZE_SHA256 and refs["active_build"]["sha256"]==CURRENT_BUILD_SHA256 and refs["active_index"]["sha256"]==CURRENT_INDEX_SHA256,"CURRENT_NATIVE_PARENT_CAS")
    need(source_map_sha256(active_map)==authority["active_source_map_sha256"],"ACTIVE_SOURCE_MAP")
    need(candidate.get("active_generation")==authority["active_generation"] and candidate.get("deployment_identity")==authority["deployment_identity"],"ACTIVE_DEPLOYMENT_BINDING")
    current_index=validate_deployment(root,refs["active_index"],authority["active_generation"])
    current_rows=[row for row in current_index["functions"] if row.get("memory_mb")==10240]
    need(len(current_rows)==1 and current_rows[0].get("function_name")==authority["deployment_identity"].get("function_name")
         and current_rows[0].get("version")==authority["deployment_identity"].get("version")
         and current_rows[0].get("package_sha256")==authority["deployment_identity"].get("package_sha256"),"CURRENT_DEPLOYMENT_IDENTITY")
    need(refs["contract"]==authority["original_budget_contract"] and refs["approval"]==authority["original_budget_approval"],"BUDGET_AUTHORITY_REFS")
    need(refs["qualified_native_receipt"]==p_auth["native_v3_qualification"]
         and refs["native_result"]==p_auth["native_v3_verifier_result"]
         and refs["full_archive"]==p_auth["full_archive_closure"],"NATIVE_PROOF_REFS")
    successor_map=source_rows(successor_freeze)
    new_delta=exact_delta(active_map,successor_map,authority["readiness_epoch_controller_patches"],root)
    cumulative=authority["cumulative_controller_patches"]
    cumulative_delta=exact_delta(pmap,successor_map,cumulative,root)
    need(sorted(set(source16_cumulative)|set(new_delta))==cumulative_delta,"CUMULATIVE_DELTA_COMPOSITION")
    verify_changed_source_bytes(root,cumulative_delta,successor_map)
    for p in active_map:
        if p not in authority["readiness_epoch_controller_patches"]:
            need(active_map[p]==successor_map.get(p),"UNDECLARED_SUCCESSOR_CHANGE:"+p)
    validate_native_bytes(parent_build,active_build,successor_build)
    expected=dict(active_build); expected["source_freeze_sha256"]=refs["successor_freeze"]["sha256"]; expected["previous_build_manifest_sha256"]=CURRENT_BUILD_SHA256
    expected["controller_transition"]={"authority_sha256":AUTHORITY_SHA256,"parent_build_sha256":CURRENT_BUILD_SHA256}
    need(successor_build==expected,"SUCCESSOR_BUILD_NOT_EXACT_REKEY")
    need(authority["deployment_identity"].get("memory_mb")==10240 and authority["deployment_identity"].get("source_freeze_sha256")==CURRENT_FREEZE_SHA256 and authority["deployment_identity"].get("build_manifest_sha256")==CURRENT_BUILD_SHA256,"CURRENT_10G_ROW")
    return {"status":"NATIVE_QUALIFIED_READINESS_EPOCH_TRANSITION_VERIFIED_NOT_ADMISSION","qualified_parent":{"source_freeze_sha256":PARENT_FREEZE_SHA256,"build_manifest_sha256":PARENT_BUILD_SHA256},"active_current":{"source_freeze_sha256":CURRENT_FREEZE_SHA256,"build_manifest_sha256":CURRENT_BUILD_SHA256,"deployment_index_sha256":CURRENT_INDEX_SHA256},"successor":{"source_freeze_sha256":refs["successor_freeze"]["sha256"],"build_manifest_sha256":refs["successor_build"]["sha256"]},"changed_paths":cumulative_delta,"native_artifacts":{field:active_build[field] for field in NATIVE_FIELDS},"scientific_qualification_reuse":False,"campaign_admission":False,"deployment_authorized":False,"proof_refs":_unique_refs([candidate_ref,refs["contract"],refs["approval"],refs["qualified_native_receipt"],refs["native_result"],refs["full_archive"],refs["active_freeze"],refs["active_build"],refs["active_index"],refs["successor_freeze"],refs["successor_build"],_ref_for(root,AUTHORITY_PATH),_ref_for(root,OLD_GATE_PATH),authority["parent_native_authority"],authority["parent_transition_review"],authority["source16_authority_ref"],authority["source16_candidate_ref"],authority["source16_review_ref"],authority["source16_manifest_ref"],authority["source16_gate_ref"],*cap_refs,refs["qualified_native_receipt"],refs["native_result"],refs["full_archive"]])}


def _ref_for(root, path):
    p=root/path
    need(p.is_file() and not p.is_symlink(),"REQUIRED_REVIEW_FILE_MISSING:"+path)
    raw=p.read_bytes()
    return {"path":path,"bytes":len(raw),"sha256":sha(raw)}

def _verify_parent_551_to_runtime99(root, allocation):
    """Unchanged v6 chain: immutable qualified native parent through runtime99."""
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
    binding["proof_refs"]=_unique_refs(binding.get("proof_refs",[])+[review_ref])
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


# A second, explicit source-transition branch.  It is selected only by the
# fixed runtime99 candidate path; invalid or incomplete documents never fall
# through to the historical 551->99 verifier.
RUNTIME99_SOURCE_DIR = "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/controller-runtime99-cohort-observer-v1"
RUNTIME99_SOURCE_CANDIDATE_PATH = "Q/recorder-backpressure-review-20261109-v1/activation-v11/source-transition/source-transition-candidate-v11.json"
RUNTIME99_SOURCE_REVIEW_PATH = "Q/recorder-backpressure-review-20261109-v1/activation-v11/source-transition/source-transition-root-review-v11.json"
RUNTIME99_SOURCE_CONTRACT_PATH = "Q/recorder-backpressure-review-20261109-v1/activation-v11/source-transition/source-contract-candidate-v11.json"
RUNTIME99_SOURCE_AUTHORITY_SHA256="04b191fc73598a2cc0a36622abebe154d33223b6b3f701a5c2e8c44f1e4708d3"
RUNTIME99_PARENT_GATE_SNAPSHOT_REL = "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/controller-runtime99-bridge-candidate-v2/history/current_native_qualification_transition-parent99.py"
RUNTIME99_PARENT_GATE_SNAPSHOT_BYTES = 51223
RUNTIME99_PARENT_GATE_SNAPSHOT_SHA256 = "d2777eddfb96e094ee5441a37bf7364c1c905fcbdcc155c173698d3f1f9f416d"
RUNTIME99_USE_PARENT_GATE_SNAPSHOT = False
RUNTIME99_VERIFY_PARENT_SOURCE_OBJECTS = False
RUNTIME99_SOURCE_PARENT = {
    "source_freeze_sha256": "99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084",
    "build_manifest_sha256": "2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b",
    "deployment_index_sha256": "ee0745761bfaf68125cf4051736e0e11ea2b5455d81b5fc21cee3af650ef7fee",
    "worker_package_sha256": "abb21034d154c6129e7dd73bfd63cc4e29f4f91759c0ac7245ac3daa375d1aad",
    "telemetry_layer_sha256": "eba0ae73fd2ec7a82d466fab5e705ae3e3a6ec94d5fdda2e679349fffe00224a",
    "function_prefix": "harsh-lambda-granular-v3-r10-g99a0fdc081f4-2731cf75",
}
CONTROLLER_SOURCE_PARENT = {'source_freeze_ref': {'path': 'evidence/source/freeze.json', 'bytes': 15148282, 'sha256': '7f4e1ae2b2f8b6ebb4f97dbb5b17c6417248f411055da52c6b43cf66363c7dc1'}, 'build_manifest_ref': {'path': 'evidence/build/manifest.json', 'bytes': 12278, 'sha256': '20d07d1449d41ffc8207c448fe28552d67257c7de6603424cbdce6ed96bb1811'}}
CONTROLLER_SOURCE_PARENT_HISTORY = {'source_freeze_ref': {'path': 'Q/application-timing-controlled-fault-quarantine-v2/runtime99-successor-stage-v2/pretransition-snapshots-v2/evidence/source/freeze.json', 'bytes': 15148282, 'sha256': '7f4e1ae2b2f8b6ebb4f97dbb5b17c6417248f411055da52c6b43cf66363c7dc1'}, 'build_manifest_ref': {'path': 'Q/application-timing-controlled-fault-quarantine-v2/runtime99-successor-stage-v2/pretransition-snapshots-v2/evidence/build/manifest.json', 'bytes': 12278, 'sha256': '20d07d1449d41ffc8207c448fe28552d67257c7de6603424cbdce6ed96bb1811'}}
CONTROLLER_SOURCE_CURRENT = {'freeze': {'path': 'Q/recorder-backpressure-review-20261109-v1/activation-v11/preimage/evidence/source/freeze.json', 'bytes': 15148282, 'sha256': 'e5c85564d676b6537cc5e195f0022f418e4be671fef3876c13c188ad28b51cdf'}, 'build': {'path': 'Q/recorder-backpressure-review-20261109-v1/activation-v11/preimage/evidence/build/manifest.json', 'bytes': 12278, 'sha256': '949dd23a8c3c714b6e1bf78566304322c320c1ff09e814289a62c1c7e34e214a'}}

RUNTIME99_CONTROLLER_PATCH_PATHS = frozenset({
    "python/platform_logs.py",
    "python/controller.py",
    "python/campaign.py",
    "python/hosted_native_adoption/hosted_native_adoption_candidate.py",
    "python/current_generation_archive_auditor.py",
    "python/current_native_qualification_transition.py",
    "python/readiness_budget_epoch_admission.py",
    "python/readiness_cell_cap_extension.py",
    "python/runtime99_controller_bridge.py",
    "python/runtime99_readiness_continuity.py",
    "python/auxiliary_roles.py",
    "python/current-stress-policy-v2.json",
    "python/expected_failure_accounting.py",
    "python/expected_fault_accounting.py",
    "python/fault_capture_binding_producer_v3.py",
    "python/t_witness.py",
    "python/application_timing.py",
})
RUNTIME99_TEST_PATCH_PATHS = frozenset({
    "tests/test_platform_scope.py",
    "tests/test_qualification_stress_alias.py",
    "tests/test_supplemental_archive_index.py",
    "tests/test_runtime99_controller_bridge.py",
    "tests/test_readiness_budget_epoch_policy.py",
    "tests/test_readiness_budget_epoch_admission.py",
    "tests/test_accounting_source_pins.py",
    "tests/test_auxiliary_schema.py",
    "tests/test_campaign.py",
    "tests/test_expected_failure_qualification_integration.py",
    "tests/test_fault_capture_binding_producer_v3.py",
    "tests/test_model_source_pin.py",
    "tests/test_operations.py",
    "tests/test_controller_current_generation_auditor.py",
    'tests/test_recorder_capacity_review.py',
    'tests/fixtures/recorder-capacity-loss-v1.json',
})
RUNTIME99_PATCH_ALLOWLIST = RUNTIME99_CONTROLLER_PATCH_PATHS | RUNTIME99_TEST_PATCH_PATHS

def normalized_runtime99_gate_sha256(raw):
    normalized, count = re.subn(
        rb'(?m)^RUNTIME99_SOURCE_AUTHORITY_SHA256=(?:None|"[0-9a-f]{64}")$',
        b"RUNTIME99_SOURCE_AUTHORITY_SHA256=None", raw)
    need(count == 1, "RUNTIME99_GATE_AUTHORITY_LITERAL")
    return sha(normalized)

def _runtime99_parent_view(root, base_binding):
    """Prove the live runtime is the exact 99 parent of the controller patch."""
    successor = base_binding.get("successor", {})
    need(successor.get("source_freeze_sha256") == RUNTIME99_SOURCE_PARENT["source_freeze_sha256"]
         and successor.get("build_manifest_sha256") == RUNTIME99_SOURCE_PARENT["build_manifest_sha256"],
         "RUNTIME99_PREDECESSOR_NATIVE_CHAIN")
    from deployment_generation import DeploymentGeneration, validate_generation_index
    freeze_ref = {"path": "evidence/source/objects/" + RUNTIME99_SOURCE_PARENT["source_freeze_sha256"],
                  "bytes": 15144781, "sha256": RUNTIME99_SOURCE_PARENT["source_freeze_sha256"]}
    build_ref = {"path": "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/candidate-v1/runtime99-parent-v1/build-manifest.json",
                 "bytes": 12278, "sha256": RUNTIME99_SOURCE_PARENT["build_manifest_sha256"]}
    index_ref = {"path": "evidence/deployment/generations/" + RUNTIME99_SOURCE_PARENT["source_freeze_sha256"] + "/" + RUNTIME99_SOURCE_PARENT["build_manifest_sha256"] + "/index.json",
                 "bytes": 13755, "sha256": RUNTIME99_SOURCE_PARENT["deployment_index_sha256"]}
    freeze = read_json(root, freeze_ref, 32*MIB)
    build = read_json(root, build_ref, 2*MIB)
    index = validate_deployment(root, index_ref, {
        "source_freeze_sha256": RUNTIME99_SOURCE_PARENT["source_freeze_sha256"],
        "build_manifest_sha256": RUNTIME99_SOURCE_PARENT["build_manifest_sha256"],
        "worker_package_sha256": RUNTIME99_SOURCE_PARENT["worker_package_sha256"],
        "telemetry_layer_sha256": RUNTIME99_SOURCE_PARENT["telemetry_layer_sha256"],
        "function_prefix": RUNTIME99_SOURCE_PARENT["function_prefix"],
    })
    need(build.get("source_freeze_sha256") == RUNTIME99_SOURCE_PARENT["source_freeze_sha256"]
         and build.get("package_sha256") == RUNTIME99_SOURCE_PARENT["worker_package_sha256"]
         and build.get("telemetry_layer_sha256") == RUNTIME99_SOURCE_PARENT["telemetry_layer_sha256"],
         "RUNTIME99_PARENT_BUILD_IDENTITY")
    native_fields = NATIVE_FIELDS
    need(all(build.get(k) == base_binding.get("native_artifacts", {}).get(k) for k in native_fields),
         "RUNTIME99_PARENT_NATIVE_PROOF_MISMATCH")
    generation = DeploymentGeneration(
        RUNTIME99_SOURCE_PARENT["source_freeze_sha256"],
        RUNTIME99_SOURCE_PARENT["build_manifest_sha256"],
        RUNTIME99_SOURCE_PARENT["worker_package_sha256"],
        RUNTIME99_SOURCE_PARENT["telemetry_layer_sha256"],
        RUNTIME99_SOURCE_PARENT["function_prefix"],
        root / "evidence/deployment/generations" / RUNTIME99_SOURCE_PARENT["source_freeze_sha256"] / RUNTIME99_SOURCE_PARENT["build_manifest_sha256"])
    validate_generation_index(index, generation, json.loads((root / "config/campaign.json").read_bytes()))
    by_memory = {row.get("memory_mb"): row for row in index.get("functions", [])}
    need(set(by_memory) == set(MEMORIES), "RUNTIME99_PARENT_MEMORY_ROWS")
    need(all(row.get("source_freeze_sha256") == generation.source_freeze_sha256
             and row.get("build_manifest_sha256") == generation.build_manifest_sha256
             and row.get("package_sha256") == generation.worker_package_sha256
             and row.get("telemetry_layer_sha256") == generation.telemetry_layer_sha256
             for row in by_memory.values()), "RUNTIME99_PARENT_INDEX_ROWS")
    return freeze, build, index, generation, freeze_ref, build_ref, index_ref

def _verify_runtime99_continuity_refs(root, candidate):
    """Validate the already-produced 37-row runtime continuity result by exact pins."""
    continuity = candidate.get("runtime_continuity")
    need(isinstance(continuity, dict), "RUNTIME99_CONTINUITY_REFS")
    for key, expected_path, expected_bytes, expected_sha, cap in (
        ("contract_ref", "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/runtime99-continuity-v1/contract.json", 3642, "5dc30b8c3103a95ee06ddf44038e6f45e33eff54dd7c1364aca39362f3294f5f", 64*1024),
        ("verifier_ref", "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/candidate-v2/python/runtime99_readiness_continuity.py", 30706, "3f5bec9dce404f9c39b13009f05e08ff095c33b5c0b4a5bc8657b67fd7b6938a", 256*1024),
        ("result_ref", "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/runtime99-continuity-v1/validation-result-v2.json", 59716, "13cf3eb13e7bcd7596acaf95200edcadbf7ff5b3aa37db48359d94790e5293f2", 256*1024),
    ):
        ref = continuity.get(key)
        need(isinstance(ref, dict) and ref == {"path": expected_path, "bytes": expected_bytes, "sha256": expected_sha},
             "RUNTIME99_CONTINUITY_PIN:" + key)
        raw = read_ref(root, ref, cap)
        if key == "result_ref":
            result = json.loads(raw)
            need(result.get("schema") == "readiness-runtime99-continuity-result-v1"
                 and result.get("status") == "SAME_RUNTIME_37_ELIGIBLE_ROWS_BOUND_NOT_NEW_QUALIFICATION"
                 and result.get("source_freeze_sha256") == RUNTIME99_SOURCE_PARENT["source_freeze_sha256"]
                 and result.get("build_manifest_sha256") == RUNTIME99_SOURCE_PARENT["build_manifest_sha256"]
                 and result.get("deployment_index_sha256") == RUNTIME99_SOURCE_PARENT["deployment_index_sha256"]
                 and result.get("current_dispatches") == result.get("current_settled") == result.get("current_eligible") == 37
                 and result.get("new_native_qualification_claimed") is False
                 and result.get("query_invoked") is False
                 and result.get("trace_reaudit_performed") is False
                 and result.get("reserve_opened") is False
                 and result.get("campaign_admission") is False
                 and result.get("deployment_authorized") is False,
                 "RUNTIME99_CONTINUITY_RESULT_CONTENT")
    return continuity

def _verify_runtime99_composite_source_contract(root, candidate, review, parent_rows, successor_rows, patch_paths):
    """Bind the cumulative native99 delta and separate C0c controller preimage."""
    contract_ref = candidate.get("source_contract_ref")
    need(contract_ref == _ref_for(root, RUNTIME99_SOURCE_CONTRACT_PATH),
         "RUNTIME99_SOURCE_CONTRACT_REF")
    contract = read_json(root, contract_ref, 4*MIB)
    need(contract.get("schema") == "runtime99-cohort-observer-source-contract-candidate-v1"
         and contract.get("status") == "COHORT_OBSERVER_SOURCE_CONTRACT_CANDIDATE_NOT_INSTALLED",
         "RUNTIME99_SOURCE_CONTRACT_STATUS")
    need(contract.get("controller_source_parent") == CONTROLLER_SOURCE_PARENT
         and contract.get("immutable_controller_source_parent_snapshots") == CONTROLLER_SOURCE_PARENT_HISTORY
         and contract.get("parent_runtime") == RUNTIME99_SOURCE_PARENT,
         "RUNTIME99_SOURCE_CONTRACT_PARENT_BINDING")
    files = contract.get("files")
    paths = contract.get("allowed_source_paths")
    need(isinstance(paths, list) and paths == sorted(RUNTIME99_PATCH_ALLOWLIST)
         and len(paths) == 33 and len(set(paths)) == 31
         and isinstance(files, list) and len(files) == 33
         and {row.get("path") for row in files if isinstance(row, dict)} == set(paths),
         "RUNTIME99_SOURCE_CONTRACT_SCOPE")
    need(contract.get("source_patch_paths") == patch_paths
         and contract.get("source_patch_map") == candidate.get("source_patch_map"),
         "RUNTIME99_SOURCE_CONTRACT_PATCH_BINDING")
    snap_freeze_raw = read_ref(root, CONTROLLER_SOURCE_PARENT_HISTORY["source_freeze_ref"], 32*MIB)
    snap_build_raw = read_ref(root, CONTROLLER_SOURCE_PARENT_HISTORY["build_manifest_ref"], 2*MIB)
    snap_freeze = json.loads(snap_freeze_raw); snap_build = json.loads(snap_build_raw)
    need(snap_build.get("source_freeze_sha256") == CONTROLLER_SOURCE_PARENT["source_freeze_ref"]["sha256"],
         "RUNTIME99_SOURCE_CONTRACT_HISTORICAL_BUILD")
    current_rows = source_rows(snap_freeze)
    actual_preimage_delta = []
    by_path = {row["path"]:row for row in files}
    for path in paths:
        row = by_path[path]
        native_before = row.get("parent_runtime_before")
        current_before = row.get("current_controller_before")
        after = row.get("after")
        need(native_before == parent_rows.get(path), "RUNTIME99_SOURCE_CONTRACT_NATIVE_BEFORE:"+path)
        current_row = current_rows.get(path)
        expected_current = None if current_row is None else current_row
        declared_current = None if current_before is None else {
            "bytes":current_before.get("bytes"),"sha256":current_before.get("sha256")}
        need(declared_current == expected_current, "RUNTIME99_SOURCE_CONTRACT_CONTROLLER_BEFORE:"+path)
        actual_after = successor_rows.get(path)
        need(isinstance(after, dict) and actual_after == {"bytes":after.get("bytes"),"sha256":after.get("sha256")},
             "RUNTIME99_SOURCE_CONTRACT_AFTER:"+path)
        if expected_current != actual_after:
            actual_preimage_delta.append(path)
    need(contract.get("controller_preimage_delta_paths") == sorted(actual_preimage_delta),
         "RUNTIME99_SOURCE_CONTRACT_PREIMAGE_DELTA")
    need(review.get("source_contract_ref") == contract_ref
         and review.get("immutable_controller_source_parent_snapshots") == CONTROLLER_SOURCE_PARENT_HISTORY,
         "RUNTIME99_SOURCE_REVIEW_CONTRACT_BINDING")
    for key in ("campaign_admission","deployment_authorized","native_requalification_claimed"):
        need(contract.get(key) is False, "RUNTIME99_SOURCE_CONTRACT_AUTHORITY:"+key)
    return contract_ref

def _controller_patch_rows(parent_rows, successor_rows, patch_map):
    need(isinstance(patch_map, dict) and set(patch_map) <= RUNTIME99_PATCH_ALLOWLIST,
         "RUNTIME99_PATCH_ALLOWLIST")
    actual = sorted(path for path in set(parent_rows) | set(successor_rows)
                    if parent_rows.get(path) != successor_rows.get(path))
    need(actual == sorted(patch_map), "RUNTIME99_PATCH_SET_NOT_EXACT")
    need(RUNTIME99_CONTROLLER_PATCH_PATHS <= set(actual), "RUNTIME99_REQUIRED_PATCH_MISSING")
    for path, row in patch_map.items():
        need(isinstance(row, dict) and set(row) == {"before", "after"}, "RUNTIME99_PATCH_ROW_SHAPE")
        need(row["before"] == parent_rows.get(path) and row["after"] == successor_rows.get(path),
             "RUNTIME99_PATCH_ROW_NOT_DERIVED:" + path)
    return actual

def _verify_immutable_parent_native_to_runtime99(root, allocation):
    """Run the exact frozen predecessor gate against its preserved source bytes."""
    global RUNTIME99_USE_PARENT_GATE_SNAPSHOT
    global RUNTIME99_VERIFY_PARENT_SOURCE_OBJECTS
    snapshot = root / RUNTIME99_PARENT_GATE_SNAPSHOT_REL
    need(snapshot.is_file() and not snapshot.is_symlink(), "RUNTIME99_PARENT_GATE_SNAPSHOT_MISSING")
    raw = snapshot.read_bytes()
    need(len(raw) == RUNTIME99_PARENT_GATE_SNAPSHOT_BYTES
         and sha(raw) == RUNTIME99_PARENT_GATE_SNAPSHOT_SHA256,
         "RUNTIME99_PARENT_GATE_SNAPSHOT_IDENTITY")
    RUNTIME99_USE_PARENT_GATE_SNAPSHOT = True
    RUNTIME99_VERIFY_PARENT_SOURCE_OBJECTS = True
    try:
        result = _verify_parent_551_to_runtime99(root, allocation)
    finally:
        RUNTIME99_VERIFY_PARENT_SOURCE_OBJECTS = False
        RUNTIME99_USE_PARENT_GATE_SNAPSHOT = False
    ref = {"path":RUNTIME99_PARENT_GATE_SNAPSHOT_REL,
           "bytes":RUNTIME99_PARENT_GATE_SNAPSHOT_BYTES,
           "sha256":RUNTIME99_PARENT_GATE_SNAPSHOT_SHA256}
    binding = result.get("binding", {})
    binding["proof_refs"] = _unique_refs(binding.get("proof_refs", []) + [ref])
    binding["parent_gate_snapshot_ref"] = ref
    return result

def preflight_runtime99_controller_successor(root, allocation, staged_manifest_ref):
    """Validate a controller patch plan before freeze/review; never launch-eligible."""
    root = Path(root).resolve(strict=True)
    prior = _verify_immutable_parent_native_to_runtime99(root, allocation)
    parent = prior.get("binding", {})
    freeze, build, index, generation, freeze_ref, build_ref, index_ref = _runtime99_parent_view(root, parent)
    manifest_raw = read_ref(root, staged_manifest_ref, 4*MIB)
    manifest = json.loads(manifest_raw)
    rows = manifest.get("files")
    need(manifest.get("status") == "RUNTIME99_V8_COMPOSITE_SOURCE_CANDIDATE_PENDING_REVIEW"
         and manifest.get("parent_freeze_sha256") == RUNTIME99_SOURCE_PARENT["source_freeze_sha256"]
         and manifest.get("controller_source_parent") == CONTROLLER_SOURCE_PARENT
         and isinstance(rows, list), "RUNTIME99_PREFLIGHT_MANIFEST")
    parent_rows = source_rows(freeze)
    controller_freeze_raw = read_ref(root, CONTROLLER_SOURCE_CURRENT["freeze"], 32*MIB)
    controller_build_raw = read_ref(root, CONTROLLER_SOURCE_CURRENT["build"], 2*MIB)
    need(sha(controller_freeze_raw) == CONTROLLER_SOURCE_CURRENT["freeze"]["sha256"]
         and sha(controller_build_raw) == CONTROLLER_SOURCE_CURRENT["build"]["sha256"],
         "RUNTIME99_CONTROLLER_SOURCE_PREIMAGE")
    controller_freeze = json.loads(controller_freeze_raw)
    controller_build = json.loads(controller_build_raw)
    need(controller_build.get("source_freeze_sha256") == CONTROLLER_SOURCE_CURRENT["freeze"]["sha256"],
         "RUNTIME99_CONTROLLER_BUILD_PREIMAGE")
    controller_rows = source_rows(controller_freeze)
    planned = {}
    staged_root = (root / staged_manifest_ref["path"]).parent / "staged"
    for row in rows:
        path = row.get("path")
        current_row = controller_rows.get(path)
        declared_current = row.get("current_controller_source")
        expected_current = None if current_row is None else current_row
        need(declared_current == expected_current, "RUNTIME99_CONTROLLER_PREIMAGE_ROW:" + str(path))
        if row.get("candidate_new_file") or row.get("staged_sha256") != row.get("parent_source_sha256"):
            need(path not in planned and path in RUNTIME99_PATCH_ALLOWLIST, "RUNTIME99_PREFLIGHT_PATCH_PATH")
            relative = PurePosixPath(path)
            need(not relative.is_absolute() and relative.as_posix() == path
                 and all(part not in ("", ".", "..") for part in relative.parts),
                 "RUNTIME99_PREFLIGHT_SOURCE_PATH")
            staged_path = staged_root / Path(*relative.parts)
            need(staged_path.is_file() and not staged_path.is_symlink(), "RUNTIME99_PREFLIGHT_SOURCE_MISSING:" + path)
            staged_raw = staged_path.read_bytes()
            need(len(staged_raw) == row.get("staged_bytes")
                 and sha(staged_raw) == row.get("staged_sha256")
                 and (staged_path.stat().st_mode & 0o777) == row.get("staged_mode"),
                 "RUNTIME99_PREFLIGHT_SOURCE_IDENTITY:" + path)
            planned[path] = {"before": (None if row.get("candidate_new_file") else
                                         {"bytes": row.get("parent_source_bytes"), "sha256": row.get("parent_source_sha256")}),
                             "after": {"bytes": row.get("staged_bytes"), "sha256": row.get("staged_sha256")}}
    _controller_patch_rows(parent_rows, {**parent_rows, **{p:r["after"] for p,r in planned.items()}}, planned)
    _need_status = "RUNTIME99_CONTROLLER_SUCCESSOR_PREFLIGHT_VALIDATED_PENDING_ROOT_REVIEW"
    return {"status":_need_status,"runtime_parent":RUNTIME99_SOURCE_PARENT,
            "parent_refs":{"freeze":freeze_ref,"build":build_ref,"index":index_ref},
            "parent_generation":generation.as_dict() if hasattr(generation,"as_dict") else {
                "source_freeze_sha256":generation.source_freeze_sha256,
                "build_manifest_sha256":generation.build_manifest_sha256,
                "worker_package_sha256":generation.worker_package_sha256,
                "telemetry_layer_sha256":generation.telemetry_layer_sha256,
                "function_prefix":generation.function_prefix},
            "parent_deployment_identity":next(r for r in index["functions"] if r.get("memory_mb")==10240),
            "source_patch_paths":sorted(planned),"source_patch_map":planned,
            "staged_manifest_ref":staged_manifest_ref,
            "controller_source_parent":CONTROLLER_SOURCE_PARENT,
            "controller_source_current_refs":CONTROLLER_SOURCE_CURRENT,
            "prior_native_proof_refs":prior.get("binding",{}).get("proof_refs",[]),
            "parent_gate_snapshot_ref":prior.get("binding",{}).get("parent_gate_snapshot_ref"),
            "native_artifacts":build,
            "scientific_qualification_reuse":False,"campaign_admission":False,
            "deployment_authorized":False,"root_review_pending":True}

def _verify_runtime99_controller_successor(root, allocation, candidate_ref):
    root = Path(root).resolve(strict=True)
    prior = _verify_immutable_parent_native_to_runtime99(root, allocation)
    prior_binding = prior.get("binding", {})
    freeze, build, index, generation, parent_freeze_ref, parent_build_ref, parent_index_ref = _runtime99_parent_view(root, prior_binding)
    candidate = read_json(root, candidate_ref, 2*MIB)
    need(candidate.get("schema") == "runtime99-controller-source-transition-candidate-v3"
         and candidate.get("status") == "RUNTIME99_CONTROLLER_SOURCE_TRANSITION_CANDIDATE_V3_NOT_ADMISSION"
         and candidate.get("runtime_parent") == RUNTIME99_SOURCE_PARENT
         and candidate.get("controller_source_parent") == CONTROLLER_SOURCE_PARENT,
         "RUNTIME99_SOURCE_CANDIDATE_STATE")
    need(candidate.get("parent_refs") == {"freeze":parent_freeze_ref,"build":parent_build_ref,"index":parent_index_ref},
         "RUNTIME99_SOURCE_PARENT_REFS")
    need(candidate.get("parent_deployment_identity")==next(r for r in index["functions"] if r.get("memory_mb")==10240),
         "RUNTIME99_SOURCE_PARENT_DEPLOYMENT")
    expected_native_refs = prior_binding.get("proof_refs", [])
    need(candidate.get("native_parent_proof_refs") == expected_native_refs,
         "RUNTIME99_NATIVE_PARENT_PROOF_REFS")
    successor_freeze_ref = candidate.get("successor_freeze_ref")
    successor_build_ref = candidate.get("successor_build_ref")
    successor_freeze = read_json(root, successor_freeze_ref, 32*MIB)
    successor_build = read_json(root, successor_build_ref, 2*MIB)
    parent_rows = source_rows(freeze)
    successor_rows = source_rows(successor_freeze)
    patch_paths = _controller_patch_rows(parent_rows, successor_rows, candidate.get("source_patch_map"))
    need(candidate.get("source_patch_paths") == patch_paths, "RUNTIME99_SOURCE_PATCH_PATHS")
    for path in patch_paths:
        row = successor_rows[path]
        verify_changed_source_bytes(root, [path], successor_rows)
    need(successor_build.get("source_freeze_sha256")==successor_freeze_ref["sha256"]
         and successor_build.get("previous_build_manifest_sha256")==RUNTIME99_SOURCE_PARENT["build_manifest_sha256"],
         "RUNTIME99_SUCCESSOR_BUILD_REKEY")
    expected_build=dict(build)
    expected_build["source_freeze_sha256"]=successor_freeze_ref["sha256"]
    expected_build["previous_build_manifest_sha256"]=RUNTIME99_SOURCE_PARENT["build_manifest_sha256"]
    expected_build["controller_transition"]={"authority_sha256":RUNTIME99_SOURCE_AUTHORITY_SHA256,
                                              "parent_build_sha256":RUNTIME99_SOURCE_PARENT["build_manifest_sha256"]}
    need(successor_build==expected_build, "RUNTIME99_SUCCESSOR_BUILD_NOT_EXACT_REKEY")
    review_ref = _ref_for(root, RUNTIME99_SOURCE_REVIEW_PATH)
    review = read_json(root, review_ref, 2*MIB)
    need(review.get("schema")=="native-readiness-epoch-source-review-v3"
         and review.get("status")=="ROOT_REVIEWED_NATIVE_READINESS_SOURCE_TRANSITION_V3"
         and review.get("candidate_ref")==candidate_ref
         and review.get("authority_sha256")==RUNTIME99_SOURCE_AUTHORITY_SHA256
         and review.get("runtime_parent")==RUNTIME99_SOURCE_PARENT
         and review.get("controller_source_parent")==CONTROLLER_SOURCE_PARENT
         and review.get("successor_freeze_ref")==successor_freeze_ref
         and review.get("successor_build_ref")==successor_build_ref
         and review.get("source_patch_paths")==patch_paths
         and review.get("source_patch_map")==candidate.get("source_patch_map")
         and review.get("native_parent_proof_refs")==expected_native_refs
         and review.get("scientific_qualification_reuse") is False
         and review.get("campaign_admission") is False
         and review.get("deployment_authorized") is False,
         "RUNTIME99_SOURCE_REVIEW_BINDING")
    source_contract_ref = _verify_runtime99_composite_source_contract(
        root,candidate,review,parent_rows,successor_rows,patch_paths)
    continuity = _verify_runtime99_continuity_refs(root, candidate)
    base_native = prior_binding.get("native_artifacts", {})
    native_fields = NATIVE_FIELDS
    need(all(build.get(k)==base_native.get(k) for k in native_fields), "RUNTIME99_NATIVE_CHAIN_NOT_PRESERVED")
    gate_hash = normalized_runtime99_gate_sha256((root/"python/current_native_qualification_transition.py").read_bytes())
    need(gate_hash==RUNTIME99_SOURCE_AUTHORITY_SHA256, "RUNTIME99_GATE_AUTHORITY_PIN")
    proof_refs = _unique_refs(expected_native_refs + [candidate_ref,source_contract_ref,parent_freeze_ref,
        parent_build_ref,parent_index_ref,successor_freeze_ref,successor_build_ref,review_ref,
        continuity["contract_ref"],continuity["verifier_ref"],continuity["result_ref"]])
    return {"status":"QUALIFIED_NATIVE_RUNTIME99_CONTROLLER_SOURCE_TRANSITION",
            "campaign_admission":False,"deployment_authorized":False,"scientific_qualification_reuse":False,
            "binding":{"status":"RUNTIME99_CONTROLLER_SOURCE_TRANSITION_VERIFIED_NOT_ADMISSION",
                       "active_current":RUNTIME99_SOURCE_PARENT,
                       "successor":{"source_freeze_sha256":successor_freeze_ref["sha256"],
                                    "build_manifest_sha256":successor_build_ref["sha256"]},
                       "changed_paths":patch_paths,"native_artifacts":{k:build[k] for k in native_fields},
                       "runtime_continuity_ref":candidate["runtime_continuity"],
                       "source_contract_ref":source_contract_ref,"source_candidate_ref":candidate_ref,
                       "source_review_ref":review_ref,"source_patch_paths":patch_paths,"proof_refs":proof_refs,
                       "scientific_qualification_reuse":False,"campaign_admission":False,
                       "deployment_authorized":False}}

def verify(root, allocation):
    """Strict launch gate; an explicit runtime99 candidate selects the new branch."""
    root=Path(root).resolve()
    candidate=root/RUNTIME99_SOURCE_CANDIDATE_PATH
    bridge_dir=root/RUNTIME99_SOURCE_DIR
    selectors=(candidate, bridge_dir/"source-transition-root-review-v2.json",
               bridge_dir/"bridge-candidate-v2.json", bridge_dir/"root-review-v2.json",
               bridge_dir/"activation-v2.json")
    if any(path.exists() or path.is_symlink() for path in selectors):
        need(not candidate.is_symlink(), "RUNTIME99_SOURCE_CANDIDATE_SYMLINK")
        ref=_ref_for(root,RUNTIME99_SOURCE_CANDIDATE_PATH)
        return _verify_runtime99_controller_successor(root,allocation,ref)
    return _verify_parent_551_to_runtime99(root,allocation)
