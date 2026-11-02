#!/bin/bash
set -Eeuo pipefail
umask 077

INPUT=/mnt/qual-input
BUNDLE_IN=/mnt/qual-bundle
TOOLS=/mnt/qual-tools
OUTPUT=/mnt/qual-output
STATE=/var/lib/repaired-instrument-linux-qualification-v1
WORK="$STATE/work"
RESULTS="$STATE/results"
IMAGE='python@sha256:2ed6491b93cd49272ee6de2b5a38440c3448360322c089fc23e370722d74179d'
MAX_RESULT_BYTES=$((16 * 1024 * 1024 * 1024))
RUN_ID="full-bootstrap-$(cat /proc/sys/kernel/random/uuid)"

mkdir -p /mnt/qual-input /mnt/qual-bundle /mnt/qual-output /mnt/qual-tools
mountpoint -q "$INPUT" || mount -t 9p -o trans=virtio,version=9p2000.L,ro qual-input "$INPUT"
mountpoint -q "$BUNDLE_IN" || mount -t 9p -o trans=virtio,version=9p2000.L,ro qual-bundle "$BUNDLE_IN"
mountpoint -q "$OUTPUT" || mount -t 9p -o trans=virtio,version=9p2000.L qual-output "$OUTPUT"
mountpoint -q "$TOOLS" || mount -t 9p -o trans=virtio,version=9p2000.L,ro qual-tools "$TOOLS"
test -e /var/lib/edinburgh-x86-qualification/test-done
test ! -e "$OUTPUT/$RUN_ID.tar.gz" && test ! -e "$OUTPUT/$RUN_ID.receipt.json"
mkdir -p "$WORK" "$RESULTS"
exec >> "$RESULTS/guest-run.log" 2>&1

finish() {
  rc=$?
  trap - EXIT
  set +e
  printf '%s\n' "$rc" > "$RESULTS/guest-exit-code.txt"
  sync
  bytes=$(du -sb "$RESULTS" | awk '{print $1}')
  if [ "$bytes" -gt "$MAX_RESULT_BYTES" ]; then
    printf '%s\n' 'RESULTS_OVER_16_GIB_CAP' > "$RESULTS/archive-status.txt"
    rc=1
  else
    tar_tmp="$OUTPUT/$RUN_ID.tar.gz.partial"
    tar_final="$OUTPUT/$RUN_ID.tar.gz"
    if tar -C "$RESULTS" -czf "$tar_tmp" . && mv "$tar_tmp" "$tar_final"; then
      python3 - "$tar_final" "$OUTPUT/$RUN_ID.receipt.json" "$rc" "$bytes" <<'PY'
import hashlib, json, pathlib, sys
p=pathlib.Path(sys.argv[1]); h=hashlib.sha256()
with p.open('rb') as f:
    for b in iter(lambda:f.read(1024*1024),b''): h.update(b)
pathlib.Path(sys.argv[2]).write_text(json.dumps({
 'schema_version':1,'status':'RESULTS_ARCHIVED' if int(sys.argv[3])==0 else 'RESULTS_ARCHIVED_WITH_FAILURE',
 'archive':p.name,'archive_bytes':p.stat().st_size,'archive_sha256':h.hexdigest(),
 'guest_exit_code':int(sys.argv[3]),'raw_results_bytes':int(sys.argv[4]),
 'scope':'no-NIC QEMU host functional actual-bootstrap fixture; not Lambda resource prediction'
},indent=2,sort_keys=True)+'\n')
PY
    else
      printf '%s\n' 'ARCHIVE_FAILED' > "$OUTPUT/$RUN_ID.archive-failure.txt"
      rc=1
    fi
  fi
  if [ ! -e "$OUTPUT/$RUN_ID.receipt.json" ]; then
    python3 - "$OUTPUT/$RUN_ID.receipt.json" "$rc" "$bytes" <<'PY'
import json, pathlib, sys
pathlib.Path(sys.argv[1]).write_text(json.dumps({
 'schema_version':1,'status':'ARCHIVE_FAILED_OR_OVER_CAP','archive':None,
 'guest_exit_code':int(sys.argv[2]),'raw_results_bytes':int(sys.argv[3]),
 'results_preserved_in_guest_overlay':True,
 'scope':'no-NIC QEMU host functional actual-bootstrap fixture; inspect overlay for raw results'
},indent=2,sort_keys=True)+'\n')
PY
  fi
  sync
  systemctl poweroff
  exit "$rc"
}
trap finish EXIT

test "$(uname -m)" = x86_64
docker image inspect "$IMAGE" >/dev/null
df -P /var/lib | awk 'NR==2 { if ($4 * 1024 < 2 * 1024 * 1024 * 1024) exit 1 }'

FIXTURE="$WORK/fixture"
BUNDLE="$WORK/bundle"
mkdir -p "$FIXTURE" "$BUNDLE"
cp -a "$INPUT/." "$FIXTURE/"
cp -a "$BUNDLE_IN/." "$BUNDLE/"

