"""Run one isolated actual-bootstrap trace-cap scenario on a hosted Linux runner."""

import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import time

from stage_runtime import CAPTURE, HERE, PARENT, derive_request, derive_runtime

AUDIT = PARENT.parent
DOWNLOAD = AUDIT / "current-bootstrap-hosted-launch-v1"
PRESSURE = AUDIT / "current-native-pressure-qualification-v2"
COMPONENTS = HERE.parent / "telemetry-linux-components-hosted-20261111-v1"
sys.path[:0] = [str(PARENT), str(DOWNLOAD)]

import download_inputs
import execute_fixture
import stage_runtime_inputs

MAX_RESULTS = 64 * 1024**2


def verify_inputs():
    bindings = json.loads((HERE / "source-pins.json").read_text())
    for row in bindings["files"]:
        path = CAPTURE / row["path"]
        if path.stat().st_size != row["bytes"] or execute_fixture.sha(path) != row["sha256"]:
            raise ValueError("hosted fixture source changed: " + row["path"])
    build = json.loads((COMPONENTS / "active-build-manifest.json").read_text())
    candidate = json.loads((PARENT / "candidate-inputs-v1.json").read_text())
    roles = {row["role"]: row["sha256"] for row in candidate["native_roles"]}
    if (roles != {"bootstrap": build["bootstrap_sha256"],
                  "telemetry-extension": build["extension_sha256"],
                  "telemetry-limit-launcher": build["launcher_sha256"]}
            or candidate["packages"]["worker.zip"]["sha256"] != build["package_sha256"]
            or candidate["packages"]["telemetry-layer.zip"]["sha256"] != build["telemetry_layer_sha256"]):
        raise ValueError("native input packages differ from the active build")
    return build, candidate


def stage_fixture(root, result, build, candidate):
    stage = root / "stage"
    download_inputs.download(stage, HERE / "download-inputs.json")
    runtime = root / "runtime"
    _, binaries = stage_runtime_inputs._stage_packages(stage, runtime, candidate)
    overlay = runtime / "overlay"
    stage_runtime_inputs.extract_overlay_tar(
        stage / "incoming/overlay.tar.gz", overlay,
        CAPTURE / stage_runtime_inputs.OVERLAY_MANIFEST_REL,
    )
    fixture = runtime / "fixture"
    inputs = fixture / "input"
    inputs.mkdir(parents=True)
    for name in ("bootstrap", "telemetry-extension", "telemetry-limit-launcher"):
        shutil.copy2(binaries / name, inputs / name)
    os.link(stage / "incoming/sf1-lineitem.parquet", inputs / "lineitem.parquet")
    (fixture / "full_bootstrap_container.py").write_text(derive_runtime())
    shutil.copyfile(HERE / "pressure_window.py", fixture / "pressure_window.py")
    shutil.copyfile(PRESSURE / "pressure_fixture.py", fixture / "pressure_fixture.py")
    sources = runtime / "bundle/source/python"
    sources.mkdir(parents=True)
    for name in ("exporter_memory_fixture.py", "telemetry_memory_fixture.py", "helper_capture.py", "actions.py"):
        shutil.copyfile(CAPTURE / "python" / name, sources / name)
    plan = {
        "schema_version": 1,
        "scope": "HOST_ONLY_ACTUAL_BOOTSTRAP_TRACE_CAP",
        "request": derive_request(),
        "request_id": "fixture-actual-bootstrap-trace-cap-request-v1",
        "source_freeze_sha256": build["source_freeze_sha256"],
        "build_manifest_sha256": execute_fixture.sha(COMPONENTS / "active-build-manifest.json"),
    }
    execute_fixture.save(fixture / "fixture-plan.json", plan)
    shutil.copyfile(fixture / "fixture-plan.json", result / "fixture-plan.json")
    shutil.copyfile(stage / "download-proof.json", result / "download-proof.json")
    return stage, runtime, overlay, fixture


