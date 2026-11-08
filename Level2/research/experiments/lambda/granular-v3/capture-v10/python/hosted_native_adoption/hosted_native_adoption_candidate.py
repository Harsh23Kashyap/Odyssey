"""Inactive, read-only native54 adoption prerequisite verifier. Never issues a gate."""
import argparse
import ast
import importlib.util
import re
import hashlib
import json
import stat
from pathlib import Path
SOURCE_SHA = "54d22f729c00594b08b956d4d877e61ef49f65678bf9c38cccebf9d9a11f458a"
RUN = 42029882842
HEAD = "f4520ea677477be6ce0ba43b4eee4e27e39f949f"
B = "evidence/qualification/bounded-async-chunk-commit-v1/"
W = B + "hosted-native-build-v1/workflow-v1/"
BASE = B + "post-phase-b-admission-audit-v1/"
MAX_JSON = 32 * 1024 * 1024

class Refused(ValueError):
    pass

def need(ok, reason):
    if not ok:
        raise Refused(reason)

def regular(root, rel):
    p = Path(rel)
    need(not p.is_absolute() and ".." not in p.parts and p.parts, "UNSAFE_PATH")
    at = root
    for part in p.parts:
        at = at / part
        need(not at.is_symlink(), "SYMLINK")
    need(at.is_file() and stat.S_ISREG(at.stat().st_mode), "REGULAR_FILE_REQUIRED:" + rel)
    return at

def digest(p):
    h = hashlib.sha256()
    with p.open("rb") as f:
        for data in iter(lambda: f.read(1024 * 1024), b""):
            h.update(data)
    return h.hexdigest()

def json_read(p):
    need(p.stat().st_size <= MAX_JSON, "JSON_SIZE_LIMIT")
    def pairs(rows):
        d = {}
        for k, v in rows:
            need(k not in d, "DUPLICATE_JSON_KEY")
            d[k] = v
        return d
    return json.loads(p.read_text(), object_pairs_hook=pairs)

def pinned(root, row):
    p = regular(root, row["path"])
    need(p.stat().st_size == row["bytes"] and digest(p) == row["sha256"], "REFERENCE_IDENTITY:" + row["path"])
    return json_read(p)

CONTROLLER_CONFIG_PATH = "config/model-protocol.json"
CONTROLLER_GATE_PATH = "python/current_native_qualification_transition.py"
CONTROLLER_AUTHORITY_PATH = "evidence/qualification/readiness-budget-epoch-v1/native-epoch-successor-v1/model-cap-batched-transition-v1/native-transition-authority-v6.json"
CONTROLLER_BRIDGE_PATHS = frozenset(['config/model-protocol.json', 'python/budget_policy.py', 'python/campaign.py', 'python/controller.py', 'python/current_native_qualification_transition.py', 'python/hosted_native_adoption/hosted_native_adoption_candidate.py', 'python/local_native_qualification_compatibility.py', 'python/model_production_adapter/analysis/model-protocol.json', 'python/model_production_adapter/runtime/adapter-pins.json', 'python/model_production_adapter/runtime/core.py', 'python/model_production_adapter/runtime/schema4.py', 'python/models.py', 'python/readiness_budget_epoch_admission.py', 'python/readiness_budget_epoch_policy.py', 'python/readiness_cell_cap_extension.py', 'tests/test_readiness_budget_epoch_admission.py', 'tests/test_readiness_budget_epoch_policy.py'])
RUNTIME99_PREFREEZE_REVIEW_PATH = "{source_review_dir}/prefreeze-source-root-review-v1.json"

