#!/bin/bash
set -Eeuo pipefail
umask 077

# Run only inside the existing sealed x86_64 qualification VM after root review.
# All inputs must already be staged locally; Docker is forced offline.
ROOT=${1:?usage: guest_al2023_python_smoke_v1.sh BASE_ARCHIVE OVERLAY_DIR OVERLAY_MANIFEST_SHA256 FIXTURE_SOURCE_DIR RESULTS_DIR}
OVERLAY=${2:?missing selected overlay directory}
OVERLAY_MANIFEST_SHA=${3:?missing independently reviewed overlay manifest SHA-256}
FIXTURE_SOURCE=${4:?missing fixture source directory}
RESULTS=${5:?missing results directory}
BASE_ID='sha256:5f176494d138ca3d12cede890a65ea8f47fd6fcad536cb27ebb5378a588ac506'
BASE_ARCHIVE_SHA='36074d65f9fc0e374385509d21ec732c3f56fe08aa38de5943e313ba32faf091'
BASE_MANIFEST='provided-al2023-linux-amd64-v1-recovery.json'

case "$OVERLAY_MANIFEST_SHA" in
  ''|*[!0-9a-f]*) echo 'invalid overlay-manifest SHA-256' >&2; exit 2 ;;
esac
[ "${#OVERLAY_MANIFEST_SHA}" -eq 64 ] || { echo 'overlay-manifest SHA-256 must be 64 lowercase hex characters' >&2; exit 2; }
[ -f "$ROOT/$BASE_MANIFEST" ] || { echo 'missing local base recovery receipt' >&2; exit 2; }
[ "$(sha256sum "$ROOT/provided-al2023-linux-amd64-v1.tar" | awk '{print $1}')" = "$BASE_ARCHIVE_SHA" ] || { echo 'base archive SHA mismatch' >&2; exit 2; }
[ "$(sha256sum "$OVERLAY/overlay-files.sha256.json" | awk '{print $1}')" = "$OVERLAY_MANIFEST_SHA" ] || { echo 'overlay manifest SHA mismatch' >&2; exit 2; }
[ -x "$OVERLAY/bin/python3.12" ] || { echo 'overlay lacks selected Python interpreter' >&2; exit 2; }
[ -d "$FIXTURE_SOURCE" ] || { echo 'fixture source directory missing' >&2; exit 2; }
[ ! -e "$RESULTS" ] || { echo 'refusing to overwrite results directory' >&2; exit 2; }
mkdir -p "$RESULTS"

# The pinned rootfs contains an empty /var/lang directory; the read-only overlay
# supplies only reviewed Python paths there. No donor system-library or CA path
# is mounted. The target image's own /lib64, /usr/lib64, OpenSSL and trust store
# remain authoritative.
docker load --input "$ROOT/provided-al2023-linux-amd64-v1.tar" > "$RESULTS/docker-load.stdout.log" 2> "$RESULTS/docker-load.stderr.log"
IMAGE_ID=$(docker image inspect --format '{{.Id}}' "$BASE_ID")
[ "$IMAGE_ID" = "$BASE_ID" ] || { echo "loaded image ID mismatch: $IMAGE_ID" >&2; exit 2; }

docker run --rm --pull=never --platform=linux/amd64 --network=none --read-only \
  --memory=192m --memory-swap=192m --cpus=2 --pids-limit=96 \
  --cap-drop=ALL --security-opt=no-new-privileges \
  --user "$(id -u):$(id -g)" \
  --tmpfs /tmp:rw,nosuid,nodev,size=16m \
  --mount "type=bind,src=$OVERLAY,dst=/var/lang,readonly" \
  --mount "type=bind,src=$FIXTURE_SOURCE,dst=/sources/python,readonly" \
  --env PYTHONHOME=/var/lang --env PYTHONPATH=/sources/python \
  --env PYTHONDONTWRITEBYTECODE=1 --env LD_LIBRARY_PATH=/var/lang/lib \
  --entrypoint /bin/sh "$BASE_ID" -euc '
    python=/var/lang/bin/python3.12
    "$python" -VV
    "$python" - <<"PY"
import hashlib, importlib, json, os, pathlib, platform, ssl, sys
modules = [
    "argparse", "hashlib", "json", "os", "pathlib", "platform", "queue",
    "shutil", "socket", "ssl", "subprocess", "sys", "threading", "time",
    "urllib.request", "urllib.parse", "http.server", "itertools", "tempfile", "re",
    "exporter_memory_fixture", "helper_capture", "telemetry_memory_fixture",
]
for name in modules:
    importlib.import_module(name)
paths = ssl.get_default_verify_paths()
ca_file = pathlib.Path(paths.cafile) if paths.cafile else None
ca = ca_file.read_bytes() if ca_file and ca_file.is_file() else b""
print(json.dumps({
    "python_version": sys.version,
    "executable": sys.executable,
    "prefix": sys.prefix,
    "base_prefix": sys.base_prefix,
    "platform": platform.platform(),
    "libc": os.confstr("CS_GNU_LIBC_VERSION") if hasattr(os, "confstr") else None,
    "openssl": ssl.OPENSSL_VERSION,
    "ssl_paths": {"cafile": paths.cafile, "capath": paths.capath, "openssl_cafile_env": paths.openssl_cafile_env},
    "ca_file_exists": bool(ca_file and ca_file.is_file()),
    "ca_file_bytes": len(ca),
    "ca_file_sha256": hashlib.sha256(ca).hexdigest() if ca else None,
    "ca_certificate_count": ca.count(b"-----BEGIN CERTIFICATE-----"),
    "fixture_imports": modules,
}, sort_keys=True))
PY
  ' > "$RESULTS/al2023-python-smoke.stdout.log" 2> "$RESULTS/al2023-python-smoke.stderr.log"
