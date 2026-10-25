#!/bin/bash
set -Eeuo pipefail
umask 077

# Preflight only: run inside an already sealed no-NIC x86_64 VM after root review.
# No pressure fixture or worker is started here.
ROOT=${1:?usage: guest_al2023_compat_preflight_v1.sh IMAGE_ROOT OVERLAY_DIR OVERLAY_MANIFEST_SHA256 FIXTURE_SOURCE_DIR CANDIDATE_ROOT DIAGNOSTIC_DIR RESULTS_DIR}
OVERLAY=${2:?missing selected Python overlay}
OVERLAY_MANIFEST_SHA=${3:?missing reviewed overlay-manifest SHA-256}
FIXTURE_SOURCE=${4:?missing fixture Python source}
CANDIDATE_ROOT=${5:?missing exact candidate-run002 root}
DIAGNOSTIC_DIR=${6:?missing separately pinned diagnostic ELF directory}
RESULTS=${7:?missing output directory}
BASE_ID='sha256:5f176494d138ca3d12cede890a65ea8f47fd6fcad536cb27ebb5378a588ac506'
BASE_ARCHIVE_SHA='36074d65f9fc0e374385509d21ec732c3f56fe08aa38de5943e313ba32faf091'
EXPECT=\
'e47d96429f37121969611045fbccb0778668fabd841d65fa6840263bda272e33 binaries/bootstrap
5a6c9f40a8ae6466e74f60515051fe88843dde3ae4acede1b5072a269f6332b2 binaries/telemetry-extension
0c97d2a1b1606d24992b014ec3fd99fbde05038b824c47ad53c3d9abc4301880 binaries/remote_query_probe
4c0693661dc9ffef4c9069aa148c9f3bb0505fbb2b3a7ac6e8df5bbf45ee00f9 binaries/remote_trace_probe
730f8792bb6777e20749ab12613e4b5cd3f24d0aa21117ab67d7711237f6ea91 binaries/runtime_response_probe
cb47a24e7e99f583af6b7f0d2a1e51bbd8ad7fc63fdf4079ec5561c39b4db8cd supplemental/pressure-probe-x86_64'

case "$OVERLAY_MANIFEST_SHA" in ''|*[!0-9a-f]*) echo 'invalid overlay-manifest SHA-256' >&2; exit 2 ;; esac
[ "${#OVERLAY_MANIFEST_SHA}" -eq 64 ] || { echo 'overlay-manifest SHA-256 must be 64 lowercase hex characters' >&2; exit 2; }
[ -f "$ROOT/provided-al2023-linux-amd64-v1.tar" ] || { echo 'base archive missing' >&2; exit 2; }
[ "$(sha256sum "$ROOT/provided-al2023-linux-amd64-v1.tar" | awk '{print $1}')" = "$BASE_ARCHIVE_SHA" ] || { echo 'base archive SHA mismatch' >&2; exit 2; }
[ "$(sha256sum "$OVERLAY/overlay-files.sha256.json" | awk '{print $1}')" = "$OVERLAY_MANIFEST_SHA" ] || { echo 'overlay manifest SHA mismatch' >&2; exit 2; }
[ -d "$CANDIDATE_ROOT" ] || { echo 'candidate bundle root missing' >&2; exit 2; }
[ -d "$FIXTURE_SOURCE" ] || { echo 'fixture source directory missing' >&2; exit 2; }
[ -f "$DIAGNOSTIC_DIR/bootstrap" ] || { echo 'diagnostic bootstrap missing' >&2; exit 2; }
[ "$(sha256sum "$DIAGNOSTIC_DIR/bootstrap" | awk '{print $1}')" = '77358a57464200bdcb3cae76d2983f2b821f865886642fff6d7216310a4069ec' ] || { echo 'diagnostic ELF SHA mismatch' >&2; exit 2; }
[ ! -e "$RESULTS" ] || { echo 'refusing to overwrite results directory' >&2; exit 2; }
mkdir -p "$RESULTS"