def _active_prefreeze_review_rel(root):
    """Resolve this exact controller epoch without reusing a predecessor review."""
    if "{source_review_dir}" not in RUNTIME99_PREFREEZE_REVIEW_PATH:
        return RUNTIME99_PREFREEZE_REVIEW_PATH
    gate_path = regular(root, CONTROLLER_GATE_PATH)
    spec = importlib.util.spec_from_file_location("runtime99_prefreeze_selector_gate", gate_path)
    need(spec is not None and spec.loader is not None, "RUNTIME99_PREFREEZE_GATE_IMPORT")
    gate = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gate)
    selector = getattr(gate, "RUNTIME99_SOURCE_REVIEW_PATH", None)
    need(isinstance(selector, str) and selector and not Path(selector).is_absolute()
         and all(part not in ("", ".", "..") for part in selector.split("/")),
         "RUNTIME99_PREFREEZE_SELECTOR_MISSING_OR_UNSAFE")
    return RUNTIME99_PREFREEZE_REVIEW_PATH.format(source_review_dir=Path(selector).parent.as_posix())


def runtime99_controller_source_bridge(root):
    """Verify a root-reviewed prefreeze plan for the exact current runtime99 source patch."""
    root = Path(root).resolve()
    review_rel = _active_prefreeze_review_rel(root)
    review_path = regular(root, review_rel)
    review = json_read(review_path)
    need(review.get("schema") == "runtime99-controller-prefreeze-source-plan-root-review-v1"
         and review.get("status") == "ROOT_REVIEWED_RUNTIME99_CONTROLLER_PREFREEZE_SOURCE_PLAN"
         and review.get("reviewed_by") == "root"
         and review.get("parent_runtime") is not None
         and review.get("campaign_admission") is False
         and review.get("deployment_authorized") is False
         and review.get("dispatch_authorized") is False
         and review.get("query_invoked") is False,
         "RUNTIME99_PREFREEZE_REVIEW_STATE")
    gate_path = regular(root, CONTROLLER_GATE_PATH)
    spec = importlib.util.spec_from_file_location("runtime99_prefreeze_gate", gate_path)
    gate = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gate)
    need(review.get("parent_runtime") == gate.RUNTIME99_SOURCE_PARENT,
         "RUNTIME99_PREFREEZE_PARENT")
    staged_ref = review.get("staged_manifest_ref")
    result_ref = review.get("preflight_result_ref")
    need(isinstance(staged_ref, dict) and set(staged_ref) == {"path", "bytes", "sha256"}
         and isinstance(result_ref, dict) and set(result_ref) == {"path", "bytes", "sha256"},
         "RUNTIME99_PREFREEZE_REFS")
    manifest = pinned(root, staged_ref)
    result_file = regular(root, result_ref["path"])
    need(result_file.stat().st_size == result_ref["bytes"] and digest(result_file) == result_ref["sha256"],
         "RUNTIME99_PREFLIGHT_RESULT_REF")
    saved_result = json_read(result_file)
    allocation = json_read(regular(root, "config/telemetry-allocation-contract-v2.json"))
    actual = gate.preflight_runtime99_controller_successor(root, allocation, staged_ref)
    need(saved_result == actual, "RUNTIME99_PREFLIGHT_RESULT_REPLAY")
    paths = actual.get("source_patch_paths")
    need(review.get("allowed_source_paths") == paths
         and review.get("source_patch_map") == actual.get("source_patch_map")
         and review.get("native_parent_proof_refs") == actual.get("prior_native_proof_refs"),
         "RUNTIME99_PREFREEZE_PATCH_BINDING")
    rows = {row["path"]:row for row in manifest.get("files", [])}
    for rel in paths:
        row = rows.get(rel)
        need(isinstance(row, dict), "RUNTIME99_PREFREEZE_MANIFEST_ROW:" + rel)
        live = regular(root, rel)
        need(live.stat().st_size == row.get("staged_bytes")
             and digest(live) == row.get("staged_sha256")
             and stat.S_IMODE(live.stat().st_mode) == row.get("staged_mode"),
             "RUNTIME99_PREFREEZE_INSTALLED_BYTES:" + rel)
    parent_freeze = pinned(root, actual["parent_refs"]["freeze"])
    parent_rows = {row["path"]:row for row in parent_freeze.get("artifacts", [])}
    return {"status":"ROOT_REVIEWED_RUNTIME99_PREFREEZE_SOURCE_PLAN_VERIFIED_NOT_ADMISSION",
            "source_patch_paths":paths,"source_patch_map":actual["source_patch_map"],
            "parent_rows":parent_rows,"parent_freeze_sha256":actual["runtime_parent"]["source_freeze_sha256"],
            "review_ref":{"path":review_rel,"bytes":review_path.stat().st_size,
                          "sha256":digest(review_path)},"campaign_admission":False,
            "deployment_authorized":False,"dispatch_authorized":False}

