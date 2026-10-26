#!/usr/bin/env python3
"""Build and offline-verify the isolated archive-auditor ZIP.

No AWS APIs are used here. Default mode is read-only inspection. Use --build
only after the staged sources and mock tests are final and reviewed locally.
"""
from __future__ import annotations

import argparse
import ast
import base64
import hashlib
import importlib.metadata as metadata
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import zipfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
STAGE = ROOT / "evidence/qualification/in-region-archive-auditor-v1/session-stage"
DEFAULT_OUT = HERE / "package"
SOURCE_FILES = ("session_handler.py", "handler.py", "trace_reader.py")
DEPENDENCIES = {
    "boto3": ("boto3", "1.43.103"),
    "botocore": ("botocore", "1.43.103"),
    "s3transfer": ("s3transfer", "0.19.2"),
    "jmespath": ("jmespath", "1.1.0"),
    "python-dateutil": ("dateutil", "2.9.0.post0"),
    "six": ("six.py", "1.17.0"),
    "urllib3": ("urllib3", "2.7.0"),
}
DIST_INFO_PREFIXES = {
    "boto3": "boto3-", "botocore": "botocore-", "s3transfer": "s3transfer-",
    "jmespath": "jmespath-", "python-dateutil": "python_dateutil-",
    "six": "six-", "urllib3": "urllib3-",
}
NATIVE_SUFFIXES = {".so", ".dylib", ".dll", ".pyd", ".a", ".o"}
CONFIG_LIMITS = {
    "max_total_bytes": 34381758464,
    "max_chunks": 2048,
    "max_objects": 4099,
    "max_index_bytes": 4 * 1024**2,
    "max_chunk_bytes": 8 * 1024**2,
    "max_events": 250_000_000,
    "min_free_bytes": 2 * 1024**3,
    "timeout_safety_ms": 60_000,
}


def canonical(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True, allow_nan=False).encode("utf-8")


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while block := stream.read(1024 * 1024):
            digest.update(block)
    return digest.hexdigest()


def canonical_source_hash(names: tuple[str, ...], prefix: bytes) -> str:
    rows = []
    for name in names:
        data = (STAGE / name).read_bytes()
        rows.append(name.encode("ascii") + b"\0" + len(data).to_bytes(8, "big") + data)
    return sha(prefix + b"".join(rows))


def _verify_runtime_sources() -> list[dict]:
    rows = []
    for name in SOURCE_FILES:
        path = STAGE / name
        if not path.is_file() or path.is_symlink():
            raise ValueError(f"STAGED_SOURCE_MISSING_OR_SYMLINK:{name}")
        raw = path.read_bytes()
        ast.parse(raw.decode("utf-8"), filename=name, feature_version=(3, 13))
        rows.append({"path": name, "bytes": len(raw), "sha256": sha(raw)})
    return rows


def _metadata_dir(site_packages: Path, distribution: str) -> Path:
    prefix = DIST_INFO_PREFIXES[distribution]
    matches = sorted(site_packages.glob(prefix + "*.dist-info"))
    if len(matches) != 1 or not matches[0].is_dir():
        raise ValueError(f"DIST_INFO_NOT_UNIQUE:{distribution}:{len(matches)}")
    return matches[0]


def _dist_requires_python(dist_info: Path) -> str:
    metadata_file = dist_info / "METADATA"
    if not metadata_file.is_file():
        raise ValueError(f"DIST_METADATA_MISSING:{dist_info.name}")
    for line in metadata_file.read_text("utf-8").splitlines():
        if line.lower().startswith("requires-python:"):
            return line.split(":", 1)[1].strip()
    return ""


def _dist_wheel_tags(dist_info: Path) -> list[str]:
    wheel = dist_info / "WHEEL"
    if not wheel.is_file():
        raise ValueError(f"DIST_WHEEL_METADATA_MISSING:{dist_info.name}")
    tags = [line.split(":", 1)[1].strip() for line in wheel.read_text("utf-8").splitlines()
            if line.startswith("Tag:")]
    if not tags or any(tag not in {"py3-none-any", "py2-none-any", "py2.py3-none-any"} for tag in tags):
        raise ValueError(f"NON_UNIVERSAL_DEPENDENCY_WHEEL:{dist_info.name}:{tags}")
    return tags


