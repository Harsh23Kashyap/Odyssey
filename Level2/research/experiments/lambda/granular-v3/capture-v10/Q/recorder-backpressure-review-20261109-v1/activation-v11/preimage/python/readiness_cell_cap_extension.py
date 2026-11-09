"""Fail-closed, single-cell readiness cap extension.

This module is deliberately inert until owner consent, a separately pinned root
review, and an explicit activation document all bind the same candidate/scope.
It changes only the target cell's absolute cap; shared/global limits and ledger
accounting remain in their existing admission path.
"""
import hashlib,importlib.util,json,shutil,stat,tempfile
from pathlib import Path,PurePosixPath
MIB=1024*1024

DIR="evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-q3-sf2-n1-v2"
CANDIDATE_REL=DIR+"/candidate.json"
OWNER_REL=DIR+"/owner-consent.json"
REVIEW_REL=DIR+"/root-review.json"
ACTIVATION_REL=DIR+"/activation.json"
TARGET="Q3-sf2-m10240-n1"
PATCHED_SOURCE_BEFORE={
 "python/readiness_budget_epoch_admission.py":{"bytes":55005,"sha256":"937621f5917449a5a007fae95a1b1c069d73f883a4d2c4ee927a79bf2d3d47b5"},
 "python/readiness_budget_epoch_policy.py":{"bytes":37638,"sha256":"26638e5bb7f01c5f83272ef6a07519ce5896670eb4cd7344b04622dfa7dd2061"},
}
EXPECTED_SOURCE_PINS={
 "config/campaign.json":{"bytes":11084,"sha256":"68d26e8c6a005fe9054bf40c4bb4b0dccb923c082979c867f2401735563e43da"},
 "python/budget_policy.py":{"bytes":43754,"sha256":"77923fd09ec23eee183367b5d2184518a74c1cc774ddd89a11f66136f34a9f45"},
 "python/readiness_cell_cap_amendment.json":{"bytes":1107,"sha256":"6c79d5c811f3c0e4350b773f67e23cdb3a2b42e14f66ee81e923f91a8f7a88bf"},
 "python/readiness_budget_epoch_admission.py":PATCHED_SOURCE_BEFORE["python/readiness_budget_epoch_admission.py"],
 "python/readiness_budget_epoch_policy.py":PATCHED_SOURCE_BEFORE["python/readiness_budget_epoch_policy.py"],
 "python/readiness_budget_epoch_contract.json":{"bytes":8889,"sha256":"66b474bd05d52410ee378eda697ac2c3d242b494305d4efccb6677936ec3db6d"},
 "python/readiness_budget_epoch_approval.json":{"bytes":694,"sha256":"ac1ab33417af56d37c4aacec2ce025bcb5e09aac07240c4f5111ba86aa9c5cd5"},
 "python/fresh_qualification_budget_policy.py":{"bytes":18431,"sha256":"c9b0d4d1a4f748baa2f5c7eda9dfbd9276c839a6b526f14856796ba008dc9a13"},
 "python/fresh_qualification_budget_contract.json":{"bytes":7363,"sha256":"4eea9339539988c3d8686013033f0a9cb2828c9f233324bff1deb1e6cfb8b19f"},
 "python/fresh_qualification_budget_approval.json":{"bytes":1521,"sha256":"35ce8a644352cf922980b3e88b00e25d0ff3427817563af80ccebb32842c5261"},
}
EXPECTED_AMENDMENT={"Q3-sf2-m10240-n1":6,"Q6-sf2-m10240-n1":4,"Q1-sf5-m10240-n1":4}
EXPECTED_CHAIN={"readiness_budget_epoch_contract_sha256":"66b474bd05d52410ee378eda697ac2c3d242b494305d4efccb6677936ec3db6d","readiness_budget_epoch_approval_sha256":"ac1ab33417af56d37c4aacec2ce025bcb5e09aac07240c4f5111ba86aa9c5cd5","readiness_cell_cap_amendment_sha256":"6c79d5c811f3c0e4350b773f67e23cdb3a2b42e14f66ee81e923f91a8f7a88bf","existing_amended_caps":EXPECTED_AMENDMENT}
EXPECTED_CONSENT_SCOPE={"campaign_id":"lambda-granular-v3-capture-r10","block":"readiness","cell_id":TARGET,"old_absolute_cell_cap":7,"new_absolute_cell_cap":9,"additional_attempts":2,"shared_readiness_ceiling_before":231,"shared_readiness_ceiling_after":231,"global_attempt_ceiling_before":15584,"global_attempt_ceiling_after":15584,"other_cells_unchanged":True,"all_previous_dispatches_remain_charged":True,"dispatch_refunds":False}
EXPECTED_ALLOCATIONS={"readiness":231,"stress":69,"calibration":899,"overhead":2291,"auxiliary":992,"discovery":3840,"confirmation":3840,"reserve":3840,"faults":16}
EXPECTED_PATCH_PATHS={
 "python/readiness_budget_epoch_admission.py",
 "python/readiness_cell_cap_extension.py",
 "python/readiness_budget_epoch_policy.py",
 "python/local_native_qualification_compatibility.py",
}

class ReadinessCellCapExtensionError(ValueError):
    pass

def _need(ok,code):
    if not ok: raise ReadinessCellCapExtensionError(code)

def _path(root,rel):
    p=PurePosixPath(rel)
    _need(isinstance(rel,str) and bool(rel) and not p.is_absolute() and p.as_posix()==rel and "\\" not in rel and all(x not in ("",".","..") for x in rel.split("/")),"CAP_EXTENSION_PATH_INVALID")
    root=Path(root).resolve(strict=True); target=root.joinpath(*p.parts); cursor=root
    for part in p.parts:
        cursor=cursor/part
        _need(not cursor.is_symlink(),"CAP_EXTENSION_SYMLINK:"+rel)
    _need(target.resolve(strict=True).is_relative_to(root),"CAP_EXTENSION_PATH_ESCAPE")
    return target

def _read(root,rel,limit=256*1024):
    path=_path(root,rel); st=path.lstat()
    _need(stat.S_ISREG(st.st_mode) and st.st_size<=limit,"CAP_EXTENSION_INPUT_TYPE_SIZE:"+rel)
    data=path.read_bytes()
    _need(len(data)==st.st_size,"CAP_EXTENSION_INPUT_CHANGED:"+rel)
    return data