def controller_config_bridge(root, archived_row):
    """Exact reviewed controller-only source delta; no fresh freeze or test waiver."""
    root = Path(root).resolve()
    need(archived_row["path"] == CONTROLLER_CONFIG_PATH, "CONTROLLER_CONFIG_ONLY")
    config = regular(root, CONTROLLER_CONFIG_PATH)
    before = regular(root, "evidence/source/objects/" + archived_row["sha256"])
    need(before.stat().st_size == archived_row["bytes"] and digest(before) == archived_row["sha256"]
         and stat.S_IMODE(before.stat().st_mode) == archived_row["mode"], "CONTROLLER_CONFIG_ARCHIVED_BEFORE")
    need(stat.S_IMODE(config.stat().st_mode) == archived_row["mode"], "CONTROLLER_CONFIG_MODE_CHANGED")
    gate_path = regular(root, CONTROLLER_GATE_PATH); raw = gate_path.read_bytes()
    prefreeze_path = root / _active_prefreeze_review_rel(root)
    runtime_bridge = None
    if prefreeze_path.exists() or prefreeze_path.is_symlink():
        need(not prefreeze_path.is_symlink(), "RUNTIME99_PREFREEZE_REVIEW_SYMLINK")
        runtime_bridge = runtime99_controller_source_bridge(root)
        parent_row = runtime_bridge["parent_rows"].get(CONTROLLER_CONFIG_PATH)
        need(isinstance(parent_row, dict)
             and parent_row.get("path") == CONTROLLER_CONFIG_PATH
             and parent_row.get("archived_path") == "evidence/source/objects/" + str(parent_row.get("sha256"))
             and type(parent_row.get("bytes")) is int
             and isinstance(parent_row.get("sha256"), str)
             and config.stat().st_size == parent_row["bytes"]
             and digest(config) == parent_row["sha256"],
             "RUNTIME99_CONTROLLER_CONFIG_PARENT_BYTES")
        parent_config = {"bytes": parent_row["bytes"], "sha256": parent_row["sha256"]}
        return {"status": "LOCAL_CONTROLLER_CONFIG_BYTES_NATIVE_PROOF_CHECKED_NOT_ADMISSION",
                "runtime99_source_bridge": runtime_bridge["status"],
                "runtime99_parent_freeze_sha256": runtime_bridge["parent_freeze_sha256"],
                "config_before": {"bytes": archived_row["bytes"], "sha256": archived_row["sha256"]},
                "config_after": parent_config,
                "mode_unchanged": archived_row["mode"],
                "native_source_manifest_sha256": SOURCE_SHA,
                "campaign_admission": False, "deployment_authorized": False,
                "full_successor_transition_review": "REQUIRED_AFTER_FREEZE_AND_REKEY"}
    literals = {node.targets[0].id: ast.literal_eval(node.value) for node in ast.parse(raw).body
                if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name)
                and node.targets[0].id in ("AUTHORITY_PATH", "AUTHORITY_SHA256")}
    need(literals.get("AUTHORITY_PATH") == CONTROLLER_AUTHORITY_PATH and isinstance(literals.get("AUTHORITY_SHA256"), str)
         and re.fullmatch(r"[0-9a-f]{64}", literals["AUTHORITY_SHA256"]), "CONTROLLER_AUTHORITY_LITERAL")
    authority_path = regular(root, CONTROLLER_AUTHORITY_PATH); authority_raw = authority_path.read_bytes()
    need(hashlib.sha256(authority_raw).hexdigest() == literals["AUTHORITY_SHA256"], "CONTROLLER_AUTHORITY_HASH")
    authority = json.loads(authority_raw)
    normalized, count = re.subn(rb'(?m)^AUTHORITY_SHA256="[0-9a-f]{64}"$', b"AUTHORITY_SHA256=None", raw)
    need(count == 1 and hashlib.sha256(normalized).hexdigest() == authority.get("normalized_gate_sha256"), "CONTROLLER_GATE_BODY")
    need(authority.get("schema") == "native-qualified-readiness-epoch-authority-v1"
         and authority.get("status") == "ROOT_APPROVED_NATIVE_READINESS_EPOCH_AUTHORITY"
         and set(authority.get("cumulative_controller_patches", {})) == CONTROLLER_BRIDGE_PATHS
         and set(authority.get("readiness_epoch_controller_patches", {})) <= CONTROLLER_BRIDGE_PATHS, "CONTROLLER_AUTHORITY_SCOPE")
    spec = importlib.util.spec_from_file_location("exact_current_controller_native_gate", gate_path)
    gate = importlib.util.module_from_spec(spec); spec.loader.exec_module(gate)
    need(gate.load_authority(root) == authority, "CONTROLLER_AUTHORITY_RECOMPUTE")
    parent = gate.read_json(root, authority["parent_native_authority"], 2 * gate.MIB)
    native = gate.read_json(root, parent["native_v3_qualification"], 2 * gate.MIB)
    native_result = gate.read_json(root, parent["native_v3_verifier_result"], 2 * gate.MIB)
    archive = gate.read_json(root, parent["full_archive_closure"], 4 * gate.MIB)
    allocation = json.loads(regular(root, "config/telemetry-allocation-contract-v2.json").read_bytes())
    # Source-only pre-freeze replay: validate the immutable qualified parent and
    # source16 chain without requiring the future freeze/build/review graph.
    link = gate._verify_source16_link(root, authority, native, native_result, archive, allocation)
    need(isinstance(link, tuple) and len(link) == 13, "SOURCE16_REPLAY_RESULT")
    parent_map, active, source16_cumulative = link[7], link[9], link[10]
    from campaign import source_identity
    live_identity = source_identity(root, allow_pending_approvals=True)
    live = gate.source_rows(live_identity)
    if runtime_bridge is not None:
        for rel in runtime_bridge["source_patch_paths"]:
            before = runtime_bridge["parent_rows"].get(rel)
            if before is None: live.pop(rel, None)
            else: live[rel] = {"bytes":before["bytes"],"sha256":before["sha256"]}
    need(gate.source_map_sha256(active) == authority["active_source_map_sha256"], "CONTROLLER_PARENT_SOURCE_MAP")
    incremental = gate.exact_delta(active, live, authority["readiness_epoch_controller_patches"], root)
    changed = gate.exact_delta(parent_map, live, authority["cumulative_controller_patches"], root)
    need(sorted(set(source16_cumulative) | set(incremental)) == changed, "CONTROLLER_SOURCE16_DELTA_COMPOSITION")
    # The source16/native parent rows are replayed from their immutable CAS
    # objects. Installed successor bytes are checked independently by the
    # runtime99 prefreeze manifest verifier.
    if runtime_bridge is not None:
        current_gate.verify_changed_source_bytes(root, changed, live, source_objects=True)
    else:
        gate.verify_changed_source_bytes(root, changed, live)
    patch = authority["cumulative_controller_patches"][CONTROLLER_CONFIG_PATH]
    need(parent_map.get(CONTROLLER_CONFIG_PATH) == {"bytes": archived_row["bytes"], "sha256": archived_row["sha256"]}, "CONTROLLER_CONFIG_NATIVE_PARENT")
    need(patch["before"] == {"bytes": archived_row["bytes"], "sha256": archived_row["sha256"]}
         and patch["after"] == {"bytes": config.stat().st_size, "sha256": digest(config)}, "CONTROLLER_CONFIG_EXACT_BEFORE_AFTER")
    return {"status": "LOCAL_CONTROLLER_CONFIG_BYTES_NATIVE_PROOF_CHECKED_NOT_ADMISSION", "authority_sha256": literals["AUTHORITY_SHA256"],
            "changed_controller_paths": changed, "incremental_controller_paths": incremental, "config_before": patch["before"], "config_after": patch["after"],
            "mode_unchanged": archived_row["mode"], "native_source_manifest_sha256": SOURCE_SHA,
            "campaign_admission": False, "deployment_authorized": False,
            "full_successor_transition_review": "REQUIRED_AFTER_FREEZE_AND_REKEY"}

