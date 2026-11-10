"""Validate the composed allocation evidence for the currently frozen native build."""

import hashlib
import json
from pathlib import Path

MIB = 1024**2


def require(condition, message):
    if not condition:
        raise ValueError(message)


def file_ref(root, path):
    root = root.resolve()
    relative = Path(path)
    require(not relative.is_absolute() and ".." not in relative.parts and bool(relative.parts),
            "allocation evidence path must be relative to the capture root")
    require(all("reserve" not in part.casefold() and "sealed" not in part.casefold()
                for part in relative.parts), "allocation evidence path is outside this qualification")
    full = root
    for component in relative.parts:
        full = full / component
        require(not full.is_symlink(), "allocation evidence cannot use symlinks")
    require(full.is_file(), "missing allocation evidence: " + str(relative))
    with full.open("rb") as stream:
        sha = hashlib.file_digest(stream, "sha256").hexdigest()
    return {"path": relative.as_posix(), "bytes": full.stat().st_size, "sha256": sha}


def read_ref(root, reference):
    require(file_ref(root, reference["path"]) == reference,
            "allocation evidence identity changed: " + reference["path"])
    return json.loads((root / reference["path"]).read_text())


def validate_components(component, allocation):
    require(component["host"]["os"] == "Linux" and component["host"]["arch"] == "x86_64"
            and component["lambda_invoked"] is False, "component execution scope differs")
    worker, helper, native = (component["reports"][key] for key in ("worker", "helper", "native"))
    require(worker["cap_bytes"] == allocation["worker_arena_cap_bytes"]
            and 0 < worker["charged_peak_bytes"] <= worker["cap_bytes"]
            and worker["denied_allocations"] > 0 and worker["exhaustion_returned_null"] is True
            and worker["saturation_recovered_each_round"] is True
            and worker["charged_live_final_bytes"] == 0, "fixed heap denial and recovery are unproven")
    require(helper["cap_bytes"] == allocation["external_extension_rust_heap_cap_bytes"]
            and 0 < helper["high_water_bytes"] <= helper["cap_bytes"]
            and helper["denied_allocations"] > 0 and helper["recovery_after_denial"] is True,
            "helper Rust allocator denial and recovery are unproven")
    require(native["limit_bytes"] == allocation["helper_process_rlimit_as_bytes"]
            and native["effective_before_bytes"] == native["hard_before_bytes"] == native["limit_bytes"]
            and native["malloc_errno_is_enomem"] is True and native["mmap_errno_is_enomem"] is True
            and native["caps_unchanged"] is True, "kernel enforcement through the exact launcher is unproven")


def validate_production(fixture, observation, receipt, allocation):
    window = fixture["pressure_window"]
    require(fixture["network_mode"] == "none" and fixture["actual_aws_credentials"] is False
            and fixture["extension_exit_code"] == 0, "production fixture execution scope differs")
    require(window["response_hold_ns"] >= 400_000_000 and len(window["samples"]) == 5
            and window["put_key"].endswith("/trace/chunk-00000000.gtrace"),
            "production fixture lacks the bounded trace PUT observation")
    samples = window["samples"]
    for role, path in (("worker", "/input/bootstrap"),
                       ("helper", "/opt/granular-telemetry/telemetry-extension")):
        identities = {(row[role]["pid"], row[role]["start_ticks"], row[role]["exe"]) for row in samples}
        require(len(identities) == 1 and next(iter(identities))[2] == path,
                role + " process identity changed during pressure")
    require(max(row["helper"]["vmsize_kib"] for row in samples) * 1024
            <= allocation["helper_process_rlimit_as_bytes"], "helper exceeded its address-space cap")
    heap = observation["worker_telemetry_heap"]
    index = observation["trace_index"]
    require(heap["capacity_bytes"] == allocation["worker_arena_cap_bytes"]
            and 0 < heap["charged_peak_bytes"] <= heap["capacity_bytes"]
            and heap["measurement_scope"] == "WORKER_PROCESS_LIFETIME_CUMULATIVE",
            "production worker heap accounting differs")
    require(index["shared_ring_mapping_bytes"] == allocation["shared_ring_mapping_bytes"]
            and index["configured_producer_wait_ms"] == allocation["producer_wait_ms"],
            "production ring or wait configuration differs")
    require(observation["query_success"] is True and observation["correctness_success"] is True
            and observation["fault_case"] == "trace_cap"
            and observation["trace_complete"] is False and receipt["trace_complete"] is False
            and receipt["status"] == "INCOMPLETE"
            and "TRACE_STORAGE_CAP_EXCEEDED" in index["failure_reasons"],
            "production trace-cap failure did not preserve a correct result and incomplete trace")
    require(observation["attempt_id"] == receipt["attempt_id"]
            and observation["request_id"] == receipt["aws_request_id"],
            "production worker and helper receipt identify different invocations")