def _json(raw,code):
    try: return json.loads(raw)
    except (UnicodeDecodeError,json.JSONDecodeError): raise ReadinessCellCapExtensionError(code) from None

def _sha(raw): return hashlib.sha256(raw).hexdigest()
def _ref(rel,raw): return {"path":rel,"bytes":len(raw),"sha256":_sha(raw)}
def _scope_hash(scope): return _sha(json.dumps(scope,sort_keys=True,separators=(",",":")).encode())
def _present(root,rel):
    path=Path(root).resolve(strict=True)
    for part in PurePosixPath(rel).parts:
        path=path/part
        if path.is_symlink(): return True
    return path.exists()

def _load_candidate(root):
    raw=_read(root,CANDIDATE_REL,256*1024); d=_json(raw,"CAP_EXTENSION_CANDIDATE_JSON")
    _need(d.get("schema")=="readiness-cell-cap-extension-candidate-v1" and d.get("status")=="PENDING_OWNER_CONSENT_NOT_ACTIVE","CAP_EXTENSION_CANDIDATE_STATE")
    _need(d.get("activation_ref") is None,"CAP_EXTENSION_CANDIDATE_ALREADY_ACTIVE")
    _need(d.get("campaign_id")=="lambda-granular-v3-capture-r10" and d.get("block")=="readiness","CAP_EXTENSION_CANDIDATE_SCOPE")
    _need(d.get("source_pins")==EXPECTED_SOURCE_PINS,"CAP_EXTENSION_CANDIDATE_SOURCE_PIN_SET")
    _need(d.get("existing_approval_chain")==EXPECTED_CHAIN,"CAP_EXTENSION_CANDIDATE_APPROVAL_CHAIN")
    req=d.get("owner_consent_requirement",{})
    _need(req.get("path")==OWNER_REL and req.get("schema")=="readiness-cell-cap-extension-owner-consent-v1" and req.get("status")=="OWNER_APPROVED" and req.get("exact_scope")==EXPECTED_CONSENT_SCOPE and req.get("separate_root_review_required") is True and req.get("separate_activation_required") is True,"CAP_EXTENSION_CANDIDATE_CONSENT_REQUIREMENT")
    return raw,d

def _maps(root,candidate,config,caps,prior_caps):
    source_pins=candidate["source_pins"]
    for rel,pin in source_pins.items():
        raw=_read(root,rel,32*1024*1024)
        if rel in PATCHED_SOURCE_BEFORE:
            _need(pin==PATCHED_SOURCE_BEFORE[rel],"CAP_EXTENSION_BEFORE_SOURCE_REF_CHANGED:"+rel)
            continue
        _need(len(raw)==pin["bytes"] and _sha(raw)==pin["sha256"],"CAP_EXTENSION_SOURCE_DRIFT:"+rel)
    epoch=_json(_read(root,"python/readiness_budget_epoch_contract.json",2*1024*1024),"CAP_EXTENSION_EPOCH_CONTRACT")
    fresh=_json(_read(root,"python/fresh_qualification_budget_contract.json",2*1024*1024),"CAP_EXTENSION_FRESH_CONTRACT")
    amendment=_json(_read(root,"python/readiness_cell_cap_amendment.json",128*1024),"CAP_EXTENSION_LEGACY_AMENDMENT")
    base=epoch.get("scope",{}).get("baseline_current_campaign_dispatches")
    _need(isinstance(base,dict) and len(base)==40 and epoch.get("scope",{}).get("max_additional_per_cell")==2,"CAP_EXTENSION_BASELINE_CELLS")
    current={cell:count+2 for cell,count in base.items() if type(count) is int}
    proposed=dict(current); proposed[TARGET]=9
    scope=candidate.get("scope",{})
    _need(len(current)==40 and current.get(TARGET)==7 and scope.get("baseline_dispatches")==5,"CAP_EXTENSION_TARGET_BASE")
    _need(scope.get("current_absolute_cell_caps")==current and scope.get("proposed_absolute_cell_caps")==proposed,"CAP_EXTENSION_CELL_MAP")
    _need(caps==current,"CAP_EXTENSION_RUNTIME_CAP_MAP")
    _need(prior_caps==EXPECTED_AMENDMENT,"CAP_EXTENSION_PRIOR_CAPS")
    _need(scope.get("old_absolute_cell_cap")==7 and scope.get("proposed_absolute_cell_cap")==9 and scope.get("additional_attempts")==2,"CAP_EXTENSION_TARGET_DELTA")
    _need(scope.get("shared_readiness_ceiling_before")==231 and scope.get("shared_readiness_ceiling_after")==231 and epoch.get("scope",{}).get("shared_ceiling_after")==231,"CAP_EXTENSION_SHARED_CAP")
    _need(scope.get("global_attempt_ceiling_before")==15584 and scope.get("global_attempt_ceiling_after")==15584 and config.get("attempt_ceiling")==15584 and epoch.get("scope",{}).get("global_attempt_ceiling_after")==15584,"CAP_EXTENSION_GLOBAL_CAP")
    _need(fresh.get("new_allocations")==EXPECTED_ALLOCATIONS and scope.get("current_allocations")==EXPECTED_ALLOCATIONS,"CAP_EXTENSION_ALLOCATIONS")
    _need(config.get("campaign_id")=="lambda-granular-v3-capture-r10" and config.get("blocks",{}).get("readiness",{}).get("cells")==40 and config.get("blocks",{}).get("readiness",{}).get("cap")==2,"CAP_EXTENSION_CONFIG")
    amendment_map={x.get("cell_id"):x.get("new_cell_cap") for x in amendment.get("cells",[]) if isinstance(x,dict)}
    _need(amendment_map==EXPECTED_AMENDMENT and amendment.get("shared_readiness_ceiling")==181 and amendment.get("global_attempt_ceiling")==15584,"CAP_EXTENSION_OLD_AMENDMENT")
    _need(scope.get("other_cells_unchanged") is True and scope.get("all_previous_dispatches_remain_charged") is True and scope.get("dispatch_refunds") is False and scope.get("campaign_source_changes") is False and scope.get("campaign_admission") is False and scope.get("deployment_authorized") is False,"CAP_EXTENSION_PRESERVATION")
    return current,proposed