def check_sources(root, manifest):
    need(manifest["path_count"] == 24408 and len(manifest["members"]) == 24408, "SOURCE_MEMBER_COUNT")
    expected = {}
    bridge = None
    runtime_bridge = None
    current_bytes = 0
    for row in manifest["members"]:
        rel = row["path"]
        need(rel not in expected, "DUPLICATE_SOURCE")
        p = regular(root, rel)
        need(stat.S_IMODE(p.stat().st_mode) == row["mode"], "SOURCE_MODE_CHANGED:" + rel)
        if p.stat().st_size != row["bytes"] or digest(p) != row["sha256"]:
            if rel == CONTROLLER_CONFIG_PATH:
                bridge = controller_config_bridge(root, row)
            else:
                if runtime_bridge is None:
                    runtime_bridge = runtime99_controller_source_bridge(root)
                need(rel in runtime_bridge["source_patch_paths"], "SOURCE_CHANGED:" + rel)
                parent = runtime_bridge["parent_rows"].get(rel)
                need(isinstance(parent,dict) and parent.get("bytes")==row["bytes"]
                     and parent.get("sha256")==row["sha256"],
                     "SOURCE_ARCHIVE_PARENT_MISMATCH:" + rel)
        current_bytes += p.stat().st_size
        expected[rel] = row
    actual = set()
    excluded = set(manifest["excluded_build_outputs"])
    need(excluded == {"target", "crates/granular-trace/target", "crates/telemetry-fixed-heap/target", "crates/telemetry-shared-ring/target"}, "SOURCE_EXCLUSIONS")
    for prefix in (".cargo", "config", "crates", "src", "vendor"):
        for p in (root / prefix).rglob("*"):
            rel = p.relative_to(root).as_posix()
            if any(rel == e or rel.startswith(e + "/") for e in excluded):
                continue
            need(not p.is_symlink(), "SOURCE_SYMLINK")
            if p.is_file():
                if prefix != "vendor" and ("__pycache__" in p.parts or p.suffix == ".pyc"):
                    continue
                actual.add(rel)
    actual.update(("Cargo.toml", "Cargo.lock"))
    need(actual == set(expected), "SOURCE_PATHSET_DRIFT")
    coverage = manifest["vendor_checksum_coverage"]
    need(coverage["package_checksum_manifests"] == 440 and coverage["declared_files"] == 21302, "VENDOR_COVERAGE")
    return {"members": len(expected), "source_bytes": current_bytes, "archived_source_bytes": sum(x["bytes"] for x in expected.values()), "controller_config_bridge": bridge, "runtime99_controller_source_bridge": runtime_bridge}