def verify(root, pins, *, parent=None):
    root = root.resolve()
    documents = {}
    for name, reference in pins["documents"].items():
        if name == "active_build" and parent is not None:
            archived = parent["evidence/build/manifest.json"]
            require(archived["sha256"] == reference["sha256"]
                    and archived["bytes"] == reference["bytes"], "archived build differs from pinned build")
            reference = archived
        documents[name] = read_ref(root, reference)
    allocation = documents["allocation"]
    build = documents["active_build"]
    production = documents["production_review"]
    component = documents["component_result"]
    closure = documents["component_archive_verification"]
    config = documents["campaign_config"]
    require(config["platform_capture"]["mode"] == "telemetry_api",
            "combined envelope requires the external telemetry helper")
    build_sha = pins["documents"]["active_build"]["sha256"]
    freeze_path = "evidence/source/freeze.json"
    freeze_ref = file_ref(root, freeze_path) if parent is None else parent[freeze_path]
    frozen = read_ref(root, freeze_ref)
    freeze_sha = freeze_ref["sha256"]
    require(build_sha == production["build_manifest_sha256"] == closure["active_build_manifest_sha256"]
            and freeze_sha == production["source_freeze_sha256"] == closure["active_source_freeze_sha256"]
            and freeze_sha == build["source_freeze_sha256"] and build["architecture"] == "x86_64",
            "allocation evidence requires the exact reviewed current build")
    for path_key, sha_key in (("worker_package_path", "package_sha256"),
                              ("telemetry_layer_path", "telemetry_layer_sha256")):
        require(file_ref(root, build[path_key])["sha256"] == build[sha_key],
                "allocation evidence package bytes differ")
    require(component["binaries"]["native"]["sha256"] == build["launcher_sha256"]
            and closure["bundle_archive"]["remote_full_get_verified"] is True
            and production["status"] == "PRODUCTION_BINARIES_TRACE_CAP_FAIL_CLOSED_VERIFIED",
            "archive verification or native launcher binding is missing")
    for reference in (production["archive_proof_ref"], production["download_proof_ref"],
                      production["fixture_status_ref"], production["observation_ref"],
                      production["helper_receipt_ref"], production["helper_stderr_ref"]):
        require(file_ref(root, reference["path"]) == reference, "production evidence reference changed")
    for name, field in (("production_fixture", "fixture_status_ref"),
                        ("production_observation", "observation_ref"),
                        ("production_helper_receipt", "helper_receipt_ref")):
        require(pins["documents"][name] == production[field], "production review and input pins differ")

    expected_limits = {
        "worker_fixed_heap_bytes": allocation["worker_arena_cap_bytes"],
        "worker_producer_arena_bytes": allocation["worker_producer_arena_bytes"],
        "helper_rlimit_as_bytes": allocation["helper_process_rlimit_as_bytes"],
        "helper_rust_global_alloc_cap_bytes": allocation["external_extension_rust_heap_cap_bytes"],
        **{key: allocation[key] for key in ("shared_ring_mapping_bytes", "producer_wait_ms",
                                            "trace_protocol_version", "ring_slots", "ring_record_bytes")},
    }
    require(build["remote_trace_memory_identity"] == expected_limits,
            "active build does not contain the qualified memory identity")
    require(allocation["worker_arena_cap_bytes"] + allocation["helper_process_rlimit_as_bytes"]
            == allocation["accounting_envelope_bytes"] == 56 * MIB
            and allocation["accounting_envelope_bytes"] + allocation["unassigned_headroom_bytes"]
            == allocation["combined_allocation_cap_bytes"] == 64 * MIB,
            "combined allocation envelope differs")
    require(allocation["physical_rss_hard_cap"] is False, "physical RSS cannot be admitted by this proof")
    require(set(pins["ownership"]) == set(allocation["requested_scope"]), "allocation ownership scope differs")
    ownership_paths = {path for scope in pins["ownership"].values() for path in scope["sources"]}
    require(ownership_paths == {reference["path"] for reference in pins["ownership_sources"]},
            "allocation ownership contains an unbound source")
    by_path = {row["path"]: row for row in frozen["artifacts"]}
    for reference in pins["ownership_sources"]:
        actual = file_ref(root, reference["path"])
        row = by_path.get(reference["path"], {})
        require(actual == reference and row.get("sha256") == reference["sha256"]
                and row.get("bytes") == reference["bytes"], "allocation ownership source drift")
    validate_components(component, allocation)
    validate_production(documents["production_fixture"], documents["production_observation"],
                        documents["production_helper_receipt"], allocation)
    return {
        "status": "LOCAL_COMBINED_ALLOCATION_EVIDENCE_VERIFIED",
        "source_freeze_sha256": freeze_sha,
        "build_manifest_sha256": build_sha,
        "worker_package_sha256": build["package_sha256"],
        "telemetry_layer_sha256": build["telemetry_layer_sha256"],
        "accounting_envelope_bytes": allocation["accounting_envelope_bytes"],
        "headroom_bytes": allocation["unassigned_headroom_bytes"],
        "physical_rss_hard_cap": False,
        "campaign_admission": False,
    }