def _validate_consent(candidate,raw):
    req=candidate["owner_consent_requirement"]
    consent=_json(raw,"CAP_EXTENSION_CONSENT_JSON")
    _need(set(consent)=={"schema","status","approval_id","approval_source","scope"},"CAP_EXTENSION_CONSENT_FIELDS")
    _need(consent.get("schema")==req["schema"] and consent.get("status")==req["status"],"CAP_EXTENSION_CONSENT_STATUS")
    _need(isinstance(consent.get("approval_id"),str) and len(consent["approval_id"])>=8,"CAP_EXTENSION_CONSENT_ID")
    src=consent.get("approval_source")
    _need(isinstance(src,dict) and isinstance(src.get("call_id"),str) and src["call_id"] and type(src.get("response_index")) is int and src["response_index"]>=0 and isinstance(src.get("approved_date"),str) and src["approved_date"],"CAP_EXTENSION_CONSENT_SOURCE")
    _need(consent.get("scope")==req["exact_scope"],"CAP_EXTENSION_CONSENT_SCOPE")
    return consent

def _validate_review(root,candidate,candidate_raw,consent,consent_raw):
    rel=DIR+"/root-review.json"; raw=_read(root,rel,256*1024); review=_json(raw,"CAP_EXTENSION_REVIEW_JSON")
    _need(review.get("schema")=="readiness-cell-cap-extension-root-review-v1" and review.get("status")=="ROOT_REVIEWED_READINESS_CELL_CAP_EXTENSION","CAP_EXTENSION_REVIEW_STATUS")
    _need(review.get("candidate_ref")==_ref(CANDIDATE_REL,candidate_raw) and review.get("owner_consent_ref")==_ref(OWNER_REL,consent_raw),"CAP_EXTENSION_REVIEW_REFERENCES")
    scopehash=_scope_hash(candidate["scope"])
    _need(review.get("scope_sha256")==scopehash and review.get("approval_id")==consent["approval_id"] and review.get("source_pins")==candidate["source_pins"],"CAP_EXTENSION_REVIEW_SCOPE")
    rows=review.get("production_patch")
    _need(isinstance(rows,list) and {x.get("path") for x in rows if isinstance(x,dict)}==EXPECTED_PATCH_PATHS and len(rows)==len(EXPECTED_PATCH_PATHS),"CAP_EXTENSION_REVIEW_PATCH_SET")
    seen=set()
    for row in rows:
        relpath=row["path"]; _need(relpath not in seen,"CAP_EXTENSION_REVIEW_PATCH_DUPLICATE");seen.add(relpath)
        content=_read(root,relpath,32*1024*1024)
        _need(type(row.get("bytes")) is int and len(content)==row["bytes"] and row.get("sha256")==_sha(content),"CAP_EXTENSION_REVIEW_PATCH_HASH:"+relpath)
    return raw,review,scopehash

def _validate_activation(root,candidate,candidate_raw,consent,consent_raw,review_raw,review,scopehash):
    rel=DIR+"/activation.json"; raw=_read(root,rel,256*1024); activation=_json(raw,"CAP_EXTENSION_ACTIVATION_JSON")
    _need(activation.get("schema")=="readiness-cell-cap-extension-activation-v1" and activation.get("status")=="ACTIVE_FOR_READINESS_CELL_CAP_EXTENSION","CAP_EXTENSION_ACTIVATION_STATUS")
    _need(activation.get("candidate_ref")==_ref(CANDIDATE_REL,candidate_raw) and activation.get("owner_consent_ref")==_ref(OWNER_REL,consent_raw) and activation.get("root_review_ref")==_ref(DIR+"/root-review.json",review_raw),"CAP_EXTENSION_ACTIVATION_REFERENCES")
    _need(activation.get("approval_id")==consent["approval_id"] and activation.get("scope_sha256")==scopehash,"CAP_EXTENSION_ACTIVATION_SCOPE")
    _need(activation.get("production_patch")==review.get("production_patch"),"CAP_EXTENSION_ACTIVATION_PATCH")
    _need(activation.get("campaign_admission") is False and activation.get("deployment_authorized") is False and activation.get("dispatch_refunds") is False,"CAP_EXTENSION_ACTIVATION_FLAGS")
    return raw

def _apply_active_q3_extension(root,config,caps,prior_caps=None):
    """Return existing caps unless the exact owner/review/activation chain is complete."""
    root=Path(root).resolve(strict=True); prior_caps=dict(prior_caps or {}); caps=dict(caps)
    chain=[OWNER_REL,REVIEW_REL,ACTIVATION_REL]
    present={p:_present(root,p) for p in chain}
    if not any(present.values()): return caps
    if not present[OWNER_REL]:
        if present[REVIEW_REL] or present[ACTIVATION_REL]: raise ReadinessCellCapExtensionError("CAP_EXTENSION_PARTIAL_AUTHORITY_CHAIN")
        return caps
    candidate_raw,candidate=_load_candidate(root)
    current,proposed=_maps(root,candidate,config,caps,prior_caps)
    consent_raw=_read(root,OWNER_REL,64*1024); consent=_validate_consent(candidate,consent_raw)
    if not present[REVIEW_REL]:
        if present[ACTIVATION_REL]: raise ReadinessCellCapExtensionError("CAP_EXTENSION_PARTIAL_AUTHORITY_CHAIN")
        return caps
    review_raw,review,scopehash=_validate_review(root,candidate,candidate_raw,consent,consent_raw)
    if not present[ACTIVATION_REL]: return caps
    _validate_activation(root,candidate,candidate_raw,consent,consent_raw,review_raw,review,scopehash)
    return proposed