def retention(row, mode, artifact):
    need(row["status"] == "PRESERVED_FULL_GET_VERIFIED" and row["mode"] == mode
         and row["run_id"] == RUN and row["head_sha"] == HEAD
         and row["source_manifest_sha256"] == SOURCE_SHA, "RETENTION_CONTEXT")
    need(row["artifact_id"] == artifact[0] and row["artifact_bytes"] == artifact[1]
         and row["artifact_sha256"] == artifact[2], "ARTIFACT_IDENTITY")
    need(row["get"]["bytes"] == artifact[1] and row["get"]["sha256"] == artifact[2]
         and row["get"]["etag"] == row["put"]["etag"] and row["put"]["status"] == 200, "ARCHIVE_FULL_GET")
    need(row["s3_bucket"] == "harsh-lambda-full-v1-356764711652"
         and row["s3_key"] == "campaigns/lambda-granular-v3-capture-r10/qualification/native-results/run-42029882842/artifact-" + str(artifact[0]) + ".zip", "ARCHIVE_SCOPE")

def check_terminal(d, status, toolchain, source_review):
    need(d["status"] == status and d["source_manifest_sha256"] == SOURCE_SHA
         and d["source_review_sha256"] == source_review and d["toolchain_manifest_sha256"] == toolchain
         and d["source_unchanged_after_build"] is True and d["toolchain_unchanged_after_run"] is True, "TERMINAL_BINDING")
    need(d["host_target"] == "x86_64-unknown-linux-gnu" and d["aws_called"] is False
         and d["lambda_invoked"] is False and d["deployed"] is False, "TERMINAL_SCOPE")
    need(d["commands"] and all(x["exit_code"] == 0 for x in d["commands"]), "COMMAND_FAILURE")