# Verify all helper bytes before asking the target loader to inspect them.
while read -r expected name; do
  [ -n "$name" ] || continue
  path="$CANDIDATE_ROOT/$name"
  [ -f "$path" ] || { echo "missing helper ELF: $name" >&2; exit 2; }
  actual=$(sha256sum "$path" | awk '{print $1}')
  [ "$actual" = "$expected" ] || { echo "helper ELF SHA mismatch: $name" >&2; exit 2; }
done <<< "$EXPECT"

docker load --input "$ROOT/provided-al2023-linux-amd64-v1.tar" > "$RESULTS/docker-load.stdout.log" 2> "$RESULTS/docker-load.stderr.log"
IMAGE_ID=$(docker image inspect --format '{{.Id}}' "$BASE_ID")
[ "$IMAGE_ID" = "$BASE_ID" ] || { echo "loaded image ID mismatch: $IMAGE_ID" >&2; exit 2; }

docker run --rm --pull=never --platform=linux/amd64 --network=none --read-only \
  --memory=192m --memory-swap=192m --cpus=2 --pids-limit=96 \
  --cap-drop=ALL --security-opt=no-new-privileges \
  --user "$(id -u):$(id -g)" --tmpfs /tmp:rw,nosuid,nodev,size=16m \
  --mount "type=bind,src=$OVERLAY,dst=/var/lang,readonly" \
  --mount "type=bind,src=$FIXTURE_SOURCE,dst=/sources/python,readonly" \
  --mount "type=bind,src=$CANDIDATE_ROOT,dst=/candidate,readonly" \
  --mount "type=bind,src=$DIAGNOSTIC_DIR,dst=/diagnostic,readonly" \
  --env PYTHONHOME=/var/lang --env PYTHONPATH=/sources/python \
  --env PYTHONDONTWRITEBYTECODE=1 --env LD_LIBRARY_PATH=/var/lang/lib \
  --env AL2023_OVERLAY_MANIFEST_SHA256="$OVERLAY_MANIFEST_SHA" \
  --entrypoint /bin/sh "$BASE_ID" -euc '
    python=/var/lang/bin/python3.12
    "$python" -VV
    "$python" - <<"PY"
import hashlib, importlib, json, os, pathlib, platform, ssl, stat, sys
manifest_path=pathlib.Path("/var/lang/overlay-files.sha256.json")
manifest_bytes=manifest_path.read_bytes()
if hashlib.sha256(manifest_bytes).hexdigest()!=os.environ["AL2023_OVERLAY_MANIFEST_SHA256"]: raise SystemExit("overlay manifest SHA mismatch inside container")
overlay=json.loads(manifest_bytes)
if overlay.get("status")!="SELECTED_PYTHON_OVERLAY_EXTRACTED_HASHED": raise SystemExit("unexpected overlay status")
expected_files={}; expected_dirs=set()
for row in overlay["entries"]:
    rel=pathlib.PurePosixPath(row["path"])
    if rel.is_absolute() or ".." in rel.parts or not rel.parts: raise SystemExit("unsafe path in overlay manifest")
    full=pathlib.Path("/var/lang",*rel.parts)
    if row["type"]=="directory": expected_dirs.add(str(rel))
    elif row["type"]=="file":
        expected_files[str(rel)]=row
        parent=rel.parent
        while str(parent)!=".": expected_dirs.add(str(parent)); parent=parent.parent
    else: raise SystemExit("unexpected overlay entry type")