# Inactive three-cell extension candidate. The existing Q3 extension above remains
# the first authority layer and is independently validated before this layer runs.
TRI_DIR="evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1"
TRI_CANDIDATE_REL="Q/application-timing-controlled-fault-quarantine-v2/runtime99-successor-stage-v10/cap-v10/candidate-v10.json"
TRI_BOOTSTRAP_CANDIDATE_REL="Q/application-timing-controlled-fault-quarantine-v2/runtime99-successor-stage-v10/cap-v10/bootstrap-candidate-v10.json"
TRI_OWNER_REL=TRI_DIR+"/owner-consent-v1.json"
TRI_REVIEW_REL="Q/application-timing-controlled-fault-quarantine-v2/runtime99-successor-stage-v10/cap-v10/root-review-v10.json"
TRI_ACTIVATION_REL="Q/application-timing-controlled-fault-quarantine-v2/runtime99-successor-stage-v10/cap-v10/activation-v9.json"
TRI_BRIDGE_DIR="Q/application-timing-controlled-fault-quarantine-v2/runtime99-successor-stage-v10/bridge-v10"
TRI_BRIDGE_CANDIDATE_REL=TRI_BRIDGE_DIR+"/bridge-candidate-v10.json"
TRI_BRIDGE_REVIEW_REL=TRI_BRIDGE_DIR+"/bridge-root-review-v10.json"
TRI_BRIDGE_ACTIVATION_REL=TRI_BRIDGE_DIR+"/bridge-activation-v9.json"
TRI_BRIDGE_MODULE_REL="python/runtime99_controller_bridge.py"
TRI_Q3_MODULE_REL=TRI_DIR+"/candidate-v2/parent-q3/readiness_cell_cap_extension.py"
TRI_Q3_MODULE_REF={"path":TRI_Q3_MODULE_REL,"bytes":14008,"sha256":"6657458472b5287f1369ecd292ad2a24e279b8864c6a5c5d53d6308c34c923de"}
TRI_Q3_RUNTIME99_FREEZE_SHA256="99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084"
TRI_Q3_RUNTIME99_FREEZE_BYTES=15144781
TRI_TARGETS={
 "Q6-sf2-m10240-n1":(5,7),
 "Q1-sf5-m10240-n1":(5,7),
 "Q6-sf5-m10240-n2":(4,6),
}
TRI_EXPECTED_SCOPE={
 "campaign_id":"lambda-granular-v3-capture-r10",
 "block":"readiness",
 "cells":[
  {"cell_id":"Q6-sf2-m10240-n1","old_absolute_cell_cap":5,"new_absolute_cell_cap":7,"additional_attempts":2},
  {"cell_id":"Q1-sf5-m10240-n1","old_absolute_cell_cap":5,"new_absolute_cell_cap":7,"additional_attempts":2},
  {"cell_id":"Q6-sf5-m10240-n2","old_absolute_cell_cap":4,"new_absolute_cell_cap":6,"additional_attempts":2},
 ],
 "total_additional_attempts_max":6,
 "shared_readiness_ceiling_before":231,"shared_readiness_ceiling_after":231,
 "global_attempt_ceiling_before":15584,"global_attempt_ceiling_after":15584,
 "all_previous_dispatches_remain_charged":True,"dispatch_refunds":False,
 "all_other_cells_unchanged":True,
}
TRI_Q3_CANDIDATE_REF={"path":"evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-q3-sf2-n1-v2/candidate.json","bytes":6486,"sha256":"b001e164e86cf9c28c29c2e7d6faa23670ec3af7b43e5ed7314be2d45273af47"}
TRI_Q3_OWNER_REF={"path":"evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-q3-sf2-n1-v2/owner-consent.json","bytes":1024,"sha256":"b180f6232e1c4c637b39df5228061dfcc6c4115668f6fcb5dda18d63e5073bef"}
TRI_Q3_REVIEW_REF={"path":"evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-q3-sf2-n1-v2/root-review.json","bytes":3115,"sha256":"758675be1454e57fbce4b911a1ffc01716a28fc9394b479c8db8afdcaa547ddd"}
TRI_Q3_ACTIVATION_REF={"path":"evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-q3-sf2-n1-v2/activation.json","bytes":1822,"sha256":"06f1a561fe4d1979e6c434fdec1ba5b6b178d6352d87c0ed57a9f0d4902ceed0"}
TRI_EXPECTED_SOURCE_PINS={
 "config/campaign.json":{"bytes":11084,"sha256":"68d26e8c6a005fe9054bf40c4bb4b0dccb923c082979c867f2401735563e43da"},
 "python/budget_policy.py":{"bytes":43754,"sha256":"77923fd09ec23eee183367b5d2184518a74c1cc774ddd89a11f66136f34a9f45"},
 "python/readiness_cell_cap_amendment.json":{"bytes":1107,"sha256":"6c79d5c811f3c0e4350b773f67e23cdb3a2b42e14f66ee81e923f91a8f7a88bf"},
 "python/readiness_budget_epoch_admission.py":{"bytes":68149,"sha256":"f2c24fc324d385b9d222745a661fca60ef91cccd07167caa4db2d28777c70f82"},
 "python/readiness_budget_epoch_policy.py":{"bytes":39015,"sha256":"3e4fe2902238ca86c03e428dce3ed710381c7e76d96a6bea98b9895e96c8d255"},
 "python/readiness_budget_epoch_contract.json":{"bytes":8889,"sha256":"66b474bd05d52410ee378eda697ac2c3d242b494305d4efccb6677936ec3db6d"},
 "python/readiness_budget_epoch_approval.json":{"bytes":694,"sha256":"ac1ab33417af56d37c4aacec2ce025bcb5e09aac07240c4f5111ba86aa9c5cd5"},
 "python/fresh_qualification_budget_policy.py":{"bytes":18431,"sha256":"c9b0d4d1a4f748baa2f5c7eda9dfbd9276c839a6b526f14856796ba008dc9a13"},
 "python/fresh_qualification_budget_contract.json":{"bytes":7363,"sha256":"4eea9339539988c3d8686013033f0a9cb2828c9f233324bff1deb1e6cfb8b19f"},
 "python/fresh_qualification_budget_approval.json":{"bytes":1521,"sha256":"35ce8a644352cf922980b3e88b00e25d0ff3427817563af80ccebb32842c5261"},
 "python/runtime99_controller_bridge.py":{"bytes":32778,"sha256":"809263187e9acf91516414a0eaebbfcb89371c3b9125b93bac818fc5031cd775"},
}
TRI_PATCH_PATHS={"python/readiness_cell_cap_extension.py","python/current_native_qualification_transition.py","python/runtime99_readiness_continuity.py","python/runtime99_controller_bridge.py"}

