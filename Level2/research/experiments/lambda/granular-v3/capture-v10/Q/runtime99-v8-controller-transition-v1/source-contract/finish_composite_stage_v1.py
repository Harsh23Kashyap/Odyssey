from __future__ import annotations

import ast
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
HERE = ROOT / "Q/runtime99-v8-controller-transition-v1/source-contract"
STAGE = HERE / "staged"
CAP = "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1"
NATIVE = {
    "source_freeze_sha256":"99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084",
    "build_manifest_sha256":"2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b",
    "deployment_index_sha256":"ee0745761bfaf68125cf4051736e0e11ea2b5455d81b5fc21cee3af650ef7fee",
    "worker_package_sha256":"abb21034d154c6129e7dd73bfd63cc4e29f4f91759c0ac7245ac3daa375d1aad",
    "telemetry_layer_sha256":"eba0ae73fd2ec7a82d466fab5e705ae3e3a6ec94d5fdda2e679349fffe00224a",
    "function_prefix":"harsh-lambda-granular-v3-r10-g99a0fdc081f4-2731cf75",
}
CONTROLLER = {
    "source_freeze_ref":{"path":"evidence/source/freeze.json","bytes":15145652,"sha256":"c0c072092a217efc6bf4edbcf8cbc90fcc6d0f4d18358edf190321114ae66e4c"},
    "build_manifest_ref":{"path":"evidence/build/manifest.json","bytes":12278,"sha256":"38aa24566e350c42ff88837f3419070cc0ab6c65f3adaf0ad7af179b8534ed0a"},
}
CONTROLLER_HISTORY = {
    "source_freeze_ref":{"path":"Q/current-output-role-pretransition-source-bytes-v1/evidence/source/freeze.json","bytes":15145652,"sha256":"c0c072092a217efc6bf4edbcf8cbc90fcc6d0f4d18358edf190321114ae66e4c"},
    "build_manifest_ref":{"path":"Q/current-output-role-pretransition-source-bytes-v1/evidence/build/manifest.json","bytes":12278,"sha256":"38aa24566e350c42ff88837f3419070cc0ab6c65f3adaf0ad7af179b8534ed0a"},
}
CONTROLLER_CURRENT = {"freeze":CONTROLLER["source_freeze_ref"],"build":CONTROLLER["build_manifest_ref"]}
V8_CANDIDATE="Q/t7-w-output-role-operator-map-integration-v8/source-candidate-v1.json"
V8_REVIEW="Q/t7-w-output-role-operator-map-integration-v8/root-independent-review-v1.json"
V23_MANIFEST="Q/runtime99-controller-allowlist-v23/candidate-v1/staged-manifest-v23.json"
V23_PREFLIGHT="Q/runtime99-controller-allowlist-v23/candidate-v1/preflight-metadata-v1.json"
V23_BRIDGE=ROOT/"Q/runtime99-controller-allowlist-v23/candidate-v1/staged/python/runtime99_controller_bridge.py"

def sha(raw: bytes) -> str: return hashlib.sha256(raw).hexdigest()
def ref(path: str) -> dict:
    raw=(ROOT/path).read_bytes()
    return {"path":path,"bytes":len(raw),"sha256":sha(raw)}
def assignment(path: Path,name: str) -> set[str]:
    for node in ast.parse(path.read_text()).body:
        if isinstance(node,ast.Assign) and any(isinstance(x,ast.Name) and x.id==name for x in node.targets):
            value=node.value
            if isinstance(value,ast.Call) and isinstance(value.func,ast.Name) and value.func.id=="frozenset": value=value.args[0]
            return set(ast.literal_eval(value))
    raise ValueError("ASSIGNMENT_MISSING:"+name)
def replace_once(raw: bytes,old: bytes,new: bytes,label: str) -> bytes:
    if raw.count(old)!=1: raise ValueError("REPLACE_COUNT:"+label)
    return raw.replace(old,new,1)

