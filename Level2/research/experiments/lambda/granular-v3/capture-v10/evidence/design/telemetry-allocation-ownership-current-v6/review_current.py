#!/usr/bin/env python3
"""Record the finite ownership review bound to the current frozen source/build."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
OUT = Path(__file__).resolve().parent
V5 = ROOT / "evidence/design/telemetry-allocation-ownership-current-v5/ownership-review.json"
V4 = ROOT / "evidence/design/telemetry-allocation-ownership-current-v4/ownership-review.json"
FREEZE = ROOT / "evidence/source/freeze.json"
BUILD = ROOT / "evidence/build/manifest.json"


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def load(path: Path):
    return json.loads(path.read_text())


def main() -> None:
    freeze, build = load(FREEZE), load(BUILD)
    current = {entry["path"]: entry for entry in freeze["artifacts"]}
    prior_reviews = []
    for label, path in (("v5", V5), ("v4", V4)):
        prior = load(path)
        files = []
        for entry in prior["reviewed_source_files"]:
            now = current.get(entry["path"])
            status = "exact_bytes_reused" if now and now["sha256"] == entry["sha256"] else "changed_or_missing"
            files.append({
                "path": entry["path"],
                "prior_sha256": entry["sha256"],
                "current_sha256": now["sha256"] if now else None,
                "status": status,
                "reviewed_ranges": entry.get("reviewed_ranges", []),
            })
        prior_reviews.append({
            "review_id": prior.get("review_id", "telemetry-allocation-ownership-current-v4"),
            "review_json_sha256": sha(path),
            "reviewed_source_files": files,
            "exact_bytes_reused_count": sum(x["status"] == "exact_bytes_reused" for x in files),
            "changed_or_missing_count": sum(x["status"] != "exact_bytes_reused" for x in files),
        })

    expected_freeze = "1f9c308dd76e21cac6206e57ce91d3a978158faa35f459c6c9ea84c127a7948f"
    expected_build = "aa591fec9af9082f813bf0d35f499d15d5a060e872332d36c1ee28cc3fc8cdf3"
    if build.get("source_freeze_sha256") != expected_freeze:
        raise SystemExit("current build is not bound to expected freeze")
    if sha(BUILD) != expected_build:
        raise SystemExit("current build manifest hash changed")
    changed = [item for review in prior_reviews for item in review["reviewed_source_files"] if item["status"] != "exact_bytes_reused"]
    if len(changed) != 1 or changed[0]["path"] != "crates/granular-trace/src/lib.rs":
        raise SystemExit(f"unexpected prior-review delta: {changed}")

    current_lib = current["crates/granular-trace/src/lib.rs"]
    if current_lib["sha256"] != "2c010040236e3d6e79e74c0385087879b60a56e1ac9a5d6a00a780ce6eb3f016":
        raise SystemExit("current granular-trace source hash changed")
    current_source_bytes = ROOT / current_lib["archived_path"]
    if sha(current_source_bytes) != current_lib["sha256"]:
        raise SystemExit("current archived source object does not match freeze")

    result = {
        "schema_version": 1,
        "review_id": "telemetry-allocation-ownership-current-v6",
        "review_type": "FINITE_READ_ONLY_SOURCE_OWNERSHIP_REVIEW",
        "status": "SOURCE_REVIEW_RECORDED_NOT_QUALIFICATION",
        "source_freeze_sha256": expected_freeze,
        "canonical_build": {
            "manifest_path": "evidence/build/manifest.json",
            "manifest_sha256": expected_build,
            "build_action_id": "3d466e8af8ea43dc938f4b8eb48ee246",
            "deployment_status": "BUILT_NOT_DEPLOYED",
            "worker_sha256": build.get("bootstrap_sha256"),
            "helper_sha256": build.get("extension_sha256"),
            "package_sha256": build.get("package_sha256"),
            "launcher_sha256": build.get("launcher_sha256"),
        },
        "prior_review_comparison": prior_reviews,
        "newly_inspected_current_source": {
            "path": "crates/granular-trace/src/lib.rs",
            "sha256": current_lib["sha256"],
            "bytes": current_lib["bytes"],
            "freeze_archived_path": current_lib["archived_path"],
            "reviewed_ranges": ["1231-1347", "1433-1472", "1840-2036", "2387-2393"],
        },
        "findings": [
            {
                "id": "compact-key-and-ordering",
                "assessment": "No concrete key-ordering or UTF-8 invariant break found in the inspected path.",
                "basis": "Live keys are validated as UTF-8 and capped at 512 bytes; <=64-byte keys are inline; longer live keys copy exact validated bytes to the fixed arena. Equality, ordering, and Borrow<str> all compare the same as_str() text. Historical deserialization keeps long keys in Owned(String), preserving compatibility and the same lexical order.",
                "limit": "No test suite was run as part of this read-only review; this is source reasoning only.",
            },
            {
                "id": "retention-and-replacement",
                "assessment": "Replacement accounting is cumulative and arena bytes are monotonic, which is conservative for repeated replacements but can exhaust the control/arena budgets before the final live map would.",
                "basis": "metadata_ref reserves control bytes for each non-duplicate replacement before key/value arena writes; reserve_control only increments metadata_bytes, and TelemetryArena does not reclaim blocks. Exact serialization duplicates return before new reservations.",
                "limit": "The control ledger is a policy charge, not exact allocator/RSS accounting; historical Owned keys and caller-owned Values have different paths.",
            },
            {
                "id": "scoped-allocation-and-failure-edge",
                "assessment": "The changed metadata_ref implementation enters AllocationScope; the newly introduced Arc allocation for long keys and the Arc for retained values occur within that scope. Rust Arc allocation is infallible at the API level, so exhaustion of the scoped global heap may follow Rust allocation-failure behavior rather than the arena's typed fail-closed return path.",
                "basis": "MetadataKey::from_live_bytes uses Arc::new(ArenaBlock); metadata_ref also installs Arc::new for the value block. The arena allocation itself returns a typed error and marks the trace incomplete; Arc::new has no try_new branch here.",
                "limit": "This review did not force allocator exhaustion or establish the runtime outcome of Arc allocation failure. Do not treat arena/control accounting as proof of graceful behavior for every heap-denial path.",
            },
            {
                "id": "serialization-and-caller-boundary",
                "assessment": "The direct metadata_ref serializer is inside AllocationScope and its emitted byte count is bounded before arena retention; serializer-internal temporary allocations remain ordinary scoped global-heap activity. The legacy event(name, Value) wrapper receives an already-owned Value, so allocations made by its caller precede this method's scope unless caller separately scopes construction.",
                "basis": "metadata_ref counts with serde_json::to_writer, uses a fixed stack KeyBuffer, then serializes to an ArenaSliceWriter. On semantic replacement fallback it calls serde_json::to_value inside the scope. Public event accepts serde_json::Value by value and only then calls metadata_ref.",
                "limit": "The reviewed worker source did not show production callsites of the legacy event(Value) wrapper; API-level boundary remains. Generic Serialize implementations may allocate internally; scope sees those only when the worker global allocator is active.",
            },
            {
                "id": "finite-scope",
                "assessment": "This review maps prior finite file reviews to exact current bytes and inspects the sole changed file. It is not an all-allocation-site audit.",
                "basis": "25 of 26 v5-reviewed files and all 9 v4 DataFusion metric files are byte-identical to the current freeze. Only crates/granular-trace/src/lib.rs differs in the prior v5 set.",
                "limit": "No claim of all telemetry allocations in dependencies/runtime, physical RSS cap, combined 64 MiB qualification, or current runtime admission. Lambda runtime event deserialization/response transport and native/SDK allocations remain outside the demonstrated worker fixed-heap ownership scope.",
            },
        ],
        "separate_pressure_outcome": "BACKPRESSURE_TIMEOUT is a pressure/protocol outcome, not evidence of allocator denial or heap exhaustion.",
        "admission": {
            "runtime_qualified": False,
            "combined_64_mib_proven": False,
            "physical_rss_cap_proven": False,
        },
    }
    if prior_reviews[0]["exact_bytes_reused_count"] != 25 or prior_reviews[0]["changed_or_missing_count"] != 1:
        raise SystemExit("v5 comparison count mismatch")
    if prior_reviews[1]["exact_bytes_reused_count"] != 9 or prior_reviews[1]["changed_or_missing_count"] != 0:
        raise SystemExit("v4 comparison count mismatch")
    out = OUT / "ownership-review.json"
    out.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(json.dumps({
        "status": result["status"],
        "review_path": str(out.relative_to(ROOT)),
        "review_sha256": sha(out),
        "source_freeze_sha256": expected_freeze,
        "build_manifest_sha256": expected_build,
        "v5_exact_reused": prior_reviews[0]["exact_bytes_reused_count"],
        "v5_changed": [x["path"] for x in changed],
        "v4_exact_reused": prior_reviews[1]["exact_bytes_reused_count"],
    }, indent=2))


if __name__ == "__main__":
    main()