def source_rows(freeze):
    artifacts = freeze["artifacts"]
    rows = {row["path"]: row for row in artifacts}
    require(len(rows) == len(artifacts), "source freeze contains duplicate paths")
    return rows


def verify_controller_patch(root, parent_freeze_ref, freeze_ref, expected_patch):
    """Check the exact reviewed changes against frozen rows and live files."""
    parent_rows = source_rows(read_ref(root, parent_freeze_ref))
    successor_rows = source_rows(read_ref(root, freeze_ref))
    changes = {
        path: {"before": parent_rows.get(path), "after": successor_rows.get(path)}
        for path in parent_rows.keys() | successor_rows.keys()
        if parent_rows.get(path) != successor_rows.get(path)
    }
    require(changes and changes == expected_patch
            and all(Path(path).parts[0] in {"python", "tests"} for path in changes),
            "successor is not the exact reviewed controller-only source patch")
    for path, change in changes.items():
        after = change["after"]
        require(after is not None and file_ref(root, path)
                == {key: after[key] for key in ("path", "bytes", "sha256")},
                "successor patch source differs from freeze: " + path)
    return sorted(changes)


def verify_successor(root, pins, parent, expected_patch):
    """Transfer measured evidence only across an exact reviewed controller patch."""
    root = root.resolve()
    evidence = verify(root, pins, parent=parent)
    freeze_path = "evidence/source/freeze.json"
    build_path = "evidence/build/manifest.json"
    freeze_ref = file_ref(root, freeze_path)
    build_ref = file_ref(root, build_path)
    changed_paths = verify_controller_patch(root, parent[freeze_path], freeze_ref, expected_patch)
    old = read_ref(root, parent[build_path])
    new = read_ref(root, build_ref)
    require(new["source_freeze_sha256"] == freeze_ref["sha256"]
            and new["previous_build_manifest_sha256"] == parent[build_path]["sha256"],
            "successor build is not bound to both source and parent")
    identity_fields = (
        "architecture", "platform_capture_mode", "bootstrap_build_profile",
        "extension_build_profile", "extension_profile_override", "build_toolchain",
        "package_sha256", "telemetry_layer_sha256", "bootstrap_sha256",
        "extension_sha256", "launcher_sha256", "launcher_source_sha256",
        "launcher_license_sha256", "launcher_rlimit_as_bytes", "extension_install_path",
        "extension_payload_install_path", "remote_trace_memory_identity",
    )
    require(all(new[key] == old[key] for key in identity_fields),
            "successor native artifact or runtime identity changed")
    for path_key, sha_key in (("worker_package_path", "package_sha256"),
                              ("telemetry_layer_path", "telemetry_layer_sha256")):
        require(file_ref(root, new[path_key])["sha256"] == old[sha_key],
                "successor native package bytes differ")
    return {
        **evidence,
        "status": "CONTROLLER_SUCCESSOR_ALLOCATION_EVIDENCE_VERIFIED",
        "parent_source_freeze_sha256": evidence["source_freeze_sha256"],
        "parent_build_manifest_sha256": evidence["build_manifest_sha256"],
        "source_freeze_sha256": freeze_ref["sha256"],
        "build_manifest_sha256": build_ref["sha256"],
        "reviewed_controller_patch_paths": changed_paths,
    }