def _tri_validate_candidate(root,current):
 candidate_rel=TRI_CANDIDATE_REL
 if not _present(root,TRI_REVIEW_REL) and not _present(root,TRI_ACTIVATION_REL) and _present(root,TRI_BOOTSTRAP_CANDIDATE_REL):
  candidate_rel=TRI_BOOTSTRAP_CANDIDATE_REL
 raw=_read(root,candidate_rel,256*1024); doc=_json(raw,"TRI_CANDIDATE_JSON")
 _need(doc.get("schema")=="readiness-cell-cap-extension-three-cell-candidate-v6" and doc.get("status")=="OWNER_APPROVED_ROOT_REVIEW_PENDING","TRI_CANDIDATE_STATE")
 _need(doc.get("campaign_id")=="lambda-granular-v3-capture-r10" and doc.get("block")=="readiness","TRI_CANDIDATE_SCOPE")
 _need(doc.get("active_q3_extension")=={"candidate_ref":TRI_Q3_CANDIDATE_REF,"owner_consent_ref":TRI_Q3_OWNER_REF,"root_review_ref":TRI_Q3_REVIEW_REF,"activation_ref":TRI_Q3_ACTIVATION_REF},"TRI_Q3_PARENT_BINDING")
 _need(doc.get("scope")==TRI_EXPECTED_SCOPE,"TRI_EXACT_SCOPE")
 _need(doc.get("source_pins")==TRI_EXPECTED_SOURCE_PINS,"TRI_SOURCE_PIN_SET")
 _need(doc.get("owner_consent_ref")=={"path":TRI_OWNER_REL,"bytes":1383,"sha256":"108ef096a82761318484006ab09373f22a603780c4d4a22b9d1822c716c2dc85"},"TRI_OWNER_REF")
 continuity=doc.get("runtime_continuity_ref")
 _need(isinstance(continuity,dict) and continuity.get("path")=="evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/runtime99-continuity-v1/contract.json"
        and continuity.get("bytes")==3642 and continuity.get("sha256")=="5dc30b8c3103a95ee06ddf44038e6f45e33eff54dd7c1364aca39362f3294f5f"
        and continuity.get("verifier_path")=="evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/candidate-v2/python/runtime99_readiness_continuity.py"
        and type(continuity.get("verifier_bytes")) is int and len(_read(root,continuity["verifier_path"],256*1024))==continuity["verifier_bytes"]
        and _sha(_read(root,continuity["verifier_path"],256*1024))==continuity["verifier_sha256"],"TRI_RUNTIME_CONTINUITY_REF")
 contract_raw=_read(root,continuity["path"],64*1024)
 _need(len(contract_raw)==continuity["bytes"] and _sha(contract_raw)==continuity["sha256"],"TRI_RUNTIME_CONTRACT_REF")
 result_ref=continuity.get("result_ref")
 _need(isinstance(result_ref,dict) and set(result_ref)=={"path","bytes","sha256"}
       and result_ref.get("path")==TRI_DIR+"/runtime99-continuity-v1/validation-result-v2.json","TRI_RUNTIME_RESULT_REF_SHAPE")
 result_raw=_read(root,result_ref["path"],256*1024)
 _need(_ref(result_ref["path"],result_raw)==result_ref,"TRI_RUNTIME_RESULT_REF")
 _need(doc.get("q3_parent_module_ref")==TRI_Q3_MODULE_REF and _sha(_read(root,TRI_Q3_MODULE_REL,64*1024))==TRI_Q3_MODULE_REF["sha256"],"TRI_Q3_PARENT_MODULE")
 for rel,pin in TRI_EXPECTED_SOURCE_PINS.items():
  if rel==TRI_BRIDGE_MODULE_REL and not _present(root,rel):
   _need(not _present(root,TRI_REVIEW_REL),"TRI_BRIDGE_MODULE_MISSING_AFTER_REVIEW")
   continue
  actual=_read(root,rel,32*1024*1024)
  _need(len(actual)==pin["bytes"] and _sha(actual)==pin["sha256"],"TRI_SOURCE_DRIFT:"+rel)
 _need(doc.get("current_absolute_cell_caps")==current,"TRI_CURRENT_CAP_MAP")
 proposed=dict(current)
 for cell,(before,after) in TRI_TARGETS.items():
  _need(current.get(cell)==before,"TRI_TARGET_BASE:"+cell)
  proposed[cell]=after
 _need(current.get("Q3-sf2-m10240-n1")==9,"TRI_ACTIVE_Q3_CAP_NOT_PRESERVED")
 _need(doc.get("proposed_absolute_cell_caps")==proposed and len(proposed)==40,"TRI_PROPOSED_CAP_MAP")
 _need(sum(proposed.values())-sum(current.values())==6,"TRI_ADDITIONAL_ATTEMPT_TOTAL")
 _need(doc.get("production_patch_paths")==sorted(TRI_PATCH_PATHS),"TRI_PATCH_SET")
 return raw,doc,proposed

def _tri_validate_consent(candidate,raw):
 consent=_json(raw,"TRI_CONSENT_JSON")
 _need(consent.get("schema")=="readiness-three-cell-owner-consent-v1" and consent.get("status")=="OWNER_APPROVED_NOT_ACTIVATED","TRI_CONSENT_STATUS")
 _need(consent.get("activation_issued") is False and consent.get("lambda_invocation_authorized_by_this_receipt_alone") is False,"TRI_CONSENT_AUTHORITY_FLAGS")
 src=consent.get("approval_source")
 _need(isinstance(src,dict) and src.get("call_id")=="call_7e8d392c10c74b90a29625fd1042e55e"
       and type(src.get("response_index")) is int and src["response_index"]>=0
       and src.get("response_index")==0 and src.get("approved_date")=="2026-11-06"
       and src.get("exact_answer")=="Approve up to 2 additional attempts for each of these 3 cells","TRI_CONSENT_SOURCE")
 _need(consent.get("proposal_ref")=={"path":TRI_DIR+"/proposal-v2.json","bytes":3709,"sha256":"81a2fd0f8d2c892fa0c170316458c17ac2e2e350adf1777e2c940ae99e7d9a56"},"TRI_CONSENT_PROPOSAL_REF")
 expected_cells=[{"cell_id":cell,"old_absolute_cap":before,"new_absolute_cap":after,"additional_attempts_max":2} for cell,(before,after) in TRI_TARGETS.items()]
 _need(consent.get("cells")==expected_cells and consent.get("maximum_additional_attempts")==6
       and consent.get("shared_readiness_ceiling")==231 and consent.get("global_attempt_ceiling")==15584
       and consent.get("all_other_cells_unchanged") is True and consent.get("all_previous_dispatches_remain_charged") is True
       and consent.get("dispatch_refunds") is False,"TRI_CONSENT_SCOPE")
 return consent