def elf(root, row, role):
    p = regular(root, row["path"])
    need(p.stat().st_size == row["bytes"] and digest(p) == row["sha256"]
         and stat.S_IMODE(p.stat().st_mode) == 0o755, "ELF_IDENTITY")
    with p.open("rb") as f:
        h = f.read(64)
        need(len(h) == 64 and h[:7] == b"\x7fELF\x02\x01\x01" and int.from_bytes(h[18:20], "little") == 62, "ELF_ARCHITECTURE")
        if role == "static-telemetry-launcher":
            off = int.from_bytes(h[32:40], "little")
            size = int.from_bytes(h[54:56], "little")
            count = int.from_bytes(h[56:58], "little")
            need(count > 0 and size >= 56 and off >= 64 and off + size * count <= p.stat().st_size, "ELF_PROGRAM_HEADERS")
            for i in range(count):
                f.seek(off + i * size)
                need(int.from_bytes(f.read(4), "little") != 3, "LAUNCHER_PT_INTERP")

def inspect(root, pin_path=None, check_source=True):
    root = Path(root).resolve()
    pins = json_read(regular(root, pin_path or BASE + "adoption-pins-v1.json"))
    need(pins["schema"] == "inactive-native54-adoption-pins-v1", "PINS_SCHEMA")
    refs = {k: pinned(root, v) for k, v in pins["references"].items()}
    need(pins["references"]["source"]["sha256"] == SOURCE_SHA, "SOURCE_PIN")
    source = check_sources(root, refs["source"]) if check_source else {"not_checked": True}
    reverse = refs["reverse_coverage"]
    need(len(reverse["current_compiler_inputs_absent_from_candidate"]) == 9, "PROVENANCE_COUNT")
    need(not reverse["candidate_members_not_classified_compiler_inputs"], "REVERSE_COVERAGE")
    for row in reverse["current_compiler_inputs_absent_from_candidate"]:
        p = regular(root, row["path"])
        need(p.stat().st_size == row["bytes"] and digest(p) == row["sha256"], "PROVENANCE_CHANGED")
    build, tests = refs["build_terminal"], refs["test_terminal"]
    toolsha = pins["references"]["toolchain_manifest"]["sha256"]
    reviewsha = pins["references"]["source_review"]["sha256"]
    check_terminal(build, "BUILT_NOT_DEPLOYED", toolsha, reviewsha)
    check_terminal(tests, "NATIVE_TESTS_PASSED_NOT_RELEASE_BUILD", toolsha, reviewsha)
    need(build["commands"] == pins["build_commands"] and tests["commands"] == pins["test_commands"], "COMMAND_OR_PROFILE_DRIFT")
    need(tests["test_supplement_sha256"] == pins["references"]["test_supplement"]["sha256"]
         and tests["test_supplement_review_sha256"] == pins["references"]["test_review"]["sha256"]
         and tests["test_supplement_unchanged_after_run"] is True, "TEST_SUPPLEMENT")
    retention(refs["build_retention"], "build", [13417555770,111820620,"d4ca8ba0c46015091c524c84b89859d85eae32ffc6013d47b5ae98fa8f18f5bd"])
    retention(refs["test_retention"], "native-tests", [13415803244,77601480,"def480364822bdb3eb3d8e038ac0fea5d1bf3dc792f1553628bfa743d414bb8f"])
    need(build["artifacts"] == pins["native_artifacts"], "NATIVE_ARTIFACT_ROWS")
    need(build["toolchain_review_sha256"] == pins["references"]["toolchain_review"]["sha256"]
         and tests["toolchain_review_sha256"] == pins["references"]["toolchain_review"]["sha256"], "TOOLCHAIN_REVIEW")
    for mode in ("build", "test"):
        metadata, retained = refs[mode + "_metadata"], refs[mode + "_retention"]
        need(metadata["run_id"] == RUN and metadata["head_sha"] == HEAD
             and metadata["artifact_id"] == retained["artifact_id"]
             and metadata["artifact_sha256"] == retained["artifact_sha256"]
             and metadata["artifact_bytes"] == retained["artifact_bytes"], "METADATA_ARCHIVE_BINDING")
    metadata = refs["build_metadata"]
    need(len(metadata["terminal_artifact_bindings"]) == 3
         and all(x["matching_archived_elf"] is True for x in metadata["terminal_artifact_bindings"]), "ARCHIVED_ELF_BINDING")
    archived = {x["sha256"]: x for x in metadata["elf_identities"]}
    need(len(archived) == 3, "ARCHIVED_ELF_COUNT")
    for row in build["artifacts"]:
        x = archived.get(row["sha256"], {})
        need(x.get("bytes") == row["bytes"] and x.get("mode") == row["mode"]
             and x.get("valid_elf") is True and x.get("machine") == "EM_X86_64"
             and x.get("endianness") == "little", "ARCHIVED_ELF_IDENTITY")
        if row["role"] == "static-telemetry-launcher":
            need(x.get("has_pt_interp") is False, "ARCHIVED_LAUNCHER_DYNAMIC")

    return {"schema":"inactive-native54-adoption-inspection-v1", "status":"INSPECTED_NOT_ADOPTED_NOT_ADMITTED",
            "source":source, "pins_sha256":digest(regular(root,pin_path or BASE+"adoption-pins-v1.json")),
            "execution_allowed":False, "campaign_admission":False,
            "remaining_prerequisites":["reviewed actual Phase B production qualification", "locally staged and rehashed three ELF files", "root-reviewed adoption contract", "fresh global freeze and packaging integration"]}

def verify_execution(root, staged, phase_b=None, root_review=None):
    report = inspect(root)
    need(phase_b is not None, "PHASE_B_REQUIRED")
    need(root_review is not None, "ROOT_REVIEW_REQUIRED")
    # Candidate deliberately cannot authorize execution; receipt schema and full
    # production qualification are reviewed after actual Phase B, not invented.
    for role, row in staged.items():
        elf(Path(root).resolve(), row, role)
    raise Refused("INACTIVE_CANDIDATE_NO_EXECUTION_OR_ADMISSION_ROUTE")

def main():
    p=argparse.ArgumentParser();p.add_argument("--root",type=Path,required=True);p.add_argument("--inspect",action="store_true")
    a=p.parse_args()
    try:
        need(a.inspect,"INACTIVE_ONLY_INSPECT_SUPPORTED")
        print(json.dumps(inspect(a.root),sort_keys=True))
    except (Refused,KeyError,OSError,ValueError) as e:
        print(json.dumps({"status":"REFUSED","reason":str(e),"campaign_admission":False}));return 2
    return 0
if __name__=="__main__":
    raise SystemExit(main())