seen_files=set();seen_dirs=set()
for current,dirs,files in os.walk("/var/lang",followlinks=False):
    here=pathlib.Path(current)
    for name in dirs:
        p=here/name
        if p.is_symlink(): raise SystemExit("symlink in extracted overlay")
        seen_dirs.add(str(p.relative_to("/var/lang")))
    for name in files:
        p=here/name
        if p==manifest_path: continue
        if p.is_symlink() or not p.is_file(): raise SystemExit("non-regular overlay file")
        rel=str(p.relative_to("/var/lang")); row=expected_files.get(rel)
        if row is None: raise SystemExit("unlisted file in overlay: "+rel)
        data=p.read_bytes()
        if len(data)!=row["bytes"] or hashlib.sha256(data).hexdigest()!=row["sha256"]: raise SystemExit("overlay payload hash mismatch: "+rel)
        if stat.S_IMODE(p.stat().st_mode)!=int(row["mode"],8): raise SystemExit("overlay mode mismatch: "+rel)
        seen_files.add(rel)
if seen_files!=set(expected_files) or seen_dirs!=expected_dirs: raise SystemExit("overlay file/directory set differs from manifest")
modules = ["argparse", "hashlib", "json", "os", "pathlib", "platform", "queue", "shutil", "socket", "ssl", "subprocess", "sys", "threading", "time", "urllib.request", "urllib.parse", "http.server", "itertools", "tempfile", "re", "exporter_memory_fixture", "helper_capture", "telemetry_memory_fixture"]
for name in modules: importlib.import_module(name)
paths=ssl.get_default_verify_paths(); ca=pathlib.Path(paths.cafile) if paths.cafile else None; data=ca.read_bytes() if ca and ca.is_file() else b""
print(json.dumps({"python_version":sys.version,"executable":sys.executable,"prefix":sys.prefix,"base_prefix":sys.base_prefix,"platform":platform.platform(),"libc":os.confstr("CS_GNU_LIBC_VERSION") if hasattr(os,"confstr") else None,"openssl":ssl.OPENSSL_VERSION,"ssl_paths":{"cafile":paths.cafile,"capath":paths.capath,"openssl_cafile_env":paths.openssl_cafile_env},"ca_file_exists":bool(ca and ca.is_file()),"ca_file_bytes":len(data),"ca_file_sha256":hashlib.sha256(data).hexdigest() if data else None,"ca_certificate_count":data.count(b"-----BEGIN CERTIFICATE-----"),"overlay_manifest_sha256":hashlib.sha256(manifest_bytes).hexdigest(),"overlay_file_count":len(seen_files),"overlay_file_bytes":sum(row["bytes"] for row in expected_files.values()),"fixture_imports":modules},sort_keys=True))
PY
    unset LD_LIBRARY_PATH
    if command -v ldd >/dev/null 2>&1; then
      for name in binaries/bootstrap binaries/telemetry-extension binaries/remote_query_probe binaries/remote_trace_probe binaries/runtime_response_probe supplemental/pressure-probe-x86_64; do
        echo "===== $name ldd -v ====="
        ldd -v "/candidate/$name" || exit $?
      done
      echo "===== diagnostic allocator ELF ldd -v (separate diagnostic; not production helper) ====="
      ldd -v /diagnostic/bootstrap || exit $?
    else
      loader=/lib64/ld-linux-x86-64.so.2
      [ -x "$loader" ] || { echo 'AL2023 dynamic loader missing' >&2; exit 2; }
      for name in binaries/bootstrap binaries/telemetry-extension binaries/remote_query_probe binaries/remote_trace_probe binaries/runtime_response_probe supplemental/pressure-probe-x86_64; do
        echo "===== $name loader --list ====="
        "$loader" --list "/candidate/$name" || exit $?
      done
      echo "===== diagnostic allocator ELF loader --list (separate diagnostic; not production helper) ====="
      "$loader" --list /diagnostic/bootstrap || exit $?
    fi
  ' > "$RESULTS/al2023-compat-preflight.stdout.log" 2> "$RESULTS/al2023-compat-preflight.stderr.log"

if grep -q 'not found\|version .* not found' "$RESULTS/al2023-compat-preflight.stdout.log" "$RESULTS/al2023-compat-preflight.stderr.log"; then
  echo 'AL2023 native compatibility preflight reports a missing library or symbol version' >&2
  exit 2
fi