def _reject_native_bytes(data: bytes, path: Path) -> None:
    if (data.startswith(b"\x7fELF") or data.startswith(b"MZ")
            or data[:4] in {b"\xfe\xed\xfa\xce", b"\xce\xfa\xed\xfe", b"\xfe\xed\xfa\xcf",
                            b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe", b"\xbe\xba\xfe\xca"}):
        raise ValueError(f"NATIVE_BINARY_SIGNATURE_FORBIDDEN:{path}")


def _assert_py313_allowed(specifier: str, package: str) -> None:
    try:
        from packaging.specifiers import SpecifierSet
        from packaging.version import Version
    except ImportError as error:
        raise RuntimeError("BUILD_HOST_REQUIRES_PACKAGING_FOR_REQUIRES_PYTHON_CHECK") from error
    if specifier and not SpecifierSet(specifier).contains(Version("3.13"), prereleases=True):
        raise ValueError(f"DEPENDENCY_REQUIRES_PYTHON_EXCLUDES_3_13:{package}:{specifier}")


def _copy_tree_files(source: Path, target_prefix: str, target_root: Path,
                     records: list[dict], *, omit_record: bool = False) -> None:
    for item in sorted(source.rglob("*")):
        if item.is_symlink():
            raise ValueError(f"SYMLINK_IN_PACKAGE_INPUT:{item}")
        if not item.is_file():
            continue
        rel = item.relative_to(source)
        if any(part in {"__pycache__", "tests", "test"} for part in rel.parts):
            continue
        if item.suffix in {".pyc", ".pyo"}:
            continue
        if item.name == "RECORD" and omit_record:
            continue
        if item.suffix.lower() in NATIVE_SUFFIXES:
            raise ValueError(f"NATIVE_BINARY_FORBIDDEN:{item}")
        archive_path = Path(target_prefix) / rel
        destination = target_root / archive_path
        destination.parent.mkdir(parents=True, exist_ok=True)
        data = item.read_bytes()
        _reject_native_bytes(data, item)
        destination.write_bytes(data)
        records.append({"path": archive_path.as_posix(), "bytes": len(data), "sha256": sha(data)})


def _locate_distribution(site_packages: Path, package: str,
                         module: str, version: str) -> tuple[Path, Path, str]:
    normalized = package.lower().replace("_", "-")
    dist = next((item for item in metadata.distributions(path=[str(site_packages)])
                 if (item.metadata.get("Name", "").lower().replace("_", "-") == normalized)), None)
    if dist is None:
        raise ValueError(f"PINNED_DEPENDENCY_MISSING:{package}")
    actual = dist.version
    if actual != version:
        raise ValueError(f"DEPENDENCY_VERSION_MISMATCH:{package}:{actual}:{version}")
    dist_info = _metadata_dir(site_packages, package)
    requires_python = _dist_requires_python(dist_info)
    _assert_py313_allowed(requires_python, package)
    _dist_wheel_tags(dist_info)
    module_path = site_packages / module
    if not module_path.exists():
        raise ValueError(f"DEPENDENCY_MODULE_MISSING:{package}:{module}")
    return dist_info, module_path, requires_python


def collect_package(site_packages: Path) -> tuple[Path, list[dict], dict]:
    if not site_packages.is_dir():
        raise ValueError(f"SDK_SITE_PACKAGES_MISSING:{site_packages}")
    source_rows = _verify_runtime_sources()
    with tempfile.TemporaryDirectory(prefix="auditor-package-stage-") as tmp:
        assembled = Path(tmp)
        rows: list[dict] = []
        for source in SOURCE_FILES:
            data = (STAGE / source).read_bytes()
            _reject_native_bytes(data, STAGE / source)
            (assembled / source).write_bytes(data)
            rows.append({"path": source, "bytes": len(data), "sha256": sha(data)})

        dependency_records = {}
        for distribution, (module, expected) in DEPENDENCIES.items():
            dist_info, module_path, requires_python = _locate_distribution(
                site_packages, distribution, module, expected)
            if module_path.is_dir():
                _copy_tree_files(module_path, module, assembled, rows)
            else:
                data = module_path.read_bytes()
                _reject_native_bytes(data, module_path)
                (assembled / module_path.name).write_bytes(data)
                rows.append({"path": module_path.name, "bytes": len(data), "sha256": sha(data)})
            _copy_tree_files(dist_info, dist_info.name, assembled, rows, omit_record=True)
            dependency_records[distribution] = {
                "version": expected,
                "requires_python": requires_python,
                "dist_info": dist_info.name,
                "wheel_tags": _dist_wheel_tags(dist_info),
            }

        rows.sort(key=lambda row: row["path"])
        if len({row["path"] for row in rows}) != len(rows):
            raise ValueError("DUPLICATE_PACKAGE_PATH")
        campaign_identity = _active_campaign_identity()
        manifest = {
            "schema_version": 1,
            "runtime": "python3.13",
            "architecture": "x86_64",
            "source_files": source_rows,
            "campaign_config_sha256": campaign_identity["sha256"],
            "dependencies": dependency_records,
            "members": rows,
            "excluded": ["tests", "fixtures", "pycache", "bytecode", "native binaries", "credentials"],
        }
        manifest_bytes = canonical(manifest) + b"\n"
        manifest_sha = sha(manifest_bytes)
        archive = tempfile.NamedTemporaryFile(prefix="auditor-package-", suffix=".zip", delete=False)
        archive_path = Path(archive.name)
        archive.close()
        with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED,
                             compresslevel=9, strict_timestamps=True) as zf:
            for record in rows:
                path = assembled / record["path"]
                info = zipfile.ZipInfo(record["path"], date_time=(1980, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                info.create_system = 3
                info.external_attr = (0o100644 & 0xFFFF) << 16
                info.flag_bits = 0
                zf.writestr(info, path.read_bytes(), compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
        return archive_path, rows, {
            "manifest": manifest,
            "manifest_bytes": manifest_bytes,
            "manifest_sha256": manifest_sha,
            "source_file_rows": source_rows,
            "dependency_records": dependency_records,
        }


def _active_campaign_identity() -> dict:
    raw = (ROOT / "config/campaign.json").read_bytes()
    config = json.loads(raw)
    expected = {
        "campaign_id": "lambda-granular-v3-capture-r10",
        "account": "356764711652",
        "bucket": "harsh-lambda-full-v1-356764711652",
        "region": "us-west-1",
        "profile": "edinburgh-shyam",
        "artifact_prefix": "campaigns/lambda-granular-v3-capture-r10",
        "role_name": "LambdaBasicExecutionRole-harsh",
    }
    actual = {"campaign_id": config.get("campaign_id"), **config.get("aws", {})}
    for key, value in expected.items():
        if actual.get(key) != value:
            raise ValueError(f"ACTIVE_CAMPAIGN_IDENTITY_MISMATCH:{key}")
    return {"sha256": sha(raw), **expected}


def make_deployment_config(package_sha: str, source_manifest_sha: str) -> dict:
    identity = _active_campaign_identity()
    reader_sha = sha((STAGE / "trace_reader.py").read_bytes())
    auditor_source_sha = canonical_source_hash(
        ("handler.py", "trace_reader.py"), b"IN_REGION_ARCHIVE_AUDITOR_SOURCE_V1\0")
    session_source_sha = canonical_source_hash(
        ("session_handler.py", "handler.py", "trace_reader.py"),
        b"IN_REGION_ARCHIVE_AUDITOR_SESSION_V1\0")
    core = {
        "campaign_id": "lambda-granular-v3-capture-r10",
        "bucket": "harsh-lambda-full-v1-356764711652",
        "artifact_prefix": "campaigns/lambda-granular-v3-capture-r10",
        "region": "us-west-1",
        **CONFIG_LIMITS,
        "trace_reader_sha256": reader_sha,
        "auditor_source_sha256": auditor_source_sha,
        "auditor_code_sha256": package_sha,
    }
    return {
        "schema_version": 1,
        "campaign_id": "lambda-granular-v3-capture-r10",
        "bucket": "harsh-lambda-full-v1-356764711652",
        "region": "us-west-1",
        "session_prefix": "campaigns/lambda-granular-v3-capture-r10/auditor-sessions/v1",
        "max_jobs": 64,
        "max_session_seconds": 840,
        "poll_interval_ms": 1000,
        "min_job_start_ms": 45_000,
        "end_write_guard_ms": 30_000,
        "session_source_sha256": session_source_sha,
        "auditor_source_sha256": auditor_source_sha,
        "auditor_code_sha256": package_sha,
        "source_manifest_sha256": source_manifest_sha,
        "core_deployment": core,
        "function": {
            "runtime": "python3.13",
            "architecture": "x86_64",
            "memory_mb": 3072,
            "timeout_seconds": 900,
            "ephemeral_storage_mb": 10240,
            "role_arn": "arn:aws:iam::356764711652:role/LambdaBasicExecutionRole-harsh",
        },
        "campaign_config_sha256": identity["sha256"],
    }


def offline_verify(package_zip: Path, python313: str) -> dict:
    if not Path(python313).is_file():
        raise ValueError(f"PYTHON313_NOT_FOUND:{python313}")
    with tempfile.TemporaryDirectory(prefix="auditor-offline-verify-") as tmp:
        extracted = Path(tmp) / "zip"
        extracted.mkdir()
        with zipfile.ZipFile(package_zip) as zf:
            bad = zf.testzip()
            if bad:
                raise ValueError(f"PACKAGE_ZIP_CRC_FAILURE:{bad}")
            zf.extractall(extracted)
        import_code = r'''import json, socket, sys
def deny(*args, **kwargs): raise RuntimeError("NETWORK_DISABLED_DURING_PACKAGE_IMPORT")
socket.socket.connect = deny
socket.create_connection = deny
sys.path.insert(0, sys.argv[1])
import boto3, botocore, s3transfer, jmespath, dateutil, six, urllib3
import handler, session_handler, trace_reader
assert boto3.__version__ == "1.43.103"
assert botocore.__version__ == "1.43.103"
assert s3transfer.__version__ == "0.19.2"
print(json.dumps({"status":"IMPORTS_OK","python":sys.version.split()[0],"sdk":"boto3/1.43.103"},sort_keys=True))
'''
        result = subprocess.run([python313, "-c", import_code, str(extracted)],
                                text=True, capture_output=True, timeout=60)
        if result.returncode:
            raise RuntimeError("PACKAGE_IMPORT_FAILED:" + result.stderr[-2000:])
        return {"status": "PASS", "import_output": result.stdout.strip()}


def run_mock_tests(python313: str) -> dict:
    test_path = STAGE / "test_session_handler.py"
    if not test_path.is_file():
        raise ValueError("STAGED_MOCK_TESTS_MISSING")
    code = r'''import runpy, socket, sys
def deny(*args, **kwargs): raise RuntimeError("NETWORK_DISABLED_DURING_TESTS")
socket.socket.connect = deny
socket.create_connection = deny
sys.path.insert(0, sys.argv[1])
sys.argv = [sys.argv[1]]
runpy.run_path(sys.argv[0], run_name="__main__")
'''
    result = subprocess.run([python313, "-c", code, str(test_path)],
                            text=True, capture_output=True, timeout=300)
    if result.returncode:
        raise RuntimeError("STAGED_MOCK_TESTS_FAILED:" + result.stdout[-2000:] + result.stderr[-2000:])
    return {"status": "PASS", "stdout": result.stdout[-2000:], "stderr": result.stderr[-4000:]}


def run_deployment_mock_tests(python313: str, package_zip: Path) -> dict:
    test_path = HERE / "test_deploy_recipe.py"
    with tempfile.TemporaryDirectory(prefix="auditor-deploy-tests-") as tmp:
        unpacked = Path(tmp) / "package"
        unpacked.mkdir()
        with zipfile.ZipFile(package_zip) as zf:
            zf.extractall(unpacked)
        code = r'''import runpy, socket, sys
def deny(*args, **kwargs): raise RuntimeError("NETWORK_DISABLED_DURING_DEPLOY_TESTS")
socket.socket.connect = deny
socket.create_connection = deny
sys.path.insert(0, sys.argv[1])
sys.path.insert(0, __import__("os").path.dirname(sys.argv[2]))
sys.argv = [sys.argv[2]]
runpy.run_path(sys.argv[0], run_name="__main__")
'''
        result = subprocess.run([python313, "-c", code, str(unpacked), str(test_path)],
                                text=True, capture_output=True, timeout=180)
        if result.returncode:
            raise RuntimeError("DEPLOYMENT_MOCK_TESTS_FAILED:" + result.stdout[-2000:] + result.stderr[-3000:])
        return {"status": "PASS", "stdout": result.stdout[-1000:], "stderr": result.stderr[-3000:]}


def _write_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("wb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(tmp, path)


def main() -> int:
    ap = argparse.ArgumentParser()
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--inspect", action="store_true", help="read-only source/dependency inspection (default)")
    mode.add_argument("--build", action="store_true", help="build package after comparing two deterministic ZIPs")
    ap.add_argument("--sdk-site-packages", type=Path)
    ap.add_argument("--python313", default="/Users/harshkashyap/.local/bin/python3.13")
    ap.add_argument("--output-dir", type=Path, default=DEFAULT_OUT)
    args = ap.parse_args()
    sdk_site = args.sdk_site_packages
    if sdk_site is None:
        try:
            sdk_site = Path(metadata.distribution("boto3").locate_file(""))
        except metadata.PackageNotFoundError as error:
            raise SystemExit("Pass --sdk-site-packages for the currently installed pure-Python AWS SDK site-packages") from error
    archive1, rows1, details1 = collect_package(sdk_site.resolve())
    try:
        package_sha = sha_file(archive1)
        zip_bytes = archive1.read_bytes()
        with zipfile.ZipFile(archive1) as zf:
            zip_members = zf.namelist()
        if not args.build:
            print(json.dumps({"mode": "inspect", "members": len(rows1), "package_bytes": len(zip_bytes),
                              "package_sha256": package_sha, "source_manifest_sha256": details1["manifest_sha256"],
                              "runtime": "python3.13", "architecture": "x86_64"}, sort_keys=True, indent=2))
            return 0

        archive2, rows2, details2 = collect_package(sdk_site.resolve())
        try:
            if archive1.read_bytes() != archive2.read_bytes() or rows1 != rows2:
                raise RuntimeError("NONDETERMINISTIC_PACKAGE_REBUILD")
        finally:
            archive2.unlink(missing_ok=True)
        tests = run_mock_tests(args.python313)
        imports = offline_verify(archive1, args.python313)
        deployment_tests = run_deployment_mock_tests(args.python313, archive1)
        manifest_bytes = details1["manifest_bytes"]
        dependency_lock = {"schema_version": 1, "runtime": "python3.13",
                           "architecture": "x86_64", "dependencies": details1["dependency_records"]}
        dependency_lock_bytes = canonical(dependency_lock) + b"\n"
        deploy_config = make_deployment_config(package_sha, details1["manifest_sha256"])
        config_bytes = canonical(deploy_config) + b"\n"
        receipt = {
            "schema_version": 1,
            "package_sha256": package_sha,
            "package_bytes": len(zip_bytes),
            "source_manifest_sha256": details1["manifest_sha256"],
            "dependency_lock_sha256": sha(dependency_lock_bytes),
            "deployment_config_sha256": sha(config_bytes),
            "campaign_config_sha256": _active_campaign_identity()["sha256"],
            "mock_test_sha256": sha((STAGE / "test_session_handler.py").read_bytes()),
            "workflow_scripts": {
                "package_builder.py": sha(Path(__file__).resolve().read_bytes()),
                "deploy_auditor.py": sha((HERE / "deploy_auditor.py").read_bytes()),
                "admission.py": sha((HERE / "admission.py").read_bytes()),
                "test_deploy_recipe.py": sha((HERE / "test_deploy_recipe.py").read_bytes()),
            },
            "member_count": len(zip_members),
            "members_sha256": sha(canonical(zip_members)),
            "mock_tests": tests,
            "deployment_mock_tests": deployment_tests,
            "package_import": imports,
            "reproducibility": "two consecutive independently assembled ZIP byte streams matched",
        }
        out = args.output_dir.resolve()
        out.mkdir(parents=True, exist_ok=True)
        _write_atomic(out / "auditor.zip", zip_bytes)
        _write_atomic(out / "source-manifest.json", manifest_bytes)
        _write_atomic(out / "dependency-lock.json", dependency_lock_bytes)
        _write_atomic(out / "deployment-config.json", config_bytes)
        _write_atomic(out / "build-receipt.json", canonical(receipt) + b"\n")
        print(json.dumps(receipt, sort_keys=True, indent=2))
        return 0
    finally:
        archive1.unlink(missing_ok=True)


if __name__ == "__main__":
    raise SystemExit(main())