def run(root):
    if (platform.system(), platform.machine(), os.getenv("GITHUB_ACTIONS"), os.getenv("GITHUB_REF")) != (
            "Linux", "x86_64", "true", "refs/heads/codex/lambda-granular-v3-r10"):
        raise RuntimeError("expected the hosted Linux qualification branch")
    result = root / "result"
    result.mkdir(parents=True)
    state = {"status": "STARTED", "lambda_invoked": False, "campaign_admission": False,
             "github_run_id": os.environ["GITHUB_RUN_ID"], "github_sha": os.environ["GITHUB_SHA"]}
    name = "edinburgh-bootstrap-pressure-" + state["github_run_id"]
    key_path = root / "runtime/tls/key.pem"
    container_started = False
    try:
        build, candidate = verify_inputs()
        stage, runtime, overlay, fixture = stage_fixture(root, result, build, candidate)
        scratch = runtime / "scratch"
        tls = runtime / "tls"
        scratch.mkdir()
        tls.mkdir()
        scratch.chmod(0o777)
        result.chmod(0o777)
        execute_fixture.checked([
            "openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
            "-subj", "/CN=127.0.0.1",
            "-addext", "subjectAltName=IP:127.0.0.1,DNS:localhost",
            "-addext", "basicConstraints=critical,CA:FALSE",
            "-addext", "extendedKeyUsage=serverAuth",
            "-keyout", str(key_path), "-out", str(tls / "cert.pem"),
        ], result, "tls-generation", 30)
        (tls / "cert.pem").chmod(0o644)
        subprocess.run(["sudo", "-n", "chown", "65534:65534", str(key_path)], check=True)
        execute_fixture.checked(["docker", "load", "--input", str(stage / "incoming/image.tar")],
                                result, "image-load", 120)
        image = candidate["fixture"]["docker_image_id"]
        observed = subprocess.check_output(
            ["docker", "image", "inspect", "--format", "{{.Id}} {{.Architecture}} {{.Os}}", image],
            text=True, timeout=30,
        ).strip()
        if observed != image + " amd64 linux":
            raise ValueError("pinned container image identity mismatch")
        argv = execute_fixture.command(image, runtime / "bundle", overlay, fixture, scratch, result, tls, name)
        execute_fixture.save(result / "container-command.json", {"argv": argv, "real_aws_credentials_passed": False})
        container_started = True
        with (result / "container.stdout.log").open("wb") as out, (result / "container.stderr.log").open("wb") as err:
            process = subprocess.Popen(argv, stdout=out, stderr=err)
            deadline = time.monotonic() + 360
            while process.poll() is None:
                if time.monotonic() >= deadline or execute_fixture.size(result) > MAX_RESULTS:
                    subprocess.run(["docker", "rm", "--force", name], capture_output=True, timeout=30)
                    process.wait(timeout=15)
                    raise RuntimeError("bounded fixture deadline or result size exceeded")
                time.sleep(0.25)
        state["container_exit_code"] = process.returncode
        observed = json.loads((result / "fixture-status.json").read_text())
        if process.returncode or observed.get("status") != "SUCCEEDED":
            raise ValueError("actual bootstrap trace-cap fixture failed")
        if (not observed.get("pressure_window", {}).get("samples")
                or observed.get("helper_receipt", {}).get("trace_complete") is not False):
            raise ValueError("held PUT or incomplete-trace proof missing")
        state["status"] = "ACTUAL_BOOTSTRAP_TRACE_CAP_PRESSURE_VERIFIED"
    except Exception as error:
        state.update(status="FAILED_RETAINED", error_type=type(error).__name__, error=str(error)[:2048])
        raise
    finally:
        if container_started:
            subprocess.run(["docker", "rm", "--force", name], capture_output=True, timeout=30)
        private_key = None
        if key_path.is_file():
            private_key = subprocess.check_output(["sudo", "-n", "cat", str(key_path)], timeout=10)
            key_path.unlink()
        scan = execute_fixture.scan_private_material(result, root / "quarantined", private_key)
        execute_fixture.save(result / "private-material-scan.json", scan)
        state["result_upload_allowed"] = not scan["found"] and execute_fixture.size(result) <= MAX_RESULTS
        execute_fixture.save(result / "execution.json", state)


if __name__ == "__main__":
    run(Path(os.environ["RUNNER_TEMP"]) / "edinburgh-bootstrap-pressure")