def _tri_validate_runtime_bridge(root,candidate,review):
 refs=candidate.get("runtime99_bridge_refs")
 _need(isinstance(refs,dict) and set(refs)=={"candidate_ref","root_review_ref","activation_ref"},"TRI_BRIDGE_AUTHORITY_REF")
 expected_paths={"candidate_ref":TRI_BRIDGE_CANDIDATE_REL,
                 "root_review_ref":TRI_BRIDGE_REVIEW_REL,
                 "activation_ref":TRI_BRIDGE_ACTIVATION_REL}
 for key,rel in expected_paths.items():
  raw=_read(root,rel,2*1024*1024)
  _need(refs.get(key)==_ref(rel,raw),"TRI_BRIDGE_REF:"+key)
 _need(review.get("runtime99_bridge_refs")==refs,"TRI_BRIDGE_REVIEW_REFS")
 module_raw=_read(root,TRI_BRIDGE_MODULE_REL,512*1024)
 pin=TRI_EXPECTED_SOURCE_PINS[TRI_BRIDGE_MODULE_REL]
 _need(len(module_raw)==pin["bytes"] and _sha(module_raw)==pin["sha256"],"TRI_BRIDGE_MODULE_PIN")
 bridge_path=_path(root,TRI_BRIDGE_MODULE_REL)
 spec=importlib.util.spec_from_file_location("_readiness_runtime99_bridge_for_cap",bridge_path)
 _need(spec is not None and spec.loader is not None,"TRI_BRIDGE_MODULE_IMPORT")
 bridge=importlib.util.module_from_spec(spec)
 exec(compile(module_raw,str(bridge_path),"exec"),bridge.__dict__)
 provenance=bridge.validate_active_bridge_authority(root)
 actual={"candidate_ref":provenance.get("candidate_ref"),
         "root_review_ref":provenance.get("root_review_ref"),
         "activation_ref":provenance.get("activation_ref")}
 _need(actual==refs,"TRI_BRIDGE_VALIDATED_PROVENANCE")
 return refs

def _tri_validate_review(root,candidate_raw,candidate,consent_raw,consent):
 raw=_read(root,TRI_REVIEW_REL,256*1024); review=_json(raw,"TRI_REVIEW_JSON")
 _need(review.get("schema")=="readiness-cell-cap-extension-three-cell-root-review-v6" and review.get("status")=="ROOT_REVIEWED_READINESS_THREE_CELL_CAP_EXTENSION_V6","TRI_REVIEW_STATUS")
 _need(review.get("candidate_ref")==_ref(TRI_CANDIDATE_REL,candidate_raw) and review.get("owner_consent_ref")==_ref(TRI_OWNER_REL,consent_raw),"TRI_REVIEW_REFS")
 approval_id=consent["approval_source"]["call_id"]
 _need(review.get("scope_sha256")==_scope_hash(candidate["scope"]) and review.get("owner_approval_call_id")==approval_id,"TRI_REVIEW_SCOPE")
 _tri_validate_runtime_bridge(root,candidate,review)
 runtime=review.get("runtime_continuity",{})
 verifier_raw=_read(root,candidate["runtime_continuity_ref"]["verifier_path"],256*1024)
 contract_raw=_read(root,candidate["runtime_continuity_ref"]["path"],64*1024)
 _need(runtime.get("contract_ref")==_ref(candidate["runtime_continuity_ref"]["path"],contract_raw)
       and runtime.get("verifier_ref")==_ref(candidate["runtime_continuity_ref"]["verifier_path"],verifier_raw),"TRI_REVIEW_RUNTIME_REFS")
 result_ref=runtime.get("result_ref")
 _need(isinstance(result_ref,dict) and set(result_ref)=={"path","bytes","sha256"},"TRI_RUNTIME_RESULT_REF_SHAPE")
 _need(result_ref==candidate["runtime_continuity_ref"].get("result_ref"),"TRI_REVIEW_RUNTIME_RESULT_BINDING")
 result_raw=_read(root,result_ref["path"],256*1024)
 _need(_ref(result_ref["path"],result_raw)==result_ref,"TRI_RUNTIME_RESULT_REF")
 result=_json(result_raw,"TRI_RUNTIME_RESULT_JSON")
 _need(result.get("contract_ref")==runtime.get("contract_ref") and result.get("verifier_ref")==runtime.get("verifier_ref"),"TRI_RUNTIME_RESULT_CODE_BINDING")
 _need(result.get("schema")=="readiness-runtime99-continuity-result-v1"
       and result.get("status")=="SAME_RUNTIME_37_ELIGIBLE_ROWS_BOUND_NOT_NEW_QUALIFICATION"
       and result.get("source_freeze_sha256")=="99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084"
       and result.get("build_manifest_sha256")=="2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b"
       and result.get("deployment_index_sha256")=="ee0745761bfaf68125cf4051736e0e11ea2b5455d81b5fc21cee3af650ef7fee"
       and result.get("ledger_prefix_sha256")=="b74cd3b18ccd2c681acdbb024cd5d77045e36f8cd1ccdb0d562496ef9de2d9e8"
       and result.get("current_dispatches")==37 and result.get("current_settled")==37 and result.get("current_eligible")==37
       and result.get("new_native_qualification_claimed") is False and result.get("query_invoked") is False
       and result.get("trace_reaudit_performed") is False and result.get("campaign_admission") is False
       and result.get("reserve_opened") is False and result.get("root_review_status")=="NOT_REVIEWED"
       and result.get("activation_issued") is False and result.get("deployment_authorized") is False
       and isinstance(result.get("preserved_attempts"),list) and len(result["preserved_attempts"])==37
       and len({row.get("attempt_id") for row in result["preserved_attempts"] if isinstance(row,dict)})==37
       and len({row.get("cell_id") for row in result["preserved_attempts"] if isinstance(row,dict)})==37
       and len({row.get("request_static_sha256") for row in result["preserved_attempts"] if isinstance(row,dict)})==37
       and result.get("missing_current_cells")==["Q1-sf5-m10240-n1","Q6-sf2-m10240-n1","Q6-sf5-m10240-n2"],
       "TRI_RUNTIME_RESULT_CONTENT")
 _need(result.get("proof_refs")=={
       "source_freeze":{"path":"evidence/source/objects/99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084","bytes":15144781,"sha256":"99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084"},
       "build_manifest":{"path":"evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/candidate-v1/runtime99-parent-v1/build-manifest.json","bytes":12278,"sha256":"2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b"},
       "deployment_index":{"path":"evidence/deployment/generations/99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084/2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b/index.json","bytes":13755,"sha256":"ee0745761bfaf68125cf4051736e0e11ea2b5455d81b5fc21cee3af650ef7fee"},
       "contract":{"path":"evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/runtime99-continuity-v1/contract.json","bytes":3642,"sha256":"5dc30b8c3103a95ee06ddf44038e6f45e33eff54dd7c1364aca39362f3294f5f"},
       "checkpoint":{"path":"evidence/qualification/current-readiness-progress-v1/checkpoint-002.json","bytes":761,"sha256":"f04bbedcee35db0cc573f8026093b905964d2415032442205ee5ac158965422e"},
       "cohort":{"path":"evidence/qualification/current-readiness-progress-v1/current-runtime-37-baseline-v1.json","bytes":45754,"sha256":"822db6308c242f82dd4c28ae6cfb96bfd1c6afd858c2782e16443222420509e7"},
       "readiness_ledger_prefix":{"path":"evidence/raw/readiness.jsonl","bytes":70455249,"sha256":"b74cd3b18ccd2c681acdbb024cd5d77045e36f8cd1ccdb0d562496ef9de2d9e8"}
       },"TRI_RUNTIME_RESULT_PROOF_REFS")
 _need(result.get("preserved_controller_source_refs")=={
       "python/readiness_cell_cap_extension.py":{"path":"python/readiness_cell_cap_extension.py","bytes":14008,"sha256":"6657458472b5287f1369ecd292ad2a24e279b8864c6a5c5d53d6308c34c923de"},
       "config/campaign.json":{"path":"config/campaign.json","bytes":11084,"sha256":"68d26e8c6a005fe9054bf40c4bb4b0dccb923c082979c867f2401735563e43da"},
       "config/dataset-manifest.json":{"path":"config/dataset-manifest.json","bytes":22282,"sha256":"378aa63a88b12a968e2ac336cd841928a449cc3e3bb9e2b8c53966417c3b296b"},
       "config/preinvoke-catalog.json":{"path":"config/preinvoke-catalog.json","bytes":9609729,"sha256":"447ee53f35f3a9ce2c23cbdb1b26691c2000703fc5cb1d399b1466378d882ffd"}
       },"TRI_RUNTIME_RESULT_SOURCE_REFS")
 rows=review.get("production_patch")
 _need(isinstance(rows,list) and {r.get("path") for r in rows if isinstance(r,dict)}==TRI_PATCH_PATHS and len(rows)==len(TRI_PATCH_PATHS),"TRI_REVIEW_PATCH_SET")
 for row in rows:
  rel=row["path"]; content=_read(root,rel,32*1024*1024)
  _need(type(row.get("bytes")) is int and len(content)==row["bytes"] and row.get("sha256")==_sha(content),"TRI_REVIEW_PATCH_HASH:"+rel)
 return raw,review