def update_cap() -> None:
    p=STAGE/"python/readiness_cell_cap_extension.py"; raw=p.read_bytes()
    pairs=[
      (b'TRI_CANDIDATE_REL=TRI_DIR+"/candidate-v4.json"',b'TRI_CANDIDATE_REL=TRI_DIR+"/candidate-v5.json"'),
      (b'TRI_REVIEW_REL=TRI_DIR+"/root-review-v4.json"',b'TRI_REVIEW_REL=TRI_DIR+"/root-review-v5.json"'),
      (b'TRI_ACTIVATION_REL=TRI_DIR+"/activation-v4.json"',b'TRI_ACTIVATION_REL=TRI_DIR+"/activation-v5.json"'),
      (b'TRI_BRIDGE_DIR=TRI_DIR+"/controller-runtime99-bridge-candidate-v1"',b'TRI_BRIDGE_DIR=TRI_DIR+"/controller-runtime99-bridge-candidate-v2"'),
      (b'TRI_BRIDGE_CANDIDATE_REL=TRI_BRIDGE_DIR+"/bridge-candidate-v1.json"',b'TRI_BRIDGE_CANDIDATE_REL=TRI_BRIDGE_DIR+"/bridge-candidate-v2.json"'),
      (b'TRI_BRIDGE_REVIEW_REL=TRI_BRIDGE_DIR+"/root-review-v1.json"',b'TRI_BRIDGE_REVIEW_REL=TRI_BRIDGE_DIR+"/root-review-v2.json"'),
      (b'TRI_BRIDGE_ACTIVATION_REL=TRI_BRIDGE_DIR+"/activation-v1.json"',b'TRI_BRIDGE_ACTIVATION_REL=TRI_BRIDGE_DIR+"/activation-v2.json"'),
      (b'readiness-cell-cap-extension-three-cell-candidate-v4',b'readiness-cell-cap-extension-three-cell-candidate-v5'),
      (b'readiness-cell-cap-extension-three-cell-root-review-v4',b'readiness-cell-cap-extension-three-cell-root-review-v5'),
      (b'ROOT_REVIEWED_READINESS_THREE_CELL_CAP_EXTENSION_V4',b'ROOT_REVIEWED_READINESS_THREE_CELL_CAP_EXTENSION_V5'),
      (b'readiness-cell-cap-extension-three-cell-activation-v4',b'readiness-cell-cap-extension-three-cell-activation-v5'),
      (b'ACTIVE_FOR_THREE_CELL_CAP_EXTENSION_V4',b'ACTIVE_FOR_THREE_CELL_CAP_EXTENSION_V5'),
    ]
    for old,new in pairs:
        if new not in raw:
            raw=replace_once(raw,old,new,old.decode())
    p.write_bytes(raw)

