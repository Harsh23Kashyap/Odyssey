"""Archive the bounded hosted fixture result using a one-object write URL."""

import hashlib
import json
import os
from pathlib import Path
import subprocess
import tarfile

root = Path(os.environ["RUNNER_TEMP"]) / "edinburgh-bootstrap-pressure"
result = root / "result"
execution = json.loads((result / "execution.json").read_text())
if execution.get("result_upload_allowed") is not True:
    raise ValueError("fixture output did not pass the size and private-material checks")

archive = root / "result.tar.gz"
files = sorted(result.rglob("*"))
if any(path.is_symlink() or not (path.is_file() or path.is_dir()) for path in files):
    raise ValueError("unexpected fixture result entry")
if sum(path.stat().st_size for path in files if path.is_file()) > 64 * 1024**2:
    raise ValueError("fixture result exceeds 64 MiB")
with tarfile.open(archive, "x:gz") as bundle:
    for path in files:
        if path.is_file():
            bundle.add(path, arcname=path.relative_to(result), recursive=False)

url = os.environ["BOOTSTRAP_PRESSURE_RESULT_WRITE"]
if not url.startswith("https://") or any(char in url for char in ('"', "\n", "\r")):
    raise ValueError("invalid scoped result URL")
response = subprocess.run(
    ["curl", "--config", "-", "--fail", "--silent", "--show-error", "--max-time", "120",
     "--proto", "=https", "--header", "Content-Type: application/gzip",
     "--header", "If-None-Match: *", "--upload-file", str(archive)],
    input=('url = "' + url + '"\n').encode(), capture_output=True, timeout=125,
)
if response.returncode:
    raise RuntimeError("conditional fixture result upload failed")
with archive.open("rb") as stream:
    digest = hashlib.file_digest(stream, "sha256").hexdigest()
print(json.dumps({
    "schema": "actual-bootstrap-pressure-upload-v1",
    "run_id": os.environ["GITHUB_RUN_ID"],
    "bytes": archive.stat().st_size,
    "sha256": digest,
    "execution_status": execution["status"],
}))