def _tri_validate_activation(root,candidate_raw,consent_raw,review_raw,review,consent):
 raw=_read(root,TRI_ACTIVATION_REL,256*1024); activation=_json(raw,"TRI_ACTIVATION_JSON")
 _need(activation.get("schema")=="readiness-cell-cap-extension-three-cell-activation-v6" and activation.get("status")=="ACTIVE_FOR_THREE_CELL_CAP_EXTENSION_V6","TRI_ACTIVATION_STATUS")
 _need(activation.get("candidate_ref")==_ref(TRI_CANDIDATE_REL,candidate_raw) and activation.get("owner_consent_ref")==_ref(TRI_OWNER_REL,consent_raw) and activation.get("root_review_ref")==_ref(TRI_REVIEW_REL,review_raw),"TRI_ACTIVATION_REFS")
 _need(activation.get("owner_approval_call_id")==consent["approval_source"]["call_id"] and activation.get("scope_sha256")==_scope_hash(json.loads(candidate_raw)["scope"]),"TRI_ACTIVATION_SCOPE")
 _need(activation.get("runtime_continuity_result_ref")==review.get("runtime_continuity",{}).get("result_ref"),"TRI_ACTIVATION_RUNTIME_REF")
 _need(activation.get("runtime99_bridge_refs")==review.get("runtime99_bridge_refs"),"TRI_ACTIVATION_BRIDGE_REFS")
 _need(activation.get("production_patch")==review.get("production_patch"),"TRI_ACTIVATION_PATCH")
 _need(activation.get("campaign_admission") is False and activation.get("deployment_authorized") is False and activation.get("dispatch_refunds") is False,"TRI_ACTIVATION_FLAGS")
 return raw

def _tri_q3_caps_from_preserved_parent(root,config,caps,prior_caps):
 """Run the reviewed Q3 module from its exact pre-successor bytes."""
 root=Path(root).resolve(strict=True)
 parent_raw=_read(root,TRI_Q3_MODULE_REL,64*1024)
 _need(len(parent_raw)==TRI_Q3_MODULE_REF["bytes"] and _sha(parent_raw)==TRI_Q3_MODULE_REF["sha256"],"TRI_Q3_PARENT_MODULE")
 with tempfile.TemporaryDirectory(prefix="readiness-q3-parent-") as temp:
  mirror=Path(temp)
  module_path=mirror/"python/readiness_cell_cap_extension.py"
  module_path.parent.mkdir(parents=True,exist_ok=True)
  module_path.write_bytes(parent_raw)
  spec=importlib.util.spec_from_file_location("_readiness_q3_parent",module_path)
  _need(spec is not None and spec.loader is not None,"TRI_Q3_PARENT_IMPORT")
  parent=importlib.util.module_from_spec(spec)
  exec(compile(parent_raw,str(module_path),"exec"),parent.__dict__)
  paths=set(parent.EXPECTED_SOURCE_PINS)|set(parent.PATCHED_SOURCE_BEFORE)|set(parent.EXPECTED_PATCH_PATHS)
  paths.update((parent.CANDIDATE_REL,parent.OWNER_REL,parent.REVIEW_REL,parent.ACTIVATION_REL))
  # The legacy Q3 review binds the four source bodies that were current in the
  # immutable runtime99 parent. After later controller epochs are installed,
  # live paths may legitimately contain successor bytes; replay that old
  # review only against content-addressed objects from its exact freeze.
  freeze_path="evidence/source/objects/"+TRI_Q3_RUNTIME99_FREEZE_SHA256
  freeze_raw=_read(root,freeze_path,16*1024*1024)
  _need(len(freeze_raw)==TRI_Q3_RUNTIME99_FREEZE_BYTES and _sha(freeze_raw)==TRI_Q3_RUNTIME99_FREEZE_SHA256,
        "TRI_Q3_RUNTIME99_FREEZE_REF")
  freeze=_json(freeze_raw,"TRI_Q3_RUNTIME99_FREEZE_JSON")
  frozen_rows={row.get("path"):row for row in freeze.get("artifacts",[]) if isinstance(row,dict)}
  legacy_review=_json(_read(root,parent.REVIEW_REL,256*1024),"TRI_Q3_LEGACY_REVIEW_JSON")
  legacy_patches=legacy_review.get("production_patch")
  _need(isinstance(legacy_patches,list)
        and {row.get("path") for row in legacy_patches if isinstance(row,dict)}==set(parent.EXPECTED_PATCH_PATHS)
        and len(legacy_patches)==len(parent.EXPECTED_PATCH_PATHS),"TRI_Q3_LEGACY_REVIEW_PATCH_SET")
  reviewed_after={row["path"]:{"bytes":row.get("bytes"),"sha256":row.get("sha256")} for row in legacy_patches}
  parent_patch_rows={}
  for rel in parent.EXPECTED_PATCH_PATHS:
   row=frozen_rows.get(rel)
   _need(isinstance(row,dict) and type(row.get("bytes")) is int and isinstance(row.get("sha256"),str),
         "TRI_Q3_PARENT_PATCH_FREEZE_ROW:"+rel)
   raw=_read(root,"evidence/source/objects/"+row["sha256"],32*1024*1024)
   _need(len(raw)==row["bytes"] and _sha(raw)==row["sha256"],"TRI_Q3_PARENT_PATCH_CAS:"+rel)
   _need(reviewed_after[rel]=={"bytes":len(raw),"sha256":_sha(raw)},"TRI_Q3_PARENT_PATCH_REVIEW_BINDING:"+rel)
   parent_patch_rows[rel]=raw
  for rel in sorted(paths):
   if rel=="python/readiness_cell_cap_extension.py": continue
   if rel in parent_patch_rows:
    raw=parent_patch_rows[rel]
   else:
    raw=_read(root,rel,32*1024*1024)
   dest=mirror/rel;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(raw)
  return parent.apply_readiness_cell_cap_extension(mirror,config,caps,prior_caps)

