#!/usr/bin/env python3
"""Materialize one hash-bound local SF1 fixture after a successful reviewed build.

This stages one selected query's actual input parquet files, exact worker/helper
packages and verified pinned offline image archive. It never creates a VM overlay
or starts Docker/QEMU, and makes no cloud calls. Choose Q3 first for qualification.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sys
import zipfile

HERE = Path(__file__).resolve().parent
Q3_FIXTURE = HERE.parent / "full-bootstrap-join-q3-v1"
QUERIES = ("Q1", "Q3", "Q6", "Q9", "Q18")
HEX64 = re.compile(r"^[0-9a-f]{64}$")
IMAGE_RECOVERY_RECEIPT_STATUS = "VERIFIED_DAEMONLESS_PINNED_IMAGE_ARCHIVE"
IMAGE_RECOVERY_MODULE_HASH = "c4dd792fa06c1f8b780ad90c8ab4f38b4eac05bd"
IMAGE_RECOVERY_MODULE_VERSION = "v0.20.3"
IMAGE_RECOVERY_MAX_ARCHIVE_BYTES = 512 * 1024 * 1024


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def ident(path: Path) -> dict:
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"expected regular non-symlink file: {path}")
    return {"bytes": path.stat().st_size, "sha256": sha(path)}


def jload(path: Path) -> dict:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"expected JSON object: {path}")
    return value


def require_hex(value, field: str) -> str:
    if not isinstance(value, str) or not HEX64.fullmatch(value):
        raise ValueError(f"unresolved or malformed SHA-256: {field}")
    return value


def verify_recovered_image_archive(image: str, archive_path: Path, receipt_path: Path) -> dict:
    """Recompute image identity evidence instead of trusting receipt booleans."""
    receipt = jload(receipt_path)
    if receipt.get("schema_version") != 1 or receipt.get("status") != IMAGE_RECOVERY_RECEIPT_STATUS:
        raise ValueError("daemonless image recovery receipt is not verified")
    if receipt.get("image_reference") != image:
        raise ValueError("daemonless image receipt is bound to a different pinned image")
    toolchain = receipt.get("toolchain", {})
    module = toolchain.get("crane_module", {})
    if (module.get("Path") != "github.com/google/go-containerregistry"
            or module.get("Version") != IMAGE_RECOVERY_MODULE_VERSION
            or module.get("Origin", {}).get("Hash") != IMAGE_RECOVERY_MODULE_HASH):
        raise ValueError("daemonless image receipt is not bound to the pinned crane source")
    if archive_path.is_symlink() or not archive_path.is_file():
        raise ValueError("verified daemonless image archive must be a regular file")
    archive_identity = ident(archive_path)
    if archive_identity["bytes"] > IMAGE_RECOVERY_MAX_ARCHIVE_BYTES:
        raise ValueError("verified daemonless image archive exceeds the 512 MiB cap")

    verification = receipt.get("verification", {})
    if (verification.get("archive_sha256") != archive_identity["sha256"]
            or verification.get("archive_bytes") != archive_identity["bytes"]
            or verification.get("docker_load_compatible_format") != "go-containerregistry-legacy-tarball"
            or verification.get("docker_daemon_used") is not False):
        raise ValueError("daemonless image archive bytes do not match its recovery receipt")

    payloads = receipt.get("manifest_payloads", {})
    root_payload = payloads.get("root", {})
    platform_payload = payloads.get("linux_amd64", {})
    try:
        root_bytes = root_payload["utf8"].encode("utf-8")
        platform_bytes = platform_payload["utf8"].encode("utf-8")
    except (KeyError, AttributeError) as exc:
        raise ValueError("daemonless image receipt lacks raw root/platform manifests") from exc
    for label, payload, raw in (("root", root_payload, root_bytes),
                                ("linux/amd64", platform_payload, platform_bytes)):
        if payload.get("bytes") != len(raw) or payload.get("sha256") != hashlib.sha256(raw).hexdigest():
            raise ValueError(f"daemonless image {label} manifest payload identity mismatch")
    root_manifest = json.loads(root_bytes)
    platform_manifest = json.loads(platform_bytes)
    if (root_manifest != receipt.get("root_manifest")
            or platform_manifest != receipt.get("platform_manifest")):
        raise ValueError("raw manifest payloads disagree with the receipt manifest objects")
    root_digest = hashlib.sha256(root_bytes).hexdigest()
    platform_digest = hashlib.sha256(platform_bytes).hexdigest()
    if root_digest != image.rsplit("@sha256:", 1)[-1]:
        raise ValueError("root manifest payload does not hash to the pinned image digest")
    if (verification.get("root_manifest_digest") != f"sha256:{root_digest}"
            or verification.get("selected_platform_manifest_digest") != f"sha256:{platform_digest}"):
        raise ValueError("recorded root/platform digests differ from the raw manifest payloads")

    # Load the adjacent recovery verifier by its fixed repository-relative path.
    recovery_tool = (HERE.parents[3] / "evidence/qualification/readiness-failure-9f80/image-recovery"
                    / "recover_pinned_image.py")
    if recovery_tool.is_symlink() or not recovery_tool.is_file():
        raise ValueError("pinned image recovery verifier is missing")
    import importlib.util
    spec = importlib.util.spec_from_file_location("pinned_image_recovery_verifier", recovery_tool)
    if spec is None or spec.loader is None:
        raise ValueError("cannot load pinned image recovery verifier")
    module_obj = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module_obj)
    module_obj.select_amd64(root_manifest, root_digest, platform_digest)
    checked = module_obj.verify_tar(archive_path, root_digest, platform_digest, platform_manifest)

    for field in ("root_manifest_digest", "selected_platform_manifest_digest", "config_sha256",
                  "config_bytes", "platform", "layers", "archive_bytes", "archive_sha256",
                  "archive_member_count", "legacy_archive_manifest"):
        if verification.get(field) != checked.get(field):
            raise ValueError(f"daemonless image receipt proof differs from recomputation: {field}")
    return {"archive": archive_identity, "receipt": ident(receipt_path),
            "verification": checked, "receipt_status": receipt["status"],
            "crane_module_version": module["Version"],
            "crane_module_origin_commit": module["Origin"]["Hash"]}


def request_schema(root: Path) -> tuple[set[str], set[str]]:
    source = (root / "src/bin/bootstrap.rs").read_text(encoding="utf-8")
    match = re.search(r"#\[derive\(Deserialize\)\]\s*#\[serde\(deny_unknown_fields\)\]\s*struct Request\s*\{([^}]+)\}", source, re.S)
    if not match:
        raise ValueError("actual worker deny_unknown_fields Request schema not found")
    fields, required, attrs = set(), set(), ""
    for line in match.group(1).splitlines():
        line = line.strip()
        if line.startswith("#["):
            attrs += line
            continue
        found = re.match(r"([A-Za-z_][A-Za-z0-9_]*):\s*(.+),$", line)
        if found:
            name, ty = found.groups()
            fields.add(name)
            if "Option<" not in ty and "serde(default" not in attrs:
                required.add(name)
        attrs = ""
    if not fields or not required:
        raise ValueError("worker request schema parse returned no fields")
    return fields, required


def adapt_container(source: str) -> str:
    old = '''    request = plan["request"]
    request_id = plan["request_id"]
    attempt = request["attempt_id"]
    prefix = request["artifact_prefix"]
    bucket = request["input_bucket"]
    if request["mode"] != "capture_only" or request["spec"]["query"] != "Q3" or len(request["inputs"]) != 3:
        raise SystemExit("canonical Q3 request/input identity mismatch")
    allowed_objects = {}
    for binding in request["inputs"]:
        path = args.input_dir / f"{binding['table']}.parquet"
        if binding["table"] not in {"customer", "orders", "lineitem"} or not path.is_file() or hash_file(path) != binding["sha256"]:
            raise SystemExit(f"canonical request/input identity mismatch: {binding['table']}")
        allowed_objects[binding["key"]] = (path, path.stat().st_size, binding["sha256"])
    if {x["table"] for x in request["inputs"]} != {"customer", "orders", "lineitem"}:
        raise SystemExit("Q3 must bind the three expected tables")
    reference_path = args.input_dir / "Q3-SF1.json"
    reference = json.loads(reference_path.read_text())
    expected_ref_inputs = {row["table"]: row["sha256"] for row in reference.get("inputs", [])}
    if (reference.get("query") != "Q3" or reference.get("scale_factor") != 1
            or not isinstance(reference.get("rows"), list)
            or len(reference["rows"]) != reference.get("row_count")
            or any(expected_ref_inputs.get(row["table"]) != row["sha256"] for row in request["inputs"])):
        raise SystemExit("Q3 reference or its input hashes do not match the request")
'''
    new = '''    request = plan["request"]
    request_id = plan["request_id"]
    attempt = request["attempt_id"]
    prefix = request["artifact_prefix"]
    bucket = request["input_bucket"]
    query = plan["query"]
    required_tables = set(plan["required_tables"])
    if (request["mode"] != "capture_only" or request["spec"]["query"] != query
            or request["spec"]["scale_factor"] != plan["scale_factor"]
            or {x["table"] for x in request["inputs"]} != required_tables):
        raise SystemExit("canonical request/input identity mismatch")
    allowed_objects = {}
    for binding in request["inputs"]:
        path = args.input_dir / f"{binding['table']}.parquet"
        if binding["table"] not in required_tables or not path.is_file() or hash_file(path) != binding["sha256"]:
            raise SystemExit(f"canonical request/input identity mismatch: {binding['table']}")
        if path.stat().st_size != binding["size_bytes"]:
            raise SystemExit(f"canonical request/input length mismatch: {binding['table']}")
        allowed_objects[binding["key"]] = (path, path.stat().st_size, binding["sha256"])
    reference_path = args.input_dir / plan["reference_file"]
    reference = json.loads(reference_path.read_text())
    expected_ref_inputs = {row["table"]: row["sha256"] for row in reference.get("inputs", [])}
    request_input_ids = {row["table"]: row["sha256"] for row in request["inputs"]}
    if (reference.get("query") != query or reference.get("scale_factor") != plan["scale_factor"]
            or not isinstance(reference.get("rows"), list)
            or len(reference["rows"]) != reference.get("row_count")
            or {table: expected_ref_inputs.get(table) for table in required_tables} != request_input_ids):
        raise SystemExit("query reference or its exact input hashes do not match the request")
'''
    if source.count(old) != 1:
        raise ValueError("Q3 source container validation block changed; refusing fuzzy adaptation")
    result = source.replace(old, new)
    result = result.replace("actual bootstrap did not report successful Q3 correctness",
                            "actual bootstrap did not report successful query correctness")
    result = result.replace("uploaded worker observation does not report successful Q3 correctness",
                            "uploaded worker observation does not report successful query correctness")
    result = result.replace('"fixture-sf1-lineitem-v1"', '"fixture-sf1-input-v1"')
    if re.search(r"Q3|q3|customer.*orders.*lineitem", result):
        raise ValueError("query-specific Q3 hardcode remains in adapted container")
    return result


def adapt_preparer(source: str) -> str:
    old = '''    fixture_paths = {row["path"] for row in fixture_manifest["files"]}
    bundle_paths = {row["path"] for row in bundle_manifest["files"]}
    required_fixture_paths = {"fixture-plan.json", "full_bootstrap_fixture.py", "full_bootstrap_container.py",
                              "input/customer.parquet", "input/orders.parquet", "input/lineitem.parquet", "input/Q3-SF1.json", "input/bootstrap",
                              "input/telemetry-limit-launcher", "input/telemetry-extension"}
    required_bundle_paths = {"build-identities/canonical-build-manifest.json", "source/python/controller.py",
                             "binaries/bootstrap", "binaries/telemetry-limit-launcher",
                             "binaries/telemetry-extension"}
    if not required_fixture_paths.issubset(fixture_paths):
        p.error("fixture preparation manifest does not bind every required runner, request, input, and executable")
    if not required_bundle_paths.issubset(bundle_paths):
        p.error("bundle manifest does not bind the build identity, frozen controller, and runtime executables")
    plan = json_file(fixture / "fixture-plan.json", cap=4 * 1024 * 1024)
'''
    new = '''    fixture_paths = {row["path"] for row in fixture_manifest["files"]}
    bundle_paths = {row["path"] for row in bundle_manifest["files"]}
    plan = json_file(fixture / "fixture-plan.json", cap=4 * 1024 * 1024)
    required_fixture_paths = {"fixture-plan.json", "full_bootstrap_fixture.py", "full_bootstrap_container.py",
                              "input/bootstrap", "input/telemetry-limit-launcher", "input/telemetry-extension",
                              *(f"input/{table}.parquet" for table in plan.get("required_tables", [])),
                              f"input/{plan.get('reference_file', '')}"}
    required_bundle_paths = {"build-identities/canonical-build-manifest.json", "source/python/controller.py",
                             "binaries/bootstrap", "binaries/telemetry-limit-launcher",
                             "binaries/telemetry-extension"}
    if not required_fixture_paths.issubset(fixture_paths):
        p.error("fixture preparation manifest does not bind every request, input, and executable")
    if not required_bundle_paths.issubset(bundle_paths):
        p.error("bundle manifest does not bind the build identity, frozen controller, and runtime executables")
'''
    if source.count(old) != 1:
        raise ValueError("Q3-only preparer required-path block changed; refusing fuzzy adaptation")
    result = source.replace(old, new)
    old_files = '''    for rel in ("full_bootstrap_container.py", "input/customer.parquet", "input/orders.parquet", "input/lineitem.parquet", "input/Q3-SF1.json", "input/telemetry-extension"):
        if not (fixture / rel).is_file():
            p.error(f"fixture is missing required file: {rel}")
'''
    new_files = '''    for rel in ("full_bootstrap_container.py", "input/telemetry-extension",
                *(f"input/{table}.parquet" for table in plan["required_tables"]),
                f"input/{plan['reference_file']}"):
        if not (fixture / rel).is_file():
            p.error(f"fixture is missing required file: {rel}")
'''
    if result.count(old_files) != 1:
        raise ValueError("Q3-only preparer input existence block changed; refusing fuzzy adaptation")
    result = result.replace(old_files, new_files)
    compile(result, "prepare_second_boot.py", "exec")
    return result


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--query", choices=QUERIES, required=True)
    p.add_argument("--fixture-label", required=True,
                   help="unique fresh fixture version label, e.g. full-bootstrap-sf1-q9-v2")
    p.add_argument("--attempt-id", required=True,
                   help="unique capture-only attempt ID; never reuse a consumed run ID")
    p.add_argument("--source-root", type=Path, required=True)
    p.add_argument("--dataset-root", type=Path, required=True)
    p.add_argument("--identity-lock", type=Path, required=True)
    p.add_argument("--source-freeze-manifest", type=Path, required=True)
    p.add_argument("--build-manifest", type=Path, required=True)
    p.add_argument("--build-receipt", type=Path, required=True)
    p.add_argument("--worker-zip", type=Path, required=True)
    p.add_argument("--helper-layer-zip", type=Path, required=True)
    p.add_argument("--bootstrap", type=Path, required=True)
    p.add_argument("--telemetry-extension", type=Path, required=True)
    p.add_argument("--telemetry-limit-launcher", type=Path, required=True)
    p.add_argument("--verified-image-archive", type=Path, required=True,
                   help="new daemonless legacy image archive bound to the pinned digest")
    p.add_argument("--image-verification-receipt", type=Path, required=True,
                   help="receipt emitted by readiness-failure-9f80/image-recovery/recover_pinned_image.py")
    p.add_argument("--docker-image-tar", type=Path, required=True,
                   help="new fixture path input/docker-image.tar for the verified image archive copy")
    p.add_argument("--fixture-root", type=Path, required=True,
                   help="new empty staging directory; never a run or consumed fixture")
    p.add_argument("--bundle-root", type=Path, required=True,
                   help="new sibling bundle directory for frozen support source and executable identities")
    args = p.parse_args()
    slug = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")
    if not slug.fullmatch(args.fixture_label) or not slug.fullmatch(args.attempt_id):
        raise ValueError("fixture label and attempt ID must be bounded ASCII slugs")
    consumed_attempts = {
        "fixture-full-bootstrap-sf1-suite-v1-Q3-001",
        "fixture-full-bootstrap-sf1-suite-v1-Q9-001",
    }
    if args.attempt_id in consumed_attempts:
        raise ValueError("attempt ID belongs to a consumed historical fixture")
    root = args.source_root.resolve(strict=True)
    dataset_root = args.dataset_root.resolve(strict=True)
    lock = jload(args.identity_lock)
    if lock.get("status") not in ("ROOT_REVIEWED_BUILD_IDENTITIES", "ROOT_REVIEWED_CURRENT_BUILD", "CURRENT_BUILD_LOCKED"):
        raise ValueError("source/build/package identities are not root-reviewed")
    reviewed = lock.get("root_review", {})
    action = reviewed.get("journal_current_checkpoint_sha256_or_action_id")
    if not isinstance(action, str) or not action or "<" in action:
        raise ValueError("identity lock lacks current-journal root review binding")
    review_path = Path(reviewed.get("source_build_package_identity_review_receipt", ""))
    if not review_path.is_absolute():
        review_path = root / review_path
    review_sha = require_hex(reviewed.get("source_build_package_identity_review_receipt_sha256"), "identity review receipt")
    review_identity = ident(review_path)
    if review_identity["sha256"] != review_sha:
        raise ValueError("source/build/package identity review receipt changed")
    if lock.get("runtime_qualification_output", {}).get("status") != "PENDING_OUTPUT_OF_THIS_SUITE":
        raise ValueError("exact-package runtime result must remain pending until this fixture is executed")

    source_freeze_id = ident(args.source_freeze_manifest)
    build_id = ident(args.build_manifest)
    receipt = jload(args.build_receipt)
    receipt_identity = ident(args.build_receipt)
    if receipt.get("status") != "SUCCEEDED":
        raise ValueError("build receipt is not successful")
    if build_id["sha256"] != require_hex(lock.get("build_manifest_sha256"), "build_manifest_sha256"):
        raise ValueError("build manifest differs from root-reviewed identity lock")
    if source_freeze_id["sha256"] != require_hex(lock.get("source_freeze_manifest_sha256"), "source_freeze_manifest_sha256"):
        raise ValueError("source freeze manifest differs from root-reviewed identity lock")
    build = jload(args.build_manifest)
    if receipt.get("operation") != "build" or receipt.get("result", {}).get("status") != "BUILT_NOT_DEPLOYED":
        raise ValueError("receipt is not a completed non-deployment build action")
    build_receipt_outputs = [row for row in receipt.get("outputs", [])
                             if isinstance(row, dict) and row.get("path", "").endswith("/build/manifest.json")]
    if not any(row.get("sha256") == build_id["sha256"] and row.get("bytes") == build_id["bytes"]
               for row in build_receipt_outputs):
        raise ValueError("successful build action receipt does not bind the supplied build manifest")
    artifact_ids = {
        "worker_zip_sha256": ident(args.worker_zip)["sha256"],
        "helper_layer_zip_sha256": ident(args.helper_layer_zip)["sha256"],
        "bootstrap_sha256": ident(args.bootstrap)["sha256"],
        "telemetry_extension_sha256": ident(args.telemetry_extension)["sha256"],
        "telemetry_limit_launcher_sha256": ident(args.telemetry_limit_launcher)["sha256"],
    }
    for key, actual in artifact_ids.items():
        if require_hex(lock.get(key) if key.endswith("zip_sha256") else lock.get("extracted_binaries", {}).get(key), key) != actual:
            raise ValueError(f"staged artifact mismatch: {key}")
    if (build.get("source_freeze_sha256") != source_freeze_id["sha256"]
            or build.get("package_sha256") != artifact_ids["worker_zip_sha256"]
            or build.get("telemetry_layer_sha256") != artifact_ids["helper_layer_zip_sha256"]
            or build.get("bootstrap_sha256") != artifact_ids["bootstrap_sha256"]
            or build.get("extension_sha256") != artifact_ids["telemetry_extension_sha256"]
            or build.get("launcher_sha256") != artifact_ids["telemetry_limit_launcher_sha256"]):
        raise ValueError("successful build manifest does not bind the supplied package members")
    if build.get("architecture") != "x86_64":
        raise ValueError("fixture requires an x86_64 worker build")

    image = lock.get("container_image_digest")
    if not isinstance(image, str) or not re.fullmatch(r"[^@]+@sha256:[0-9a-f]{64}", image):
        raise ValueError("lock must specify an immutable image reference")
    if args.verified_image_archive.is_symlink() or args.image_verification_receipt.is_symlink():
        raise ValueError("verified image archive and receipt must not be symlinks")
    verified_image_archive = args.verified_image_archive.resolve(strict=True)
    image_verification = verify_recovered_image_archive(
        image, verified_image_archive, args.image_verification_receipt.resolve(strict=True))
    image_tar = args.docker_image_tar.resolve()
    if image_tar.exists() or image_tar.is_symlink():
        raise ValueError("Docker image archive destination must be new")

    root_out = args.fixture_root.resolve()
    bundle_out = args.bundle_root.resolve()
    if root_out.exists() or root_out.is_symlink() or bundle_out.exists() or bundle_out.is_symlink():
        raise ValueError("fixture root must be a new path; consumed leaves are preserved")
    if (root_out == root or root in root_out.parents or dataset_root == root_out or dataset_root in root_out.parents
            or bundle_out == root or root in bundle_out.parents or dataset_root == bundle_out or dataset_root in bundle_out.parents):
        raise ValueError("fixture output must be outside source and input roots")
    if root_out in bundle_out.parents or bundle_out in root_out.parents:
        raise ValueError("fixture and bundle must be disjoint sibling staging trees")
    if image_tar != root_out / "input/docker-image.tar":
        raise ValueError("docker image archive must be staged at input/docker-image.tar for the offline guest")
    root_out.mkdir(parents=True, mode=0o700)
    bundle_out.mkdir(parents=True, mode=0o700)
    input_dir = root_out / "input"
    input_dir.mkdir()
    shutil.copyfile(args.identity_lock, root_out / "identity-lock.json")

    sys.path.insert(0, str(root / "python"))
    import controller  # type: ignore
    import campaign  # type: ignore
    config = campaign.configuration(root)
    cell = next((c for c in controller.cells(config, "readiness") if c.get("query") == args.query
                 and c.get("scale_factor") == 1 and c.get("memory_mb") == 10240
                 and c.get("target_partitions") == 2), None)
    if cell is None:
        raise ValueError(f"canonical readiness cell unavailable for {args.query}")
    request = controller.build_request(root, config, "readiness", cell, args.attempt_id)
    schema_fields, schema_required = request_schema(root)
    if set(request) - schema_fields or not schema_required.issubset(request):
        raise ValueError("canonical request does not match actual worker serde request schema")
    manifest_path = root / "config/dataset-manifest.json"
    dataset_manifest = jload(manifest_path)
    required_tables = list(dataset_manifest["query_tables"][args.query])
    if request.get("mode") != "capture_only" or request.get("spec", {}).get("query") != args.query:
        raise ValueError("canonical builder did not create capture_only request for selected query")
    if {row["table"] for row in request.get("inputs", [])} != set(required_tables):
        raise ValueError("request table set differs from frozen dataset query map")
    reference_rel = f"evidence/references/{args.query}-SF1.json"
    reference_path = root / reference_rel
    reference = jload(reference_path)
    if reference.get("query") != args.query or reference.get("scale_factor") != 1:
        raise ValueError("reference identity does not match selected query")
    reference_inputs = {row["table"]: row["sha256"] for row in reference.get("inputs", [])}
    request_inputs = {row["table"]: row["sha256"] for row in request["inputs"]}
    if {table: reference_inputs.get(table) for table in required_tables} != request_inputs:
        raise ValueError("selected request input hashes differ from the matching rows in the full reference provenance")

    staged = []
    for table in required_tables:
        binding = next(row for row in request["inputs"] if row["table"] == table)
        src = dataset_root / f"{table}.parquet"
        actual = ident(src)
        if actual["bytes"] != binding["size_bytes"] or actual["sha256"] != binding["sha256"]:
            raise ValueError(f"host SF1 input differs from request identity: {table}")
        locked = lock.get("input_bindings", {}).get(table, {})
        if locked.get("path") != str(src.resolve()) or locked.get("bytes") != actual["bytes"] or locked.get("sha256") != actual["sha256"]:
            raise ValueError(f"input differs from root-reviewed identity lock: {table}")
        target = input_dir / f"{table}.parquet"
        shutil.copyfile(src, target)
        if ident(target) != actual:
            raise ValueError(f"copied SF1 input changed: {table}")
        staged.append({"table": table, "source_path": str(src), "staged_path": f"input/{table}.parquet", **actual})
    ref_target = input_dir / reference_path.name
    shutil.copyfile(reference_path, ref_target)
    if sha(ref_target) != require_hex(lock.get("reference_sha256_by_query", {}).get(args.query), "query reference"):
        raise ValueError("copied reference differs from reviewed identity lock")
    staged.append({"table": "reference", "source_path": str(reference_path),
                   "staged_path": f"input/{ref_target.name}", **ident(ref_target)})

    with zipfile.ZipFile(args.worker_zip) as zf:
        if zf.namelist() != ["bootstrap"]:
            raise ValueError("worker ZIP member layout differs from reviewed release package")
        (input_dir / "bootstrap").write_bytes(zf.read("bootstrap"))
    with zipfile.ZipFile(args.helper_layer_zip) as zf:
        members = set(zf.namelist())
        if members != {"extensions/granular-telemetry", "granular-telemetry/telemetry-extension",
                       "granular-telemetry/musl-COPYRIGHT.txt"}:
            raise ValueError("helper layer ZIP member layout differs from reviewed release package")
        for src_name, dst_name in (("extensions/granular-telemetry", "telemetry-limit-launcher"),
                                   ("granular-telemetry/telemetry-extension", "telemetry-extension"),
                                   ("granular-telemetry/musl-COPYRIGHT.txt", "musl-COPYRIGHT.txt")):
            (input_dir / dst_name).write_bytes(zf.read(src_name))
    for name in ("bootstrap", "telemetry-limit-launcher", "telemetry-extension"):
        (input_dir / name).chmod(0o755)
        expected = {"bootstrap": artifact_ids["bootstrap_sha256"],
                    "telemetry-limit-launcher": artifact_ids["telemetry_limit_launcher_sha256"],
                    "telemetry-extension": artifact_ids["telemetry_extension_sha256"]}[name]
        if sha(input_dir / name) != expected:
            raise ValueError(f"extracted package member differs from reviewed identity: {name}")

    # The copied Q3 container is adapted only at its narrow query/input/reference validation block.
    container_src = (Q3_FIXTURE / "full_bootstrap_container.py").read_text(encoding="utf-8")
    container_dst = root_out / "full_bootstrap_container.py"
    container_dst.write_text(adapt_container(container_src), encoding="utf-8")
    container_dst.chmod(0o755)
    guest = (Q3_FIXTURE / "guest_second_run.sh").read_text(encoding="utf-8")
    old_image = "python@sha256:2ed6491b93cd49272ee6de2b5a38440c3448360322c089fc23e370722d74179d"
    if guest.count(old_image) != 1:
        raise ValueError("pinned image token in source guest launcher changed; refusing adaptation")
    guest = guest.replace(old_image, image)
    guest = guest.replace("STATE=/var/lib/edinburgh-full-bootstrap-x86-v9",
                          f"STATE=/var/lib/edinburgh-{args.fixture_label}")
    if 'docker image inspect "$IMAGE" >/dev/null' not in guest:
        raise ValueError("sealed parent image inspection is missing")
    if 'docker load ' in guest:
        raise ValueError("fixture must use the image already present in the sealed parent guest")
    guest_dst = root_out / "guest_second_run.sh"
    guest_dst.write_text(guest, encoding="utf-8")
    guest_dst.chmod(0o755)
    worker_argv = next((line for line in guest.splitlines() if "--plan /fixture/fixture-plan.json" in line), "")
    if "--input-dir /input" not in worker_argv or re.search(r"\s--input(?:\s|$)", worker_argv):
        raise ValueError("copied guest invocation must pass --input-dir /input and must not pass --input")
    # Keep the established preparer interface and bound this local run to 900 s.
    preparer_src = (Q3_FIXTURE / "prepare_second_boot.py").read_text(encoding="utf-8")
    if preparer_src.count("--max-seconds 5400") != 1:
        raise ValueError("existing second-boot host guard changed; refusing fuzzy adaptation")
    preparer_dst = root_out / "prepare_second_boot.py"
    preparer_dst.write_text(adapt_preparer(preparer_src).replace("--max-seconds 5400", "--max-seconds 900"), encoding="utf-8")
    preparer_dst.chmod(0o755)
    shutil.copyfile(Q3_FIXTURE / "seed-user-data.yaml", root_out / "seed-user-data.yaml")
    # The preparer requires this name, but the legacy host fixture builder is not used.
    (root_out / "full_bootstrap_fixture.py").write_text(
        '"""Disabled legacy host fixture builder; staged runtime uses fixture-plan.json."""\n'
        'raise SystemExit("legacy fixture builder is disabled in this staged package")\n', encoding="utf-8")
    freeze = jload(args.source_freeze_manifest)
    frozen_rows = {row.get("path"): row for row in freeze.get("artifacts", []) if isinstance(row, dict)}
    selected_source = ["python/controller.py", "python/exporter_memory_fixture.py", "python/telemetry_memory_fixture.py",
                       "vendor/lambda_runtime-0.14.4/src/lib.rs", "vendor/lambda_runtime-0.14.4/src/types.rs"]
    for rel in selected_source:
        src = root / rel
        source_id = ident(src)
        frozen = frozen_rows.get(rel)
        if not isinstance(frozen, dict) or frozen.get("bytes") != source_id["bytes"] or frozen.get("sha256") != source_id["sha256"]:
            raise ValueError(f"support source is not bound by the reviewed source-freeze manifest: {rel}")
        dst = bundle_out / "source" / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)
    contract = jload(Q3_FIXTURE / "runtime-contract-receipt.json")
    contract["source_freeze_sha256"] = source_freeze_id["sha256"]
    contract["sources"] = {rel: ident(root / rel) for rel in selected_source if rel.startswith("vendor/")}
    shutil.copyfile(Q3_FIXTURE / "runtime-contract-receipt.json", root_out / "runtime-contract-receipt.json")
    (root_out / "runtime-contract-receipt.json").write_text(json.dumps(contract, indent=2, sort_keys=True) + "\n")

    (bundle_out / "binaries").mkdir()
    for name in ("bootstrap", "telemetry-limit-launcher", "telemetry-extension"):
        shutil.copyfile(input_dir / name, bundle_out / "binaries" / name)
    identity_dir = bundle_out / "build-identities"
    identity_dir.mkdir()
    shutil.copyfile(args.build_manifest, identity_dir / "canonical-build-manifest.json")
    bundle_rows = []
    for path in sorted(bundle_out.rglob("*")):
        if path.is_file():
            bundle_rows.append({"path": path.relative_to(bundle_out).as_posix(), **ident(path)})
    bundle_manifest = {"schema_version": 1, "files": bundle_rows,
                       "canonical_build_manifest_sha256": build_id["sha256"],
                       "source_freeze_manifest_sha256": source_freeze_id["sha256"]}
    (bundle_out / "selected-files.sha256.json").write_text(json.dumps(bundle_manifest, indent=2, sort_keys=True) + "\n")

    image_tar.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(verified_image_archive, image_tar)
    if ident(image_tar) != image_verification["archive"]:
        raise ValueError("staged image archive bytes differ from independently verified source")
    staged_plan = {
        "schema_version": 1, "scope": "HOST_ONLY_ACTUAL_BOOTSTRAP_SF1_FIXTURE",
        "qualification_state": "PREPARED_NOT_EXECUTED", "execution_status": "NOT_RUN",
        "query": args.query, "scale_factor": 1, "required_tables": required_tables,
        "reference_file": reference_path.name,
        "container_image": image, "container_image_archive": str(image_tar),
        "network": "none", "container_memory_bytes": 2 * 1024**3,
        "container_memory_profile": "2 GiB functional SF1 profile; not AWS prediction",
        "worker_fixed_heap_bytes": 16 * 1024**2,
        "helper_address_space_limit_bytes": 40 * 1024**2,
        "producer_wait_ms": 100, "scratch": "disk-backed isolated guest ext4; no tmpfs",
        "request": request, "request_id": args.attempt_id,
        "config_identity": config["_config_sha256"], "dataset_identity": config["_data_sha256"],
        "source_freeze_sha256": source_freeze_id["sha256"], "build_manifest_identity": build_id,
        "input_bindings": staged,
        "packages": {"worker_zip": ident(args.worker_zip), "telemetry_layer_zip": ident(args.helper_layer_zip),
                     "extracted_members": {"bootstrap": ident(input_dir / "bootstrap"),
                         "telemetry-limit-launcher": ident(input_dir / "telemetry-limit-launcher"),
                         "telemetry-extension": ident(input_dir / "telemetry-extension")}},
        "container_image_archive_verification": image_verification,
        "bundle_root": str(bundle_out),
        "request_schema": {"fields": sorted(schema_fields), "required": sorted(schema_required)},
        "expected_runtime_flow": ["runtime invocation response", "matching telemetry runtimeDone",
                                  "helper receipt settlement", "extension SHUTDOWN"],
        "external_effects": "none; local mocks only; no campaign ledger writes",
        "runtime_qualification_output": "PENDING_NOT_YET_EXECUTED"
    }
    (root_out / "fixture-plan.json").write_text(json.dumps(staged_plan, indent=2, sort_keys=True) + "\n")
    rows = []
    for path in sorted(root_out.rglob("*")):
        if path.is_file() and path.name not in ("preparation-manifest.json", "materialization-receipt.json"):
            rows.append({"path": path.relative_to(root_out).as_posix(), **ident(path)})
    manifest = {"schema_version": 1, "fixture_version": args.fixture_label,
                "query": args.query, "qualification_state": "PREPARED_NOT_EXECUTED",
                "execution_status": "NOT_RUN", "source_build_package_identity_review": {
                    "action_or_checkpoint": action,
                    "receipt": {"path": str(review_path), **review_identity}},
                "external_objects": {},
                "files": rows}
    manifest_path = root_out / "preparation-manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    receipt_out = {"schema_version": 1, "status": "PREPARED_NOT_LAUNCHED",
                   "fixture_root": str(root_out), "query": args.query,
                   "preparation_manifest": {"path": str(manifest_path), "sha256": sha(manifest_path), "file_count": len(rows)},
                   "bundle_root": str(bundle_out),
                   "bundle_manifest": {"path": str(bundle_out / "selected-files.sha256.json"),
                                       "sha256": sha(bundle_out / "selected-files.sha256.json"),
                                       "file_count": len(bundle_rows)},
                   "build_receipt": {"path": str(args.build_receipt.resolve()), "sha256": sha(args.build_receipt)},
                   "docker_image_archive": {"path": str(image_tar), **ident(image_tar)},
                   "image_recovery_receipt": {"path": str(args.image_verification_receipt.resolve()),
                                              **ident(args.image_verification_receipt)},
                   "qemu_started": False, "docker_run_started": False, "cloud_calls": False}
    (root_out / "materialization-receipt.json").write_text(json.dumps(receipt_out, indent=2, sort_keys=True) + "\n")
    print(json.dumps(receipt_out, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