def update_gate() -> None:
    p=STAGE/"python/current_native_qualification_transition.py"; raw=p.read_bytes()
    if b"RUNTIME99_CONTROLLER_PREIMAGE_ROW" not in raw:
        raise ValueError("GATE_PREIMAGE_BINDING_NOT_APPLIED")
    raw=re.sub(rb"(?m)^CONTROLLER_SOURCE_PARENT = .*?$",
        ("CONTROLLER_SOURCE_PARENT = "+repr(CONTROLLER)).encode(),raw,count=1)
    raw=re.sub(rb"(?m)^CONTROLLER_SOURCE_PARENT_HISTORY = .*?$",
        ("CONTROLLER_SOURCE_PARENT_HISTORY = "+repr(CONTROLLER_HISTORY)).encode(),raw,count=1)
    marker=("CONTROLLER_SOURCE_PARENT_HISTORY = "+repr(CONTROLLER_HISTORY)+"\n").encode()
    if b"CONTROLLER_SOURCE_CURRENT =" not in raw:
        raw=replace_once(raw,marker,marker+("CONTROLLER_SOURCE_CURRENT = "+repr(CONTROLLER_CURRENT)+"\n").encode(),"controller-current-parent-constant")
    # The preflight checks the live canonical C0c/38aa files; later source
    # transition records bind immutable snapshot refs in CONTROLLER_SOURCE_PARENT.
    raw=raw.replace(b'CONTROLLER_SOURCE_PARENT["freeze"]',b'CONTROLLER_SOURCE_CURRENT["freeze"]')
    raw=raw.replace(b'CONTROLLER_SOURCE_PARENT["build"]',b'CONTROLLER_SOURCE_CURRENT["build"]')
    raw=raw.replace(b'"controller_source_parent":CONTROLLER_SOURCE_CURRENT,',b'"controller_source_parent":CONTROLLER_SOURCE_PARENT,')
    raw=raw.replace(b'"controller_source_predecessor_refs":CONTROLLER_SOURCE_PARENT_HISTORY,',b'"controller_source_current_refs":CONTROLLER_SOURCE_CURRENT,')
    p.write_bytes(raw)
    return
    if b"CONTROLLER_SOURCE_PARENT =" not in raw:
        marker=b'RUNTIME99_CONTROLLER_PATCH_PATHS = frozenset({'
        block=(f'''CONTROLLER_SOURCE_PARENT = {CONTROLLER!r}\nCONTROLLER_SOURCE_PARENT_HISTORY = {CONTROLLER_HISTORY!r}\n\n''').encode()
        raw=replace_once(raw,marker,block+marker,"controller-source-parent-constants")
    # Keep the strict 99 parent baseline and rekey semantics intact. The composite
    # preflight separately proves that its starting canonical controller source is C0c/38aa.
    old=b'''    parent_rows = source_rows(freeze)\n    planned = {}\n'''
    new=b'''    parent_rows = source_rows(freeze)\n    controller_freeze_raw = read_ref(root, CONTROLLER_SOURCE_PARENT["freeze"], 32*MIB)\n    controller_build_raw = read_ref(root, CONTROLLER_SOURCE_PARENT["build"], 2*MIB)\n    need(sha(controller_freeze_raw) == CONTROLLER_SOURCE_PARENT["freeze"]["sha256"]\n         and sha(controller_build_raw) == CONTROLLER_SOURCE_PARENT["build"]["sha256"],\n         "RUNTIME99_CONTROLLER_SOURCE_PREIMAGE")\n    controller_freeze = json.loads(controller_freeze_raw)\n    controller_build = json.loads(controller_build_raw)\n    need(controller_build.get("source_freeze_sha256") == CONTROLLER_SOURCE_PARENT["freeze"]["sha256"],\n         "RUNTIME99_CONTROLLER_BUILD_PREIMAGE")\n    controller_rows = source_rows(controller_freeze)\n    planned = {}\n'''
    raw=replace_once(raw,old,new,"preflight-controller-parent")
    old=b'''    need(manifest.get("status") == "RUNTIME99_V8_COMPOSITE_SOURCE_CANDIDATE_PENDING_REVIEW"\n         and manifest.get("parent_freeze_sha256") == RUNTIME99_SOURCE_PARENT["source_freeze_sha256"]\n         and isinstance(rows, list), "RUNTIME99_PREFLIGHT_MANIFEST")\n'''
    new=b'''    need(manifest.get("status") == "RUNTIME99_V8_COMPOSITE_SOURCE_CANDIDATE_PENDING_REVIEW"\n         and manifest.get("parent_freeze_sha256") == RUNTIME99_SOURCE_PARENT["source_freeze_sha256"]\n         and manifest.get("controller_source_parent") == CONTROLLER_SOURCE_PARENT\n         and isinstance(rows, list), "RUNTIME99_PREFLIGHT_MANIFEST")\n'''
    raw=replace_once(raw,old,new,"preflight-controller-binding")
    # For each source row, retain the exact current C0c before-image as well as
    # the native99 parent row used by strict cumulative transition validation.
    old=b'''        path = row.get("path")\n        if row.get("candidate_new_file") or row.get("staged_sha256") != row.get("parent_source_sha256"):\n'''
    new=b'''        path = row.get("path")\n        current_row = controller_rows.get(path)\n        declared_current = row.get("current_controller_source")\n        expected_current = None if current_row is None else current_row\n        need(declared_current == expected_current, "RUNTIME99_CONTROLLER_PREIMAGE_ROW:" + str(path))\n        if row.get("candidate_new_file") or row.get("staged_sha256") != row.get("parent_source_sha256"):\n'''
    raw=replace_once(raw,old,new,"preflight-row-controller-preimage")
    old=b'''            "staged_manifest_ref":staged_manifest_ref,\n            "prior_native_proof_refs":prior.get("binding",{}).get("proof_refs",[]),\n'''
    new=b'''            "staged_manifest_ref":staged_manifest_ref,\n            "controller_source_parent":CONTROLLER_SOURCE_PARENT,\n            "controller_source_predecessor_refs":CONTROLLER_SOURCE_PARENT_HISTORY,\n            "prior_native_proof_refs":prior.get("binding",{}).get("proof_refs",[]),\n'''
    raw=replace_once(raw,old,new,"preflight-controller-output")
    # Strict candidate and root review bind source predecessor separately from runtime.
    old=b'''         and candidate.get("runtime_parent") == RUNTIME99_SOURCE_PARENT,\n         "RUNTIME99_SOURCE_CANDIDATE_STATE")\n'''
    new=b'''         and candidate.get("runtime_parent") == RUNTIME99_SOURCE_PARENT\n         and candidate.get("controller_source_parent") == CONTROLLER_SOURCE_PARENT,\n         "RUNTIME99_SOURCE_CANDIDATE_STATE")\n'''
    raw=replace_once(raw,old,new,"strict-controller-source-parent")
    old=b'''         and review.get("runtime_parent")==RUNTIME99_SOURCE_PARENT\n         and review.get("successor_freeze_ref")==successor_freeze_ref\n'''
    new=b'''         and review.get("runtime_parent")==RUNTIME99_SOURCE_PARENT\n         and review.get("controller_source_parent")==CONTROLLER_SOURCE_PARENT\n         and review.get("successor_freeze_ref")==successor_freeze_ref\n'''
    raw=replace_once(raw,old,new,"review-controller-source-parent")
    p.write_bytes(raw)