def _tri_authority_selected(root):
 return any(_present(root,rel) for rel in (TRI_OWNER_REL,TRI_REVIEW_REL,TRI_ACTIVATION_REL))

def _tri_q3_chain_matches_pinned_authority(root):
 """Recognize only the exact historical Q3 chain that needs archived-source replay."""
 expected=((TRI_Q3_CANDIDATE_REF,),(TRI_Q3_OWNER_REF,),(TRI_Q3_REVIEW_REF,),(TRI_Q3_ACTIVATION_REF,))
 for (ref,) in expected:
  if not _present(root,ref["path"]): return False
  raw=_read(root,ref["path"],256*1024)
  if _ref(ref["path"],raw)!=ref: return False
 return True

def _tri_q3_parent_archive_available(root):
 """Replay the preserved parent only when its complete pinned source archive is present."""
 root=Path(root).resolve(strict=True)
 if not _present(root,TRI_Q3_MODULE_REL): return False
 freeze_rel="evidence/source/objects/"+TRI_Q3_RUNTIME99_FREEZE_SHA256
 if not _present(root,freeze_rel): return False
 try:
  raw=_read(root,freeze_rel,16*1024*1024)
  return len(raw)==TRI_Q3_RUNTIME99_FREEZE_BYTES and _sha(raw)==TRI_Q3_RUNTIME99_FREEZE_SHA256
 except (OSError,ReadinessCellCapExtensionError):
  return False

def _apply_three_cell_extension(root,config,caps,prior_caps):
 root=Path(root).resolve(strict=True); caps=dict(caps); prior_caps=dict(prior_caps or {})
 present={rel:_present(root,rel) for rel in (TRI_OWNER_REL,TRI_REVIEW_REL,TRI_ACTIVATION_REL)}
 contract=_json(_read(root,"python/readiness_budget_epoch_contract.json",2*MIB),"TRI_EPOCH_CONTRACT")
 current={cell:count+2 for cell,count in contract["scope"]["baseline_current_campaign_dispatches"].items()}
 current=_tri_q3_caps_from_preserved_parent(root,config,current,prior_caps)
 _need(caps==current and len(caps)==40,"TRI_BASE_CAP_MAP")
 _need(prior_caps==EXPECTED_AMENDMENT,"TRI_PRIOR_AMENDMENT_MAP")
 proposal_raw,proposal,proposed=_tri_validate_candidate(root,current)
 if not present[TRI_OWNER_REL]:
  _need(not present[TRI_REVIEW_REL] and not present[TRI_ACTIVATION_REL],"TRI_PARTIAL_AUTHORITY_CHAIN")
  return caps
 consent_raw=_read(root,TRI_OWNER_REL,64*1024)
 _need(_ref(TRI_OWNER_REL,consent_raw)==proposal["owner_consent_ref"],"TRI_OWNER_CONSENT_HASH")
 consent=_tri_validate_consent(proposal,consent_raw)
 if not present[TRI_REVIEW_REL]:
  _need(not present[TRI_ACTIVATION_REL],"TRI_PARTIAL_AUTHORITY_CHAIN")
  return caps
 review_raw,review=_tri_validate_review(root,proposal_raw,proposal,consent_raw,consent)
 if not present[TRI_ACTIVATION_REL]: return caps
 _tri_validate_activation(root,proposal_raw,consent_raw,review_raw,review,consent)
 return proposed

def apply_readiness_cell_cap_extension(root,config,caps,prior_caps=None):
 """Preserve the legacy Q3 path when the new three-cell selector is absent."""
 root=Path(root).resolve(strict=True)
 if _tri_authority_selected(root):
  # The new three-cell authority depends on the pinned Q3 parent. Reconstruct
  # that exact parent before validating the new selector; incomplete history
  # or malformed selected documents remain fail-closed.
  q3=_tri_q3_caps_from_preserved_parent(root,config,caps,prior_caps)
  return _apply_three_cell_extension(root,config,q3,prior_caps)
 if (_tri_q3_chain_matches_pinned_authority(root)
     and _tri_q3_parent_archive_available(root)):
  return _tri_q3_caps_from_preserved_parent(root,config,caps,prior_caps)
 # Ordinary Q3 consent/review/activation continues through its original
 # implementation. This path also preserves its legacy inactive defaults.
 return _apply_active_q3_extension(root,config,caps,prior_caps)
