"""Fail-closed, single-cell readiness cap extension.

This module is deliberately inert until owner consent, a separately pinned root
review, and an explicit activation document all bind the same candidate/scope.
It changes only the target cell's absolute cap; shared/global limits and ledger
accounting remain in their existing admission path.
"""
import hashlib,json,stat
from pathlib import Path,PurePosixPath

DIR="evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-q3-sf2-n1-v1"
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
 "python/budget_policy.py":{"bytes":40440,"sha256":"6130423f649d79c34faeb071c686effa243c2a70e44f54bd508871b138198f26"},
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
    path=Path(root).resolve(strict=True)/rel
    return path.exists() or path.is_symlink()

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

def apply_readiness_cell_cap_extension(root,config,caps,prior_caps=None):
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