def main() -> None:
    update_cap(); update_gate()
    stage=json.loads((HERE/"composite-stage-v1.json").read_bytes())
    native_freeze_path=ROOT/"evidence/source/objects/99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084"
    native_freeze=json.loads(native_freeze_path.read_bytes())
    native_rows={row["path"]:{"bytes":row["bytes"],"sha256":row["sha256"]} for row in native_freeze["artifacts"]}
    v8=json.loads((ROOT/V8_CANDIDATE).read_bytes())
    v8_paths={row["path"] for row in v8["files"]}
    v23_paths=assignment(V23_BRIDGE,"ALLOWED_CONTROLLER_PATCHES")
    allowed=v8_paths|v23_paths
    files=[]; patch_map={}
    for row in stage["files"]:
        path=row["path"]; before=native_rows.get(path); after={"bytes":row["after"]["bytes"],"sha256":row["after"]["sha256"]}
        current=row.get("current_c0c_before",row.get("current_controller_before"))
        files.append({"path":path,"parent_runtime_before":before,"current_controller_before":current,
                      "after":{**after,"mode":row["after"]["mode"]},"v8_overlay":row["v8_overlay"]})
        if before!=after: patch_map[path]={"before":before,"after":after}
    if set(patch_map)!=allowed:
        raise ValueError(f"CUMULATIVE_PATCH_SET_MISMATCH:{len(patch_map)}:{len(allowed)}:{sorted(allowed-set(patch_map))}")
    stage.update({
      "schema":"runtime99-v8-composite-source-contract-v1",
      "status":"CUMULATIVE_25_PARENT99_SOURCE_SCOPE_STAGED_NOT_INSTALLED",
      "controller_source_parent":CONTROLLER,
      "immutable_controller_source_parent_snapshots":CONTROLLER_HISTORY,
      "parent_runtime":NATIVE,
      "v8_candidate_ref":ref(V8_CANDIDATE),
      "v8_root_review_ref":ref(V8_REVIEW),
      "v23_stage_manifest_ref":ref(V23_MANIFEST),
      "v23_preflight_metadata_ref":ref(V23_PREFLIGHT),
      "allowed_source_paths":sorted(allowed),
      "source_patch_paths":sorted(patch_map),
      "source_patch_map":patch_map,
      "files":files,
      "campaign_admission":False,"deployment_authorized":False,
      "native_requalification_claimed":False,"canonical_changed":False,
    })
    (HERE/"composite-stage-v1.json").write_text(json.dumps(stage,sort_keys=True,indent=2)+"\n")
    manifest_rows=[]
    for row in files:
        parent=row["parent_runtime_before"]
        current=row["current_controller_before"]
        after=row["after"]
        manifest_rows.append({
            "path":row["path"],
            "candidate_new_file":parent is None,
            "parent_source_bytes":None if parent is None else parent["bytes"],
            "parent_source_sha256":None if parent is None else parent["sha256"],
            "current_controller_source":None if current is None else {"bytes":current["bytes"],"sha256":current["sha256"]},
            "staged_bytes":after["bytes"],"staged_sha256":after["sha256"],"staged_mode":after["mode"],
        })
    manifest={"schema":"runtime99-v8-composite-source-staged-manifest-v1",
        "status":"RUNTIME99_V8_COMPOSITE_SOURCE_CANDIDATE_PENDING_REVIEW",
        "parent_freeze_sha256":NATIVE["source_freeze_sha256"],
        "parent_build_sha256":NATIVE["build_manifest_sha256"],
        "controller_source_parent":CONTROLLER,
        "immutable_controller_source_parent_snapshots":CONTROLLER_HISTORY,
        "files":manifest_rows,"allowed_source_paths":sorted(allowed),
        "source_patch_paths":sorted(patch_map),"source_patch_map":patch_map,
        "campaign_admission":False,"deployment_authorized":False,"native_requalification_claimed":False}
    (HERE/"staged-manifest-v1.json").write_text(json.dumps(manifest,sort_keys=True,indent=2)+"\n")
    print(json.dumps({"status":"COMPOSITE_STAGE_FINALIZED","files":len(files),
                      "allowed":len(allowed),"cumulative_delta":len(patch_map),
                      "contract_path":"Q/runtime99-v8-controller-transition-v1/source-contract/composite-stage-v1.json",
                      "preflight_manifest_path":"Q/runtime99-v8-controller-transition-v1/source-contract/staged-manifest-v1.json"},sort_keys=True))

if __name__=="__main__": main()
