"""Inactive, read-only native54 adoption prerequisite verifier. Never issues a gate."""
import argparse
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

def check_sources(root, manifest):
    need(manifest["path_count"] == 24408 and len(manifest["members"]) == 24408, "SOURCE_MEMBER_COUNT")
    expected = {}
    for row in manifest["members"]:
        rel = row["path"]
        need(rel not in expected, "DUPLICATE_SOURCE")
        p = regular(root, rel)
        need(p.stat().st_size == row["bytes"] and digest(p) == row["sha256"]
             and stat.S_IMODE(p.stat().st_mode) == row["mode"], "SOURCE_CHANGED:" + rel)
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
    return {"members": len(expected), "source_bytes": sum(x["bytes"] for x in expected.values())}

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