PARENT_ROOT = "Q/combined-telemetry-allocation-20261111-v1"
PINS_REF = {
    "path": PARENT_ROOT + "/evidence-pins.json",
    "bytes": 10900,
    "sha256": "48e527ebd6c6a9605f7d86d3e72cae45741f484520363039b07fb7636ff4e469",
}
PARENT_INDEX_REF = {
    "path": PARENT_ROOT + "/parent/index.json",
    "bytes": 694,
    "sha256": "0b00349ace41daa91b79650ce98a06071543981b0af9c672a2bb6b1188f3f62d",
}


def reviewed_inputs(root, reviewed_patch_ref):
    root = Path(root).resolve()
    pins = read_ref(root, PINS_REF)
    parent = read_ref(root, PARENT_INDEX_REF)["references"]
    review = read_ref(root, reviewed_patch_ref)
    require(review["status"] == "REVIEWED_COMBINED_ALLOCATION_CONTROLLER_PATCH"
            and review["parent"] == PARENT_INDEX_REF,
            "combined allocation successor review has the wrong scope or parent")
    return pins, parent, review


def prepare_successor_manifest(root, reviewed_patch_ref, verified_source_identity_sha256):
    """Derive a controller-only manifest from the verified hosted native parent."""
    root = Path(root).resolve()
    pins, parent, review = reviewed_inputs(root, reviewed_patch_ref)
    verify(root, pins, parent=parent)
    freeze_path = "evidence/source/freeze.json"
    build_path = "evidence/build/manifest.json"
    freeze_ref = file_ref(root, freeze_path)
    require(file_ref(root, build_path)["sha256"] == parent[build_path]["sha256"],
            "allocation rekey requires the preserved manifest as active parent")
    verify_controller_patch(root, parent[freeze_path], freeze_ref, review["source_patch"])
    parent_build = read_ref(root, parent[build_path])
    return {
        **parent_build,
        "source_freeze_sha256": freeze_ref["sha256"],
        "previous_build_manifest_sha256": parent[build_path]["sha256"],
        "verified_source_identity_sha256": verified_source_identity_sha256,
        "controller_transition": {
            "parent_build_sha256": parent[build_path]["sha256"],
            "combined_allocation_review_ref": reviewed_patch_ref,
        },
    }


def qualify_controller_successor(root, reviewed_patch_ref):
    """Recompute allocation evidence with the exact prefreeze-reviewed patch."""
    root = Path(root).resolve()
    pins, parent, review = reviewed_inputs(root, reviewed_patch_ref)
    evidence = verify_successor(root, pins, parent, review["source_patch"])
    documents = dict(pins["documents"])
    documents["active_build"] = parent["evidence/build/manifest.json"]
    fixture = read_ref(root, documents["production_review"])
    references = [reviewed_patch_ref, PINS_REF, PARENT_INDEX_REF, *parent.values(),
                  *documents.values(), *pins["ownership_sources"],
                  *(fixture[key] for key in ("archive_proof_ref", "download_proof_ref",
                                              "fixture_status_ref", "observation_ref",
                                              "helper_receipt_ref", "helper_stderr_ref"))]
    verified = {}
    for reference in references:
        require(file_ref(root, reference["path"]) == reference,
                "allocation receipt dependency changed: " + reference["path"])
        verified[reference["path"]] = reference
    return {**evidence, "prefreeze_review_ref": reviewed_patch_ref,
            "consumed_refs": [verified[path] for path in sorted(verified)]}
