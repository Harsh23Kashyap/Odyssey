"""Run candidate-v3 model contract tests with only a source-package overlay."""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

Q = Path(__file__).resolve().parent
CAP = Q.parents[1]
SOURCE = CAP / "Q/model-confirmation-closure-builder-review-20261111-v1/candidate-v3"
MANIFEST = CAP / "Q/model-confirmation-closure-builder-review-20261111-v1/candidate-manifest-v3.json"
STARTED = Q / "STARTED.json"
RESULT = Q / "result.json"
STDOUT = Q / "tests.stdout.log"
STDERR = Q / "tests.stderr.log"
PINNED_PYTHON = Path("/Users/harshkashyap/.cache/edinburgh-granular-v3/controller-runtime-v1/bin/python")
FILES = (
    "python/model_production_adapter/population.py",
    "python/model_production_adapter/population_assembler.py",
    "python/model_production_adapter/issuer-pins.json",
)


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def record(path: Path, relative: str) -> dict:
    raw = path.read_bytes()
    return {"path": relative, "bytes": len(raw), "sha256": sha(raw)}


def save_new(path: Path, content: str) -> None:
    with path.open("x", encoding="utf-8") as stream:
        stream.write(content)


if Path(sys.executable).resolve() != PINNED_PYTHON.resolve():
    raise RuntimeError("PINNED_CONTROLLER_RUNTIME_REQUIRED:" + sys.executable)
if any(path.exists() for path in (STARTED, RESULT, STDOUT, STDERR)):
    raise RuntimeError("REFUSE_EXISTING_OUTPUT")
manifest = json.loads(MANIFEST.read_text())
expected = {row["path"]: row for row in manifest["changes"]}
if set(expected) != set(FILES):
    raise RuntimeError("CANDIDATE_MANIFEST_PATH_SET_MISMATCH")
candidate_pin_path = SOURCE / "python/model_production_adapter/issuer-pins.json"
candidate_pins = json.loads(candidate_pin_path.read_bytes())
issuer_pin_checks = []
for relative, expected_sha in sorted(candidate_pins.items()):
    pinned_source = CAP / relative
    if pinned_source.is_symlink() or not pinned_source.is_file():
        raise RuntimeError("ISSUER_PIN_SOURCE_NOT_REGULAR:" + relative)
    actual_sha = sha(pinned_source.read_bytes())
    issuer_pin_checks.append({"path": relative, "expected_sha256": expected_sha,
                              "actual_sha256": actual_sha, "match": actual_sha == expected_sha})
    if actual_sha != expected_sha:
        raise RuntimeError("CANDIDATE_ISSUER_PIN_MISMATCH:" + relative)

save_new(STARTED, json.dumps({
    "schema_version": 1,
    "started_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    "scope": "Source-only candidate-v3 model contract tests; no evidence/raw/gate tree, no cloud, no worker or auditor invocation",
}, indent=2) + "\n")

