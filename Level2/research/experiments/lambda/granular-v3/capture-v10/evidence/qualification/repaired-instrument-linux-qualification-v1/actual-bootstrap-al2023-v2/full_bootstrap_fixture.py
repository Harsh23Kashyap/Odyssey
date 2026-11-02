#!/usr/bin/env python3
"""Host-only actual-bootstrap fixture planner and bounded mock-route checks.

This fixture is intentionally separate from remote_trace_protocol_fixture.py:
it prepares a canonical controller request for the frozen worker executable,
and its mock S3 input route streams the real SF1 lineitem file from disk.
The --self-test mode exercises only local HTTP handlers; it never starts Docker
or a worker. The large worker execution requires the explicit --execute flag.
"""
from __future__ import annotations

import argparse
import hashlib
from http.server import BaseHTTPRequestHandler
import importlib.util
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import threading
import time
from urllib.parse import unquote, urlsplit
import zipfile

FIXTURE_ROOT = Path(__file__).resolve().parent
REPO_ROOT = FIXTURE_ROOT.parents[3]
INPUT_KEY = "inputs/378aa63a88b12a968e2ac336cd841928a449cc3e3bb9e2b8c53966417c3b296b/sf1/lineitem.parquet"
EXPECTED_INPUT_SHA256 = "fb17456ab8b1da1c2c6563f72b7253fac9aa9a5de226bd79b41a2c5fe782c151"
EXPECTED_INPUT_BYTES = 231669547
CAMPAIGN_ID = "lambda-granular-v3-capture-r10"
SOURCE_FREEZE_SHA256 = "0f600b9cf95860030e78cbe7e6185b48375ae82c8960982322393a0e19f6c039"
WORKER_ZIP_SHA256 = "20a7d986c6f94d6704402bd7a7e91727300aa224d523934917f3137cac5c6b8c"
LAYER_ZIP_SHA256 = "f9058d855509641c22fe3e85373b807c0f6520cc7addd6ef2ffe5f903b42bac8"
BOOTSTRAP_SHA256 = "6d958f2a5d10b19ae850653b6e1381c52d714dfeadbddd5b3ac63d20a71f4bc3"
EXTENSION_SHA256 = "8fbd1ad2b3e62b2ce728d6b416e423027529eacc7b89f10786154b59305bd1e9"
LAUNCHER_SHA256 = "171b69ce291245c2585ee45546f4e2e77bdbced1dd27a58ad0c16190d269989b"
IMAGE = "public.ecr.aws/lambda/provided@sha256:612c98f126c2a95e77a016d56fed50a83055e11d636132ee6ebdd461f01b9617"
MAX_S3_PUT_BYTES = 16 * 1024 * 1024
STREAM_BYTES = 64 * 1024


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def md5_file(path: Path) -> str:
    h = hashlib.md5()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(64 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def identity(path: Path) -> dict:
    return {"bytes": path.stat().st_size, "sha256": sha256_file(path)}


def controller_module():
    sys.path.insert(0, str(REPO_ROOT / "python"))
    path = REPO_ROOT / "python/controller.py"
    spec = importlib.util.spec_from_file_location("frozen_controller", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("cannot load frozen controller")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def campaign_module():
    sys.path.insert(0, str(REPO_ROOT / "python"))
    path = REPO_ROOT / "python/campaign.py"
    spec = importlib.util.spec_from_file_location("frozen_campaign", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("cannot load frozen campaign module")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def make_plan():
    controller = controller_module()
    config = campaign_module().configuration(REPO_ROOT)
    if config.get("campaign_id") != CAMPAIGN_ID:
        raise ValueError("current campaign identity differs from reviewed fixture")
    stress_cells = controller.cells(config, "stress")
    cell = next(c for c in stress_cells if c["cell_id"] == "Q6-sf1-m1769-n2")
    request = controller.build_request(REPO_ROOT, config, "stress", cell,
                                       "fixture-full-bootstrap-q6-sf1-v1-001")
    if request["mode"] != "capture_only" or request["spec"]["query"] != "Q6":
        raise ValueError("canonical request did not resolve to Q6 capture_only")
    if len(request["inputs"]) != 1 or request["inputs"][0]["key"] != INPUT_KEY:
        raise ValueError("canonical Q6 request does not resolve to approved SF1 lineitem key")
    if request["inputs"][0]["sha256"] != EXPECTED_INPUT_SHA256:
        raise ValueError("canonical request input identity differs from verified local input")
    return config, request


def copy_verified_inputs():
    destination = FIXTURE_ROOT / "input"
    destination.mkdir(parents=True, exist_ok=True)
    source = Path("/Users/harshkashyap/data/tpch-sf1/lineitem.parquet")
    reference = REPO_ROOT / "evidence/references/Q6-SF1.json"
    lineitem = destination / "lineitem.parquet"
    ref_copy = destination / "Q6-SF1.json"
    prior_receipt_path = FIXTURE_ROOT / "input-copy-receipt.json"
    prior = json.loads(prior_receipt_path.read_text()) if prior_receipt_path.is_file() else {}
    if source.is_file():
        shutil.copyfile(source, lineitem)
    elif not lineitem.is_file():
        raise FileNotFoundError("verified local lineitem copy is absent and source archive is unavailable")
    if reference.is_file():
        shutil.copyfile(reference, ref_copy)
    elif not ref_copy.is_file():
        raise FileNotFoundError("verified Q6 reference copy is absent")
    if identity(lineitem) != {"bytes": EXPECTED_INPUT_BYTES, "sha256": EXPECTED_INPUT_SHA256}:
        raise ValueError("copied input differs from pinned local data identity")
    manifest = json.loads((REPO_ROOT / "config/dataset-manifest.json").read_text())
    row = next(r for r in manifest["files"] if int(r["scale_factor"]) == 1 and r["table"] == "lineitem")
    if row["sha256"] != EXPECTED_INPUT_SHA256 or row["size_bytes"] != EXPECTED_INPUT_BYTES:
        raise ValueError("pinned input does not match current dataset manifest")
    source_identity = identity(source) if source.is_file() else prior.get("source_lineitem_identity")
    reference_identity = identity(reference) if reference.is_file() else prior.get("reference_identity")
    if source_identity != {"bytes": EXPECTED_INPUT_BYTES, "sha256": EXPECTED_INPUT_SHA256}:
        raise ValueError("source provenance does not match frozen SF1 input")
    if reference_identity != identity(ref_copy):
        raise ValueError("reference source/copy identity mismatch")
    receipt = {"schema_version": 1, "scope": "HOST_ONLY_ACTUAL_BOOTSTRAP_INPUT_COPY",
               "qualification_state": "NOT_RUN", "source_lineitem_path": str(source),
               "source_lineitem_identity": source_identity, "copied_lineitem_path": "input/lineitem.parquet",
               "copied_lineitem_identity": identity(lineitem),
               "dataset_manifest_identity": identity(REPO_ROOT / "config/dataset-manifest.json"),
               "manifest_row": row, "reference_source_path": str(reference),
               "reference_copy_path": "input/Q6-SF1.json", "reference_identity": identity(ref_copy),
               "network_access_used": False}
    (FIXTURE_ROOT / "input-copy-receipt.json").write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n")
    return receipt


def extract_canonical_packages():
    artifact_dir = REPO_ROOT / "evidence/build/artifacts" / SOURCE_FREEZE_SHA256
    worker_zip = artifact_dir / "worker.zip"
    layer_zip = artifact_dir / "telemetry-layer.zip"
    build_manifest_path = REPO_ROOT / "evidence/build/manifest.json"
    build_manifest = json.loads(build_manifest_path.read_text())
    if (build_manifest.get("source_freeze_sha256") != SOURCE_FREEZE_SHA256
            or build_manifest.get("package_sha256") != WORKER_ZIP_SHA256
            or build_manifest.get("telemetry_layer_sha256") != LAYER_ZIP_SHA256
            or build_manifest.get("bootstrap_sha256") != BOOTSTRAP_SHA256
            or build_manifest.get("extension_sha256") != EXTENSION_SHA256
            or build_manifest.get("launcher_sha256") != LAUNCHER_SHA256):
        raise ValueError("active build manifest does not match current canonical source/package/binary identity")
    if sha256_file(worker_zip) != WORKER_ZIP_SHA256 or sha256_file(layer_zip) != LAYER_ZIP_SHA256:
        raise ValueError("canonical package SHA differs from current canonical build identity")
    output = FIXTURE_ROOT / "input"
    with zipfile.ZipFile(worker_zip) as archive:
        if archive.namelist() != ["bootstrap"]:
            raise ValueError("unexpected worker package members")
        (output / "bootstrap").write_bytes(archive.read("bootstrap"))
    with zipfile.ZipFile(layer_zip) as archive:
        expected = {"extensions/granular-telemetry", "granular-telemetry/telemetry-extension",
                    "granular-telemetry/musl-COPYRIGHT.txt"}
        if set(archive.namelist()) != expected:
            raise ValueError("unexpected telemetry layer package members")
        (output / "telemetry-limit-launcher").write_bytes(archive.read("extensions/granular-telemetry"))
        (output / "telemetry-extension").write_bytes(archive.read("granular-telemetry/telemetry-extension"))
        (output / "musl-COPYRIGHT.txt").write_bytes(archive.read("granular-telemetry/musl-COPYRIGHT.txt"))
    for name in ("bootstrap", "telemetry-limit-launcher", "telemetry-extension"):
        (output / name).chmod(0o755)
    identities = {name: identity(output / name) for name in
                  ("bootstrap", "telemetry-limit-launcher", "telemetry-extension", "musl-COPYRIGHT.txt")}
    expected = {"bootstrap": BOOTSTRAP_SHA256, "telemetry-limit-launcher": LAUNCHER_SHA256,
                "telemetry-extension": EXTENSION_SHA256}
    for name, digest in expected.items():
        if identities[name]["sha256"] != digest:
            raise ValueError(f"canonical extracted binary identity mismatch: {name}")
    return {"source_freeze_sha256": SOURCE_FREEZE_SHA256,
            "build_manifest_identity": identity(build_manifest_path),
            "worker_zip": identity(worker_zip), "telemetry_layer_zip": identity(layer_zip),
            "extracted_members": identities}


class RuntimeApiState:
    def __init__(self, request: dict, request_id: str):
        self.request = request
        self.request_id = request_id
        self.invoked = threading.Event()
        self.response = threading.Event()
        self.response_body = None
        self.response_path = None
        self.lock = threading.Lock()
        self.polls = 0


def runtime_api_handler(state: RuntimeApiState):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *_args):
            return

        def _send(self, status, body=b"", headers=()):
            self.send_response(status)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Connection", "close")
            for key, value in headers:
                self.send_header(key, value)
            self.end_headers()
            if body:
                self.wfile.write(body)
            self.close_connection = True

        def do_GET(self):
            if self.path != "/2018-06-01/runtime/invocation/next":
                self._send(404, b"unknown fixture route")
                return
            with state.lock:
                state.polls += 1
                first = state.polls == 1
            if not first:
                state.response.wait(90)
                self._send(500, b"fixture complete")
                return
            raw = json.dumps(state.request, separators=(",", ":")).encode()
            state.invoked.set()
            self._send(200, raw, (("Content-Type", "application/json"),
                                  ("Lambda-Runtime-Aws-Request-Id", state.request_id),
                                  ("Lambda-Runtime-Deadline-Ms", str(int(time.time() * 1000) + 240_000))))

        def do_POST(self):
            prefix = f"/2018-06-01/runtime/invocation/{state.request_id}/"
            if not self.path.startswith(prefix) or self.path[len(prefix):] not in ("response", "error"):
                self._send(404, b"unknown invocation route")
                return
            length = int(self.headers.get("Content-Length", "-1"))
            if length < 0 or length > 8 * 1024 * 1024:
                self._send(413)
                return
            body = self.rfile.read(length)
            if len(body) != length:
                self._send(400)
                return
            state.response_body = body
            state.response_path = self.path
            state.response.set()
            self._send(202)
    return Handler


def make_large_input_s3_handler(base_handler, lineitem_path: Path, bucket: str, key: str, events: list,
                                expected_bytes: int = EXPECTED_INPUT_BYTES,
                                expected_sha256: str = EXPECTED_INPUT_SHA256):
    """Override only GET: one canonical input, streamed in fixed 64 KiB blocks."""
    class Handler(base_handler):
        def do_GET(self):
            path = unquote(urlsplit(self.path).path).lstrip("/")
            request_bucket, request_key = (path.split("/", 1) if "/" in path else ("", ""))
            if request_bucket != bucket or request_key != key:
                events.append({"method": "GET", "bucket": request_bucket, "key": request_key,
                               "status": 403, "reason": "input_allowlist_denied"})
                self.send_response(403)
                self.send_header("Content-Length", "0")
                self.send_header("Connection", "close")
                self.end_headers()
                self.close_connection = True
                return
            size = lineitem_path.stat().st_size
            digest = sha256_file(lineitem_path)
            if size != expected_bytes or digest != expected_sha256:
                self.send_response(500)
                self.send_header("Content-Length", "0")
                self.end_headers()
                self.close_connection = True
                return
            self.send_response(200)
            self.send_header("Content-Length", str(size))
            self.send_header("ETag", '"' + md5_file(lineitem_path) + '"')
            self.send_header("x-amz-meta-sha256", digest)
            self.send_header("x-amz-version-id", "fixture-sf1-lineitem-v1")
            self.send_header("Connection", "close")
            self.end_headers()
            streamed = 0
            with lineitem_path.open("rb") as source:
                while True:
                    block = source.read(STREAM_BYTES)
                    if not block:
                        break
                    self.wfile.write(block)
                    streamed += len(block)
            events.append({"method": "GET", "bucket": bucket, "key": key, "status": 200,
                           "bytes": streamed, "sha256": digest, "stream_chunk_bytes": STREAM_BYTES})
            self.close_connection = True

        def do_PUT(self):
            raw = self.headers.get("Content-Length")
            if raw is None or not 0 <= int(raw) <= MAX_S3_PUT_BYTES:
                self.send_response(413)
                self.send_header("Content-Length", "0")
                self.end_headers()
                self.close_connection = True
                return
            super().do_PUT()
    return Handler


def self_test():
    """Small deterministic route tests; does not launch worker/container."""
    import tempfile
    from http.server import ThreadingHTTPServer
    from urllib.request import Request, urlopen
    sys.path.insert(0, str(REPO_ROOT / "python"))
    with tempfile.TemporaryDirectory() as temp:
        file = Path(temp) / "lineitem"
        file.write_bytes(b"small-route-test")
        class TestBase(BaseHTTPRequestHandler):
            def log_message(self, *_args): pass
        s3_events = []
        s3_handler = make_large_input_s3_handler(TestBase, file, "bucket", "inputs/allowed", s3_events,
                                                  file.stat().st_size, sha256_file(file))
        server = ThreadingHTTPServer(("127.0.0.1", 0), s3_handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
        try:
            with urlopen(f"http://127.0.0.1:{server.server_port}/bucket/inputs/allowed") as response:
                assert response.read() == b"small-route-test"
            assert s3_events[-1]["stream_chunk_bytes"] == STREAM_BYTES
            try:
                urlopen(f"http://127.0.0.1:{server.server_port}/bucket/inputs/denied")
                raise AssertionError("unexpected input key was accepted")
            except Exception as error:
                if isinstance(error, AssertionError):
                    raise
                assert getattr(error, "code", None) == 403
        finally:
            server.shutdown(); server.server_close(); thread.join(timeout=2)

    state = RuntimeApiState({"mode": "capture_only", "fixture": True}, "fixture-request")
    server = ThreadingHTTPServer(("127.0.0.1", 0), runtime_api_handler(state))
    thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
    try:
        with urlopen(f"http://127.0.0.1:{server.server_port}/2018-06-01/runtime/invocation/next") as response:
            assert json.loads(response.read()) == state.request
            assert response.headers["Lambda-Runtime-Aws-Request-Id"] == "fixture-request"
        request = Request(f"http://127.0.0.1:{server.server_port}/2018-06-01/runtime/invocation/fixture-request/response",
                          data=b'{"ok":true}', method="POST", headers={"Content-Type": "application/json"})
        with urlopen(request) as response:
            assert response.status == 202
        assert state.response_body == b'{"ok":true}'
    finally:
        server.shutdown(); server.server_close(); thread.join(timeout=2)
    return {"mock_route_tests": 4, "large_input_stream_chunk_bytes": STREAM_BYTES,
            "unauthorized_get": "403", "worker_or_container_started": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true", help="test only mock routes; no worker/container")
    parser.add_argument("--execute", action="store_true", help="run the full bootstrap container (review gate required)")
    parser.add_argument("--scratch", type=Path, help="pre-existing isolated guest disk-backed scratch directory")
    args = parser.parse_args()
    if args.execute:
        raise SystemExit("AL2023 adapter execution must use al2023_guest_runner.py inside the pinned VM")
        if os.environ.get("FULL_BOOTSTRAP_FIXTURE_REVIEWED") != "1":
            raise SystemExit("execution requires explicit FULL_BOOTSTRAP_FIXTURE_REVIEWED=1 after review")
        if not args.scratch:
            parser.error("--execute requires --scratch")
        scratch = args.scratch.resolve(strict=True)
        if not scratch.is_dir() or scratch.is_symlink():
            parser.error("scratch must be a pre-existing real directory")
        if any(scratch.iterdir()):
            parser.error("scratch must be a new empty fixture-specific directory")
        statvfs = os.statvfs(scratch)
        free_bytes = statvfs.f_bavail * statvfs.f_frsize
        if free_bytes < 2 * 1024 ** 3:
            parser.error("scratch needs at least 2 GiB free on the isolated guest disk")
        if not Path("/proc/mounts").is_file():
            parser.error("execution requires Linux guest mount metadata")
        mounts = []
        for line in Path("/proc/mounts").read_text().splitlines():
            fields = line.split()
            if len(fields) >= 3:
                mountpoint = fields[1].replace("\\040", " ")
                try: scratch.relative_to(mountpoint)
                except ValueError: continue
                mounts.append((len(mountpoint), fields[2], mountpoint))
        if not mounts or max(mounts)[1] != "ext4":
            parser.error("scratch must reside on the isolated guest ext4 filesystem")
        if shutil.which("docker") is None:
            parser.error("Docker is required")
    if args.self_test:
        print(json.dumps(self_test(), indent=2))
        return 0
    config, request = make_plan()
    inputs = copy_verified_inputs()
    packages = extract_canonical_packages()
    plan = {"schema_version": 1, "scope": "HOST_ONLY_ACTUAL_BOOTSTRAP_FIXTURE",
            "qualification_state": "PREPARED_NOT_EXECUTED", "execution_status": "NOT_RUN",
            "container_image": IMAGE, "network": "none", "container_memory_bytes": 768 * 1024 * 1024,
            "memory_is_lambda_prediction": False, "worker_fixed_heap_bytes": 16 * 1024 * 1024,
            "helper_address_space_limit_bytes": 40 * 1024 * 1024,
            "scratch": "disk-backed isolated guest ext4, at least 2 GiB free; not tmpfs",
            "synthetic_environment": {"AWS_REGION": "us-west-1", "AWS_EC2_METADATA_DISABLED": "true",
                                      "AWS_ACCESS_KEY_ID": "fixture-access-key",
                                      "AWS_SECRET_ACCESS_KEY": "fixture-secret-key",
                                      "AWS_CONFIG_FILE": "/dev/null",
                                      "AWS_SHARED_CREDENTIALS_FILE": "/dev/null",
                                      "AWS_ENDPOINT_URL_S3": "https://127.0.0.1:<fixture-port>",
                                      "SSL_CERT_FILE": "/tmp/full-bootstrap-fixture/cert.pem",
                                      "HTTP_PROXY": None, "HTTPS_PROXY": None, "ALL_PROXY": None},
            "request": request, "request_id": "fixture-full-bootstrap-request-v1-001",
            "config_identity": config["_config_sha256"], "dataset_identity": config["_data_sha256"],
            "source_freeze_sha256": packages["source_freeze_sha256"],
            "build_manifest_identity": packages["build_manifest_identity"],
            "input_copy": inputs, "packages": packages,
            "expected_runtime_flow": ["runtime invocation response", "matching telemetry runtimeDone",
                                      "helper receipt settlement", "extension SHUTDOWN"],
            "external_effects": "none; local mocks only; no campaign ledger writes"}
    path = FIXTURE_ROOT / "fixture-plan.json"
    path.write_text(json.dumps(plan, indent=2, sort_keys=True) + "\n")
    if args.execute:
        runs = FIXTURE_ROOT / "runs"
        runs.mkdir(exist_ok=True)
        run_dir = runs / "run-001"
        if run_dir.exists():
            parser.error("runs/run-001 already exists; preserve prior evidence and choose a new fixture version")
        run_dir.mkdir()
        output = run_dir / "output"
        output.mkdir()
        input_dir = FIXTURE_ROOT / "input"
        permission_receipt = {}
        for name, expected_sha in (("bootstrap", BOOTSTRAP_SHA256),
                                   ("telemetry-limit-launcher", LAUNCHER_SHA256),
                                   ("telemetry-extension", EXTENSION_SHA256)):
            binary = input_dir / name
            if sha256_file(binary) != expected_sha:
                parser.error(f"guest input binary changed after package extraction: {name}")
            binary.chmod(0o755)
            permission_receipt[name] = {**identity(binary), "mode": oct(binary.stat().st_mode & 0o777)}
        container_name = "repaired-instrument-linux-qualification-v1-" + __import__("uuid").uuid4().hex[:12]
        command = ["docker", "run", "--name", container_name, "--rm", "--pull=never",
                   "--platform=linux/amd64", "--network=none", "--read-only",
                   "--memory=768m", "--memory-swap=768m", "--cpus=2", "--pids-limit=96",
                   "--cap-drop=ALL", "--security-opt=no-new-privileges",
                   "--add-host=sandbox.localdomain:127.0.0.1", "--user", f"{os.getuid()}:{os.getgid()}",
                   "--env", "PYTHONDONTWRITEBYTECODE=1", "--env", "TMPDIR=/tmp",
                   "--mount", f"type=bind,src={REPO_ROOT},dst=/sources,readonly",
                   "--mount", f"type=bind,src={FIXTURE_ROOT},dst=/fixture,readonly",
                   "--mount", f"type=bind,src={input_dir},dst=/input,readonly",
                   "--mount", f"type=bind,src={scratch},dst=/tmp",
                   "--mount", f"type=bind,src={output},dst=/output",
                   "--mount", f"type=bind,src={input_dir / 'telemetry-extension'},dst=/opt/granular-telemetry/telemetry-extension,readonly",
                   IMAGE, "python3", "/fixture/full_bootstrap_container.py",
                   "--plan", "/fixture/fixture-plan.json", "--input", "/input/lineitem.parquet",
                   "--output", "/output"]
        command_receipt = {"schema_version": 1, "status": "STARTING",
                           "scope": "HOST_ONLY_ACTUAL_BOOTSTRAP", "command": command,
                           "container_memory_bytes": 768 * 1024 * 1024,
                           "scratch_free_bytes_before": free_bytes, "scratch_path": str(scratch),
                           "verified_executable_inputs": permission_receipt,
                           "container_image": IMAGE, "network": "none", "used_real_aws_credentials": False}
        (run_dir / "runtime-receipt.json").write_text(json.dumps(command_receipt, indent=2) + "\n")
        timeout_cleanup = {"required": False, "attempted": False}
        with (run_dir / "stdout.log").open("wb") as stdout, (run_dir / "stderr.log").open("wb") as stderr:
            process = subprocess.Popen(command, stdout=stdout, stderr=stderr)
            try:
                exit_code = process.wait(timeout=600)
            except subprocess.TimeoutExpired:
                timeout_cleanup.update({"required": True, "attempted": True})
                try:
                    killed = subprocess.run(["docker", "rm", "--force", container_name],
                                            capture_output=True, text=True, timeout=15, check=False)
                    timeout_cleanup.update({"docker_rm_exit_code": killed.returncode,
                                            "docker_rm_stdout": killed.stdout[-512:],
                                            "docker_rm_stderr": killed.stderr[-512:]})
                except Exception as cleanup_error:
                    timeout_cleanup.update({"cleanup_error_type": type(cleanup_error).__name__,
                                            "cleanup_error": str(cleanup_error)[:512]})
                try:
                    process.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)
                exit_code = 124
        completed = subprocess.CompletedProcess(command, exit_code)
        command_receipt["exit_code"] = completed.returncode
        command_receipt["status"] = "TIMED_OUT_CONTAINER_CLEANUP_ATTEMPTED" if timeout_cleanup["required"] else ("SUCCEEDED" if completed.returncode == 0 else "FAILED")
        command_receipt["timeout_cleanup"] = timeout_cleanup
        command_receipt["stdout_sha256"] = sha256_file(run_dir / "stdout.log")
        command_receipt["stderr_sha256"] = sha256_file(run_dir / "stderr.log")
        (run_dir / "runtime-receipt.json").write_text(json.dumps(command_receipt, indent=2) + "\n")
        if completed.returncode:
            raise SystemExit(f"container fixture failed; see {run_dir}")
        print(json.dumps({"status": command_receipt["status"], "run_dir": str(run_dir)}, indent=2))
        return 0
    print(json.dumps({"plan": str(path), "request_cell": request["cell_id"],
                      "input_sha256": inputs["copied_lineitem_identity"]["sha256"],
                      "worker_zip_sha256": packages["worker_zip"]["sha256"],
                      "layer_zip_sha256": packages["telemetry_layer_zip"]["sha256"],
                      "execution_status": "NOT_RUN"}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