python3 - "$FIXTURE" "$BUNDLE" "$1" "$2" <<'PY'
import hashlib, json, pathlib, sys
def check(root, manifest_name, expected=None):
    root=pathlib.Path(root).resolve(strict=True)
    manifest_path=root/manifest_name
    if manifest_path.is_symlink() or not manifest_path.is_file(): raise SystemExit('manifest missing')
    raw=manifest_path.read_bytes()
    if expected and hashlib.sha256(raw).hexdigest()!=expected: raise SystemExit('manifest SHA mismatch')
    m=json.loads(raw)
    rows=m.get('files')
    if not isinstance(rows,list) or len(rows)>100000: raise SystemExit('manifest rows invalid')
    for r in rows:
        rel=r.get('path')
        if not isinstance(rel,str) or pathlib.PurePosixPath(rel).is_absolute() or '..' in pathlib.PurePosixPath(rel).parts: raise SystemExit('unsafe manifest path')
        candidate=root/rel; probe=root
        for part in pathlib.PurePosixPath(rel).parts:
            probe=probe/part
            if probe.is_symlink(): raise SystemExit('manifest member traverses symlink')
        p=candidate.resolve(strict=True); p.relative_to(root)
        if not p.is_file(): raise SystemExit('manifest member not regular file')
        h=hashlib.sha256()
        with p.open('rb') as f:
            for b in iter(lambda:f.read(1024*1024),b''): h.update(b)
        if p.stat().st_size!=r.get('bytes') or h.hexdigest()!=r.get('sha256'): raise SystemExit('manifest member hash mismatch: '+rel)
    return m
fm=check(sys.argv[1],'preparation-manifest.json',sys.argv[3])
plan=json.loads((pathlib.Path(sys.argv[1])/'fixture-plan.json').read_text())
if plan.get('execution_status')!='NOT_RUN' or plan.get('qualification_state')!='PREPARED_NOT_EXECUTED': raise SystemExit('fixture is not fresh')
bm=check(sys.argv[2],'selected-files.sha256.json',sys.argv[4])
bundle=pathlib.Path(sys.argv[2])
if not (bundle/'source/python/controller.py').is_file(): raise SystemExit('frozen source missing')
build=json.loads((bundle/'build-identities/canonical-build-manifest.json').read_text())
packages=plan.get('packages')
if (not isinstance(packages,dict) or build.get('source_freeze_sha256')!=plan.get('source_freeze_sha256')
    or build.get('package_sha256')!=packages.get('worker_zip',{}).get('sha256')
    or build.get('telemetry_layer_sha256')!=packages.get('telemetry_layer_zip',{}).get('sha256')): raise SystemExit('fixture/build package binding mismatch')
rows={r['path']:r for r in bm['files']}
for name in ('bootstrap','telemetry-limit-launcher','telemetry-extension'):
    expected=packages.get('extracted_members',{}).get(name,{})
    actual=rows.get('binaries/'+name,{})
    if expected.get('sha256')!=actual.get('sha256') or expected.get('bytes')!=actual.get('bytes'): raise SystemExit('fixture/bundle binary mismatch: '+name)
print(json.dumps({'fixture_manifest_sha256':hashlib.sha256((pathlib.Path(sys.argv[1])/'preparation-manifest.json').read_bytes()).hexdigest(),
 'bundle_manifest_sha256':hashlib.sha256((pathlib.Path(sys.argv[2])/'selected-files.sha256.json').read_bytes()).hexdigest(),
 'fixture_files':len(fm['files']),'bundle_files':len(bm['files'])},sort_keys=True))
PY

SRC="$BUNDLE/source"
BIN="$BUNDLE/binaries"
chmod 0755 "$BIN/bootstrap" "$BIN/telemetry-limit-launcher" "$BIN/telemetry-extension"
chown -R 65534:65534 "$WORK/fixture" "$WORK/bundle" "$RESULTS"
chmod -R a+rX "$WORK/fixture" "$WORK/bundle"
mkdir -p "$WORK/scratch" "$WORK/output"
chown -R 65534:65534 "$WORK/scratch" "$WORK/output"

CONTAINER_NAME="repaired-instrument-$(cat /proc/sys/kernel/random/uuid)"
command -v timeout >/dev/null
set +e
timeout --signal=TERM --kill-after=15s 600s docker run --rm --name "$CONTAINER_NAME" --pull=never --platform=linux/amd64 --network=none --read-only \
  --memory=768m --memory-swap=768m --cpus=2 --pids-limit=96 \
  --cap-drop=ALL --security-opt=no-new-privileges --user 65534:65534 \
  --env PYTHONDONTWRITEBYTECODE=1 --env TMPDIR=/tmp \
  --mount "type=bind,src=$SRC,dst=/sources,readonly" \
  --mount "type=bind,src=$FIXTURE,dst=/fixture,readonly" \
  --mount "type=bind,src=$FIXTURE/input,dst=/input,readonly" \
  --mount "type=bind,src=$WORK/scratch,dst=/tmp" \
  --mount "type=bind,src=$WORK/output,dst=/output" \
  --mount "type=bind,src=$BIN/telemetry-extension,dst=/opt/granular-telemetry/telemetry-extension,readonly" \
  "$IMAGE" python3 /fixture/full_bootstrap_container.py \
  --plan /fixture/fixture-plan.json --input /input/lineitem.parquet --output /output \
  > "$RESULTS/container.stdout.log" 2> "$RESULTS/container.stderr.log"
rc=$?
cleanup_rc=0
if [ "$rc" -eq 124 ] || [ "$rc" -eq 137 ]; then
  timeout --signal=TERM --kill-after=5s 15s docker rm --force "$CONTAINER_NAME" > "$RESULTS/container-timeout-cleanup.log" 2>&1
  cleanup_rc=$?
  printf 'timeout=true docker_rm_exit_code=%s\n' "$cleanup_rc" > "$RESULTS/container-timeout-cleanup.txt"
fi
set -e
printf '%s\n' "$rc" > "$RESULTS/container-exit-code.txt"
cp -a "$WORK/output/." "$RESULTS/"
cp -a "$WORK/scratch/." "$RESULTS/scratch-evidence/" 2>/dev/null || true
exit "$rc"