with tempfile.TemporaryDirectory(prefix="model-candidate3-source-only-") as td:
    root = Path(td).resolve()
    overlay = root / "python/model_production_adapter"
    source_package = CAP / "python/model_production_adapter"
    # Bounded source-only copy: excludes bytecode; no campaign evidence or raw data is copied.
    shutil.copytree(source_package, overlay, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    preimages = []
    candidates = []
    for relative in FILES:
        live = CAP / relative
        candidate = SOURCE / relative
        live_raw = live.read_bytes()
        candidate_raw = candidate.read_bytes()
        row = expected[relative]
        if sha(live_raw) != row["installed_sha256"]:
            raise RuntimeError("CURRENT_SOURCE_PREIMAGE_MISMATCH:" + relative)
        if sha(candidate_raw) != row["candidate_sha256"]:
            raise RuntimeError("CANDIDATE_BYTES_MISMATCH:" + relative)
        preimages.append({"path": relative, "bytes": len(live_raw), "sha256": sha(live_raw)})
        candidates.append({"path": str(candidate.relative_to(CAP)), "bytes": len(candidate_raw), "sha256": sha(candidate_raw)})
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(candidate_raw)

    test_source = SOURCE / "tests/test_confirmation_population.py"
    test_target = root / "tests/test_confirmation_population.py"
    test_target.parent.mkdir(parents=True)
    shutil.copyfile(test_source, test_target)

    # Import assertions ensure the tests and the pin reader see candidate-v3 bytes.
    env = {k: v for k, v in os.environ.items() if not k.startswith("AWS_")}
    empty_config = root / "aws-config-empty"
    empty_credentials = root / "aws-credentials-empty"
    empty_config.write_text("")
    empty_credentials.write_text("")
    env.update({
        "PYTHONPATH": str(root / "python"),
        "PYTHONDONTWRITEBYTECODE": "1",
        "AWS_CONFIG_FILE": str(empty_config),
        "AWS_SHARED_CREDENTIALS_FILE": str(empty_credentials),
        "AWS_EC2_METADATA_DISABLED": "true",
        "AWS_ACCESS_KEY_ID": "",
        "AWS_SECRET_ACCESS_KEY": "",
        "AWS_SESSION_TOKEN": "",
    })
    if any(env.get(k) for k in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN")):
        raise RuntimeError("AWS_CREDENTIAL_ENV_NOT_EMPTY")
    probe = r'''import hashlib, importlib, json
from pathlib import Path
import model_production_adapter
base=Path(model_production_adapter.__file__).resolve().parent
assert base == Path(__import__('model_production_adapter.population', fromlist=['x']).__file__).resolve().parent
for name in ('population','population_assembler','native_issuer'):
    mod=importlib.import_module('model_production_adapter.'+name)
    assert Path(mod.__file__).resolve().is_relative_to(base), (name,mod.__file__)
pins=json.loads((base/'issuer-pins.json').read_bytes())
assert pins == json.loads(Path('python/model_production_adapter/issuer-pins.json').read_bytes())
print(json.dumps({'package_origin':str(base),'module_origins':{n:importlib.import_module('model_production_adapter.'+n).__file__ for n in ('population','population_assembler','native_issuer')},'issuer_pins_sha256':hashlib.sha256((base/'issuer-pins.json').read_bytes()).hexdigest(),'issuer_pin_entries':len(pins)}))'''
    origin = subprocess.run([str(PINNED_PYTHON), "-c", probe], cwd=root, env=env,
                            text=True, capture_output=True, timeout=30)
    if origin.returncode:
        raise RuntimeError("CANDIDATE_IMPORT_ORIGIN_ASSERTION_FAILED:" + origin.stderr[-3000:])

    started = datetime.datetime.now(datetime.timezone.utc).isoformat()
    cmd = [str(PINNED_PYTHON), "-m", "unittest", "discover", "-s", "tests",
           "-p", "test_confirmation_population.py", "-v"]
    run = subprocess.run(cmd, cwd=root, env=env, text=True, capture_output=True, timeout=180)
    save_new(STDOUT, run.stdout)
    save_new(STDERR, run.stderr)
    result = {
        "schema_version": 1,
        "campaign_id": "lambda-granular-v3-capture-r10",
        "status": "CANDIDATE_CONTRACT_TESTS_PASS" if run.returncode == 0 else "CANDIDATE_CONTRACT_TESTS_FAIL",
        "started_utc": started,
        "finished_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "argv": cmd,
        "working_directory": "temporary_source_only_root",
        "overlay_root_ephemeral": True,
        "source_preimages": preimages,
        "candidate_files": candidates,
        "candidate_issuer_pin_checks": issuer_pin_checks,
        "runner_script": record(Path(__file__).resolve(), str(Path(__file__).resolve().relative_to(CAP))),
        "test_source": record(test_source, str(test_source.relative_to(CAP))),
        "import_origin_probe_stdout": origin.stdout.strip(),
        "import_origin_probe_exit_code": origin.returncode,
        "test_exit_code": run.returncode,
        "test_output_refs": {
            "stdout": {"path": str(STDOUT.relative_to(CAP)), "bytes": len(run.stdout.encode()), "sha256": sha(run.stdout.encode())},
            "stderr": {"path": str(STDERR.relative_to(CAP)), "bytes": len(run.stderr.encode()), "sha256": sha(run.stderr.encode())},
        },
        "test_scope": "The complete candidate-v3 synthetic test_confirmation_population.py module; no discovery fitting, native evidence issuer, worker, auditor, gate, or campaign action invoked.",
        "aws_safety": {"config_file_empty": True, "credentials_file_empty": True, "credential_environment_empty": True,
                       "ec2_metadata_disabled": True, "cloud_calls": 0},
        "evidence_tree_copied": False,
        "live_source_changed": False,
        "reserve_access": False,
        "limitations": [
            "This source-only synthetic contract suite is not full installed verify-local or full prefreeze validation.",
            "No realistic native issuer fixture exists in candidate review; do not infer native issuer integration or source closure from these tests.",
            "Run the installed verify-local command after the live capture settles and the pending-call guard is clear, before fitting or freezing any model.",
        ],
    }
    save_new(RESULT, json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(json.dumps({"status": result["status"], "test_exit_code": run.returncode,
                      "output": str(RESULT), "test_stdout": origin.stdout.strip()}))
    if run.returncode:
        sys.exit(run.returncode)
