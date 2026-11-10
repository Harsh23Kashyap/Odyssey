"""Validate the composed allocation evidence for the currently frozen native build."""

import argparse
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
CAPTURE = HERE.parents[1]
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


def verify(root, pins):
    root = root.resolve()
    documents = {name: read_ref(root, reference) for name, reference in pins["documents"].items()}
    allocation = documents["allocation"]
    build = documents["active_build"]
    production = documents["production_review"]
    component = documents["component_result"]
    closure = documents["component_archive_verification"]
    config = documents["campaign_config"]
    require(config["platform_capture"]["mode"] == "telemetry_api",
            "combined envelope requires the external telemetry helper")
    build_sha = file_ref(root, "evidence/build/manifest.json")["sha256"]
    freeze_sha = file_ref(root, "evidence/source/freeze.json")["sha256"]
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
    frozen = json.loads((root / "evidence/source/freeze.json").read_text())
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


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    destination = args.output.resolve()
    require(destination.parent == HERE, "result must stay in the qualification staging directory")
    pins = json.loads((HERE / "evidence-pins.json").read_text())
    result = verify(CAPTURE, pins)
    with destination.open("x") as stream:
        json.dump(result, stream, indent=2)
        stream.write("\n")
    print(json.dumps(result))
