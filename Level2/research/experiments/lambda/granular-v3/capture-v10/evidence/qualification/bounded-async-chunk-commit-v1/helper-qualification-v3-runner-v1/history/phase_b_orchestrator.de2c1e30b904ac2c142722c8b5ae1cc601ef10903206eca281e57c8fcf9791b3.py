"""Root-reviewed AL2023 Phase B orchestrator. No data query or cloud API calls."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import stat
import subprocess
import tempfile
import time
import uuid

import phase_b_driver

HERE = Path(__file__).resolve().parent
POLICY = HERE / "runner-policy-v1.json"
MAX_REVIEW_BYTES = 256 * 1024
MAX_OVERLAY_FILES = 20_000
MAX_OVERLAY_BYTES = 2 * 1024 * 1024 * 1024
CONTAINER_TIMEOUT_SECONDS = 300
CONTAINER_IMAGE_ID = "sha256:cf372407df7d815064757de1f75ed003d020d5255f77b963f2da7583d00fdaaa"
IMAGE_SHA256 = "36074d65f9fc0e374385509d21ec732c3f56fe08aa38de5943e313ba32faf091"
OVERLAY_SHA256 = "44773d5ce97f8f5c015d5ba75a4b1f5d52fdb5796d092081c06f1ed97f02ca04"
HISTORICAL_HELPER_SHA256 = "8fbd1ad2b3e62b2ce728d6b416e423027529eacc7b89f10786154b59305bd1e9"


class Refusal(RuntimeError):
    pass


def sha_file(path: Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        while block := stream.read(1024 * 1024):
            h.update(block)
    return h.hexdigest()


def read_json(path: Path, cap: int = MAX_REVIEW_BYTES) -> tuple[dict, bytes]:
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise Refusal("REVIEW_NOT_REGULAR")
    before = path.stat()
    if not 0 < before.st_size <= cap:
        raise Refusal("REVIEW_SIZE")
    raw = path.read_bytes()
    after = path.stat()
    if len(raw) != before.st_size or (before.st_dev, before.st_ino, before.st_size,
            before.st_mtime_ns) != (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns):
        raise Refusal("REVIEW_CHANGED_DURING_READ")
    try:
        value = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise Refusal("REVIEW_JSON") from error
    if not isinstance(value, dict):
        raise Refusal("REVIEW_OBJECT_REQUIRED")
    return value, raw


def safe_relative(root: Path, value: object, *, must_be_dir: bool = False) -> Path:
    if not isinstance(value, str) or not value or Path(value).is_absolute():
        raise Refusal("PATH_MUST_BE_RELATIVE")
    parts = Path(value).parts
    if any(part in ("", ".", "..") or part.lower() in ("reserve", "sealed-reserve")
           for part in parts):
        raise Refusal("PATH_COMPONENT_REJECTED")
    root = Path(root).resolve(strict=True)
    cursor = root
    for part in parts:
        cursor = cursor / part
        info = cursor.lstat()
        if stat.S_ISLNK(info.st_mode):
            raise Refusal("PATH_SYMLINK")
    if must_be_dir and not cursor.is_dir():
        raise Refusal("DIRECTORY_REQUIRED")
    if not must_be_dir and not cursor.is_file():
        raise Refusal("FILE_REQUIRED")
    try:
        cursor.resolve(strict=True).relative_to(root)
    except ValueError as error:
        raise Refusal("PATH_ESCAPES_ROOT") from error
    return cursor


def validate_execution_review(root: Path, review_path: Path, preflight: dict,
                              input_review_path: Path, source_manifest_sha: str,
                              policy_path: Path = POLICY) -> dict:
    review_path = safe_relative(root, str(Path(review_path).relative_to(root)), must_be_dir=False)
    review, raw = read_json(review_path)
    policy_sha = sha_file(policy_path)
    expected = {
        "schema": "phase-b-execution-review-v1",
        "status": "ROOT_REVIEWED_PHASE_B_EXECUTION",
        "execution_allowed": True,
        "scope": "AL2023_LOCAL_PROTOCOL_ONLY_NO_QUERY_NO_CLOUD",
        "input_review_sha256": sha_file(input_review_path),
        "candidate_sha256": sha_file(phase_b_driver.CANDIDATE),
        "source_manifest_sha256": source_manifest_sha,
        "runner_sha256": sha_file(Path(__file__)),
        "runner_policy_sha256": policy_sha,
        "helper_sha256": preflight["new_helper"]["sha256"],
        "launcher_sha256": preflight["launcher"]["sha256"],
        "probe_sha256": preflight["synthetic_probe_elf"]["sha256"],
        "image_sha256": IMAGE_SHA256,
        "overlay_manifest_sha256": OVERLAY_SHA256,
        "image_id": CONTAINER_IMAGE_ID,
        "healthy_rounds": 2,
        "healthy_events_per_round": 50_000,
        "fault_case": "trace_cap",
        "fault_rounds": 1,
    }
    for key, wanted in expected.items():
        if review.get(key) != wanted:
            raise Refusal(f"EXECUTION_REVIEW_BINDING:{key}")
    resources = review.get("container_resources")
    if resources != {"memory_bytes": 192 * 1024 * 1024,
                     "memory_swap_bytes": 192 * 1024 * 1024,
                     "cpus": 2, "pids": 96, "tmpfs_bytes": 96 * 1024 * 1024,
                     "user": "65534:65534", "network": "none",
                     "read_only_root": True, "cap_drop_all": True,
                     "no_new_privileges": True}:
        raise Refusal("EXECUTION_REVIEW_RESOURCE_CONTRACT")
    if review.get("main_admission") is not False or review.get("lambda_invocation") is not False:
        raise Refusal("EXECUTION_REVIEW_SCOPE_FLAG")
    review["review_sha256"] = hashlib.sha256(raw).hexdigest()
    return review


def verify_overlay(root: Path, overlay_root_rel: object, members: object) -> Path:
    overlay_root = safe_relative(root, overlay_root_rel, must_be_dir=True)
    if type(members) is not list or not members or len(members) > MAX_OVERLAY_FILES:
        raise Refusal("OVERLAY_MEMBER_LIST")
    total = 0
    seen = set()
    for row in members:
        if not isinstance(row, dict):
            raise Refusal("OVERLAY_MEMBER_ROW")
        rel = row.get("path")
        if not isinstance(rel, str) or rel in seen:
            raise Refusal("OVERLAY_MEMBER_DUPLICATE")
        seen.add(rel)
        path = safe_relative(overlay_root, rel)
        size = row.get("bytes")
        digest = row.get("sha256")
        mode = row.get("mode")
        if (type(size) is not int or size < 0 or type(mode) is not int
                or not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest)):
            raise Refusal("OVERLAY_MEMBER_METADATA")
        st = path.stat()
        if st.st_size != size or stat.S_IMODE(st.st_mode) != mode or sha_file(path) != digest:
            raise Refusal("OVERLAY_MEMBER_MISMATCH")
        total += size
        if total > MAX_OVERLAY_BYTES:
            raise Refusal("OVERLAY_TOTAL_SIZE_CAP")
    manifest = overlay_root / "overlay-files.sha256.json"
    if not manifest.is_file() or manifest.is_symlink() or sha_file(manifest) != OVERLAY_SHA256:
        raise Refusal("OVERLAY_MANIFEST_MISMATCH")
    return overlay_root


def docker_run_argv(image_id: str, *, helper: Path, launcher: Path, probe: Path,
                    package: Path, source_root: Path, overlay: Path,
                    tls_dir: Path, output: Path, name: str) -> list[str]:
    script = ("set -eu; p=/var/lang/bin/python3.12; "
              "$p /qualification/phase-b/fixture/protocol_fixture.py "
              "--binary /opt/granular-telemetry/telemetry-extension "
              "--launcher-binary /qualification/telemetry-limit-launcher "
              "--probe-binary /qualification/remote-trace-probe "
              "--source-root /qualification/source-root --output /output/healthy --rounds 2; "
              "$p /qualification/phase-b/fixture/protocol_fixture.py "
              "--binary /opt/granular-telemetry/telemetry-extension "
              "--launcher-binary /qualification/telemetry-limit-launcher "
              "--probe-binary /qualification/remote-trace-probe "
              "--source-root /qualification/source-root --output /output/trace-cap "
              "--rounds 1 --fault-case trace_cap")
    return [
        "docker", "run", "--name", name, "--pull=never", "--platform=linux/amd64",
        "--network=none", "--read-only", "--memory=192m", "--memory-swap=192m",
        "--cpus=2", "--pids-limit=96", "--cap-drop=ALL",
        "--security-opt=no-new-privileges", "--user=65534:65534",
        "--add-host=sandbox.localdomain:127.0.0.1",
        "--tmpfs", "/tmp:rw,nosuid,nodev,size=96m",
        "--mount", f"type=bind,src={overlay},dst=/var/lang,readonly",
        "--mount", f"type=bind,src={helper},dst=/opt/granular-telemetry/telemetry-extension,readonly",
        "--mount", f"type=bind,src={launcher},dst=/qualification/telemetry-limit-launcher,readonly",
        "--mount", f"type=bind,src={probe},dst=/qualification/remote-trace-probe,readonly",
        "--mount", f"type=bind,src={package},dst=/qualification/phase-b,readonly",
        "--mount", f"type=bind,src={source_root},dst=/qualification/source-root,readonly",
        "--mount", f"type=bind,src={tls_dir},dst=/fixture-tls,readonly",
        "--mount", f"type=bind,src={output},dst=/output",
        "--env", "QUALIFICATION_TLS_CERTIFICATE=/fixture-tls/server-cert.pem",
        "--env", "QUALIFICATION_TLS_PRIVATE_KEY=/fixture-tls/server-key.pem",
        "--env", "PYTHONHOME=/var/lang", "--env", "LD_LIBRARY_PATH=/var/lang/lib",
        "--env", "PYTHONPATH=/qualification/phase-b/fixture:/qualification/phase-b",
        "--entrypoint", "/bin/sh", image_id, "-euc", script,
    ]


def _write_json(path: Path, value: dict) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, sort_keys=True, indent=2) + "\n")
    os.replace(temporary, path)


def _run(command: list[str], *, timeout: int, stdout_path: Path,
         stderr_path: Path, env: dict | None = None) -> int:
    with stdout_path.open("xb") as stdout, stderr_path.open("xb") as stderr:
        try:
            result = subprocess.run(command, stdout=stdout, stderr=stderr, timeout=timeout,
                                    check=False, env=env)
            return result.returncode
        except subprocess.TimeoutExpired:
            return 124


def execute(root: Path, input_review_path: Path, execution_review_path: Path,
            output_rel: str, source_root_rel: str, overlay_root_rel: str,
            *, command_runner=_run) -> dict:
    root = Path(root).resolve(strict=True)
    preflight = phase_b_driver.validate_reviewed_inputs(
        root, phase_b_driver.CANDIDATE, input_review_path)
    source_manifest = preflight["source_manifest"]
    review = validate_execution_review(root, execution_review_path, preflight,
                                       input_review_path, source_manifest["sha256"])
    source_root = safe_relative(root, source_root_rel, must_be_dir=True)
    overlay = verify_overlay(root, overlay_root_rel, review.get("overlay_members"))
    output = safe_relative(root, output_rel, must_be_dir=True)
    if any(output.iterdir()):
        raise Refusal("OUTPUT_DIRECTORY_MUST_BE_EMPTY")
    if platform.system() != "Linux" or platform.machine() not in ("x86_64", "amd64"):
        raise Refusal("OUTER_GUEST_MUST_BE_LINUX_X86_64")
    run_id = str(uuid.uuid4())
    name = "phase-b-" + run_id
    output.mkdir(exist_ok=True)
    receipt = {"schema": "phase-b-orchestration-run-v1", "run_id": run_id,
               "status": "STARTED", "preflight_status": preflight["status"],
               "execution_review_sha256": review["review_sha256"],
               "query_performed": False, "cloud_calls_performed": False,
               "main_admission": False, "lambda_invocation": False,
               "started_monotonic_ns": time.monotonic_ns()}
    receipt_path = output / "orchestration-receipt.json"
    _write_json(receipt_path, receipt)
    tls = Path(tempfile.mkdtemp(prefix="phase-b-tls-"))
    key = tls / "server-key.pem"
    cert = tls / "server-cert.pem"
    try:
        openssl_rc = command_runner(
            ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
             "-subj", "/CN=127.0.0.1", "-addext", "subjectAltName=IP:127.0.0.1,DNS:localhost",
             "-addext", "basicConstraints=critical,CA:FALSE", "-addext",
             "extendedKeyUsage=serverAuth", "-keyout", str(key), "-out", str(cert)],
            timeout=30, stdout_path=output / "tls.stdout.log",
            stderr_path=output / "tls.stderr.log")
        if openssl_rc != 0 or not cert.is_file() or not key.is_file():
            raise Refusal("TLS_ASSET_CREATION_FAILED")
        key.chmod(0o600)
        docker = shutil.which("docker")
        if not docker:
            raise Refusal("DOCKER_NOT_FOUND")
        info = subprocess.run([docker, "info", "--format", "{{.Architecture}}"],
                              capture_output=True, text=True, timeout=15, check=False)
        if info.returncode != 0 or info.stdout.strip() not in ("x86_64", "amd64"):
            raise Refusal("DOCKER_SERVER_MUST_BE_X86_64")
        image_archive = Path(root) / preflight["al2023_image_archive"]["path"]
        load_rc = command_runner([docker, "load", "--input", str(image_archive)], timeout=60,
                                 stdout_path=output / "image-load.stdout.log",
                                 stderr_path=output / "image-load.stderr.log")
        if load_rc != 0:
            raise Refusal("PINNED_IMAGE_LOAD_FAILED")
        inspect = subprocess.run([docker, "image", "inspect", "--format", "{{.Id}}",
                                  CONTAINER_IMAGE_ID], capture_output=True, text=True,
                                 timeout=15, check=False)
        if inspect.returncode != 0 or inspect.stdout.strip() != CONTAINER_IMAGE_ID:
            raise Refusal("PINNED_IMAGE_ID_MISMATCH")
        command = docker_run_argv(
            CONTAINER_IMAGE_ID, helper=root / preflight["new_helper"]["path"],
            launcher=root / preflight["launcher"]["path"],
            probe=root / preflight["synthetic_probe_elf"]["path"],
            package=HERE, source_root=source_root, overlay=overlay,
            tls_dir=tls, output=output, name=name)
        rc = command_runner(command, timeout=CONTAINER_TIMEOUT_SECONDS,
                            stdout_path=output / "container.stdout.log",
                            stderr_path=output / "container.stderr.log")
        if rc == 124:
            _run([docker, "rm", "-f", name], timeout=15,
                 stdout_path=output / "container-cleanup.stdout.log",
                 stderr_path=output / "container-cleanup.stderr.log")
            raise Refusal("CONTAINER_TIMEOUT")
        if rc != 0:
            raise Refusal(f"CONTAINER_FAILED:{rc}")
        healthy, _ = read_json(output / "healthy/report.json", 8 * 1024 * 1024)
        fault, _ = read_json(output / "trace-cap/report.json", 8 * 1024 * 1024)
        if (healthy.get("complete") is not True or healthy.get("fault_case") is not None
                or len(healthy.get("sequential_rounds", [])) != 2
                or fault.get("complete") is not False or fault.get("fault_case") != "trace_cap"):
            raise Refusal("FIXTURE_REPORT_CONTRACT")
        receipt.update({"status": "LOCAL_PHASE_B_FIXTURE_SUCCEEDED_NOT_ADMISSION",
                        "container_exit_code": rc,
                        "healthy_report_sha256": sha_file(output / "healthy/report.json"),
                        "fault_report_sha256": sha_file(output / "trace-cap/report.json")})
        return receipt
    except Exception as error:
        receipt.update({"status": "LOCAL_PHASE_B_FIXTURE_FAILED",
                        "error": f"{type(error).__name__}:{error}"})
        raise
    finally:
        key.unlink(missing_ok=True)
        if tls.exists():
            shutil.rmtree(tls)
        receipt["finished_monotonic_ns"] = time.monotonic_ns()
        _write_json(receipt_path, receipt)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-root", type=Path, required=True,
                        help="capture-v10 root; fixed candidate and review refs are beneath it")
    parser.add_argument("--input-review", type=Path, required=True)
    parser.add_argument("--execution-review", type=Path, required=True)
    parser.add_argument("--source-root", required=True,
                        help="capture-root-relative frozen production source tree")
    parser.add_argument("--overlay-root", required=True,
                        help="capture-root-relative pinned Python overlay root")
    parser.add_argument("--output-dir", required=True,
                        help="new empty capture-root-relative evidence directory")
    parser.add_argument("--preflight-only", action="store_true",
                        help="validate approved input set but do not create files or run Docker")
    args = parser.parse_args(argv)
    try:
        if args.preflight_only:
            result = phase_b_driver.validate_reviewed_inputs(
                args.repo_root, phase_b_driver.CANDIDATE, args.input_review)
            print(json.dumps(result, sort_keys=True))
            return 0
        result = execute(args.repo_root, args.input_review, args.execution_review,
                         args.output_dir, args.source_root, args.overlay_root)
        print(json.dumps(result, sort_keys=True))
        return 0
    except (OSError, Refusal, phase_b_driver.Refusal) as error:
        print(json.dumps({"status": "REFUSED", "reason": str(error)}, sort_keys=True))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
