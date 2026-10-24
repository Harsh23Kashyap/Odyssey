#!/bin/bash
set -Eeuo pipefail
umask 077
INPUT=/mnt/qual-candidate
TOOLS=/mnt/qual-tools
OUTPUT=/mnt/qual-output
RUN_LABEL="${PRESSURE_RUN_LABEL:-run-001}"
[[ "$RUN_LABEL" =~ ^run-[0-9]{3}$ ]] || { echo 'invalid PRESSURE_RUN_LABEL' >&2; exit 2; }
STATE="/var/lib/edinburgh-full-truststore-v1-$RUN_LABEL"
WORK="$STATE/work"
RESULTS="$STATE/results"
IMAGE='python@sha256:2ed6491b93cd49272ee6de2b5a38440c3448360322c089fc23e370722d74179d'
RUN_ID="full-truststore-v1-$RUN_LABEL-$(cat /proc/sys/kernel/random/uuid)"
MAX_RESULTS_BYTES=$((1024 * 1024 * 1024))
SAMPLER_PID=
mkdir -p "$INPUT" "$TOOLS" "$OUTPUT" "$WORK" "$RESULTS"
mountpoint -q "$INPUT" || mount -t 9p -o trans=virtio,version=9p2000.L,ro qual-candidate "$INPUT"
mountpoint -q "$OUTPUT" || mount -t 9p -o trans=virtio,version=9p2000.L qual-output "$OUTPUT"
mountpoint -q "$TOOLS" || mount -t 9p -o trans=virtio,version=9p2000.L,ro qual-tools "$TOOLS"
test -e /var/lib/edinburgh-x86-qualification/test-done
test ! -e "$OUTPUT/$RUN_ID.tar.gz" && test ! -e "$OUTPUT/$RUN_ID.receipt.json"
mkdir -p "$WORK/candidate"
exec >> "$RESULTS/guest-run.log" 2>&1

finish() {
  rc=$?
  trap - EXIT
  set +e
  if [ -n "$SAMPLER_PID" ]; then kill -TERM "$SAMPLER_PID" 2>/dev/null; wait "$SAMPLER_PID" 2>/dev/null; fi
  printf '%s\n' "$rc" > "$RESULTS/guest-exit-code.txt"
  find "$RESULTS" -type f ! -name artifact-hashes.tsv -print0 | sort -z | xargs -0 sha256sum > "$RESULTS/artifact-hashes.tsv"
  bytes=$(du -sb "$RESULTS" | awk '{print $1}')
  archive="$OUTPUT/$RUN_ID.tar.gz"
  if [ "$bytes" -le "$MAX_RESULTS_BYTES" ] && tar -C "$RESULTS" -czf "$archive.partial" .; then
    mv "$archive.partial" "$archive"
    python3 - "$OUTPUT/$RUN_ID.receipt.json" "$archive" "$rc" "$bytes" "$WORK/candidate/candidate-id" <<'PY'
import hashlib,json,pathlib,sys
p=pathlib.Path(sys.argv[2]);h=hashlib.sha256()
with p.open('rb') as f:
    for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
candidate_path=pathlib.Path(sys.argv[5])
candidate_id=candidate_path.read_text().strip() if candidate_path.is_file() else 'UNKNOWN_CANDIDATE_ID'
pathlib.Path(sys.argv[1]).write_text(json.dumps({'schema_version':1,'status':'RESULTS_ARCHIVED' if int(sys.argv[3])==0 else 'RESULTS_ARCHIVED_WITH_FAILURE','classification':'NOT_CANONICAL_NOT_ADMISSION','admission_eligible':False,'candidate_id':candidate_id,'archive':p.name,'archive_bytes':p.stat().st_size,'archive_sha256':h.hexdigest(),'raw_results_bytes':int(sys.argv[4]),'guest_exit_code':int(sys.argv[3]),'scope':'supplemental current-source pressure overlap protocol only; not combined 64 MiB qualification'},indent=2,sort_keys=True)+'\n')
PY
  else
    rc=1
    printf '%s\n' 'ARCHIVE_FAILED_OR_OVER_CAP_RESULTS_RETAINED_IN_GUEST_OVERLAY' > "$RESULTS/archive-status.txt"
    python3 - "$OUTPUT/$RUN_ID.receipt.json" "$bytes" "$WORK/candidate/candidate-id" <<'PY'
import json,pathlib,sys
candidate_path=pathlib.Path(sys.argv[3])
candidate_id=candidate_path.read_text().strip() if candidate_path.is_file() else 'UNKNOWN_CANDIDATE_ID'
pathlib.Path(sys.argv[1]).write_text(json.dumps({'schema_version':1,'status':'ARCHIVE_FAILED_OR_OVER_CAP','classification':'NOT_CANONICAL_NOT_ADMISSION','admission_eligible':False,'candidate_id':candidate_id,'archive':None,'raw_results_bytes':int(sys.argv[2]),'guest_exit_code':1,'results_preserved_in_guest_overlay':True,'scope':'supplemental current-source pressure overlap protocol only; not combined 64 MiB qualification'},indent=2,sort_keys=True)+'\n')
PY
  fi
  sync
  touch "$STATE/test-done"
  systemctl poweroff
  exit "$rc"
}
trap finish EXIT

test "$(uname -m)" = x86_64
docker image inspect --format '{"Id":{{json .Id}},"RepoDigests":{{json .RepoDigests}},"Architecture":{{json .Architecture}},"Os":{{json .Os}}}' "$IMAGE" > "$RESULTS/container-image-inspect.json"
cp -a "$INPUT/." "$WORK/candidate/"
cp "$TOOLS/preparation-receipt.json" "$RESULTS/preparation-receipt.json"
cp "$WORK/candidate/candidate-manifest.json" "$RESULTS/candidate-manifest.json"
python3 - "$WORK/candidate" <<'PY'
import hashlib,json,pathlib,sys
root=pathlib.Path(sys.argv[1]).resolve(strict=True); m=json.loads((root/'candidate-manifest.json').read_text())
limits={'worker_heap_bytes':16777216,'producer_arena_bytes':4194304,'producer_wait_ms':100,'helper_rust_allocator_bytes':32505856,'helper_address_space_bytes':41943040,'chunk_bytes':8388608,'trace_cap_bytes':17179869184}
if m.get('classification')!='NOT_CANONICAL_NOT_ADMISSION' or m.get('admission_eligible') is not False or m.get('limits')!=limits:raise SystemExit('candidate classification or limits mismatch')
rows=m.get('files')
if not isinstance(rows,list) or len(rows)>100000:raise SystemExit('candidate file inventory invalid')
seen=set()
for row in rows:
 rel=row.get('path') if isinstance(row,dict) else None
 if not isinstance(rel,str) or not rel or pathlib.PurePosixPath(rel).is_absolute() or '..' in pathlib.PurePosixPath(rel).parts or rel in seen:raise SystemExit('unsafe/duplicate candidate path')
 seen.add(rel); path=root
 for part in pathlib.PurePosixPath(rel).parts:
  path=path/part
  if path.is_symlink():raise SystemExit('candidate path traverses symlink')
 path=path.resolve(strict=True); path.relative_to(root)
 if not path.is_file() or path.stat().st_size!=row.get('bytes'):raise SystemExit('candidate size mismatch: '+rel)
 h=hashlib.sha256()
 with path.open('rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
 if h.hexdigest()!=row.get('sha256'):raise SystemExit('candidate hash mismatch: '+rel)
indexed={r['path']:r for r in rows}
required=('binaries/telemetry-extension','binaries/telemetry-limit-launcher','binaries/remote_trace_probe','supplemental/pressure-probe-x86_64','supplemental/pressure_v4_protocol_fixture.py','supplemental/candidate_process_sampler.py','supplemental/verify_pressure_v4_archive.py','supplemental/pressure-probe-source/src/main.rs','supplemental/pressure-probe-source/Cargo.toml','supplemental/pressure-probe-source/Cargo.lock')
if any(p not in indexed for p in required):raise SystemExit('required current-pressure candidate input missing')
if indexed['binaries/telemetry-extension']['sha256']!=m['canonical_build']['extension_sha256'] or indexed['binaries/telemetry-limit-launcher']['sha256']!=m['canonical_build']['launcher_sha256'] or indexed['binaries/remote_trace_probe']['sha256']!=m['probe_binaries']['remote_trace_probe']['sha256']:raise SystemExit('candidate binary identity mismatch')
fixture=indexed['supplemental/pressure_v4_protocol_fixture.py']['sha256']
(root/'candidate-id').write_text(m['candidate_id']+'\n')
print(json.dumps({'candidate_id':m['candidate_id'],'classification':m['classification'],'admission_eligible':False,'files':len(rows),'helper_sha256':indexed['binaries/telemetry-extension']['sha256'],'launcher_sha256':indexed['binaries/telemetry-limit-launcher']['sha256'],'gate_harness_sha256':fixture,'probe_sha256':indexed['supplemental/pressure-probe-x86_64']['sha256'],'worker_fixed_heap_bytes':16777216,'helper_rust_allocator_bytes':32505856,'helper_address_space_bytes':41943040,'producer_arena_bytes':m['limits']['producer_arena_bytes'],'producer_wait_ms':m['limits']['producer_wait_ms']},sort_keys=True))
PY
chown -R 0:0 "$WORK/candidate"
chmod -R a+rX "$WORK/candidate"
chmod 0755 "$WORK/candidate/binaries/telemetry-extension" "$WORK/candidate/binaries/telemetry-limit-launcher" "$WORK/candidate/binaries/remote_trace_probe" "$WORK/candidate/supplemental/pressure-probe-x86_64"
HELPER_SHA=$(python3 - "$WORK/candidate/candidate-manifest.json" <<'PY'
import json,sys
m=json.load(open(sys.argv[1]));print(next(r['sha256'] for r in m['files'] if r['path']=='binaries/telemetry-extension'))
PY
)
python3 "$WORK/candidate/supplemental/candidate_process_sampler.py" --output "$RESULTS/helper-process-samples.jsonl" --maps-directory "$RESULTS/helper-maps" --interval-ms 20 --duration-seconds 180 --expected-exe-sha256 "$HELPER_SHA" > "$RESULTS/helper-process-sampler.json" 2> "$RESULTS/helper-process-sampler.stderr.log" &
SAMPLER_PID=$!
set +e
docker run --rm --pull=never --platform=linux/amd64 --network=none --read-only --memory=192m --memory-swap=192m --cpus=2 --pids-limit=96 --cap-drop=ALL --security-opt=no-new-privileges --user "$(id -u):$(id -g)" --add-host=sandbox.localdomain:127.0.0.1 --tmpfs /tmp:rw,nosuid,nodev,size=96m --mount "type=bind,src=$WORK/candidate/source,dst=/sources,readonly" --mount "type=bind,src=$WORK/candidate/binaries/telemetry-extension,dst=/opt/granular-telemetry/telemetry-extension,readonly" --mount "type=bind,src=$WORK/candidate/binaries/telemetry-limit-launcher,dst=/input/telemetry-limit-launcher,readonly" --mount "type=bind,src=$WORK/candidate/binaries/remote_trace_probe,dst=/input/remote_trace_probe,readonly" --mount "type=bind,src=$WORK/candidate/supplemental/pressure-probe-x86_64,dst=/input/pressure-probe,readonly" --mount "type=bind,src=$WORK/candidate/supplemental/pressure-probe-source,dst=/input/pressure-probe-source,readonly" --mount "type=bind,src=$WORK/candidate/supplemental,dst=/supplemental,readonly" --mount "type=bind,src=$RESULTS,dst=/output" --env PYTHONPATH=/sources/python --env PYTHONDONTWRITEBYTECODE=1 --env QUALIFICATION_CONTAINER_IMAGE="$IMAGE" "$IMAGE" python3 /supplemental/pressure_v4_protocol_fixture.py --binary /input/telemetry-limit-launcher --probe-binary /input/pressure-probe --supplemental-probe-source /input/pressure-probe-source/src/main.rs --source-root /sources --output /output/pressure-overlap --timeout-seconds 90 > "$RESULTS/full-truststore-v1-container.stdout.log" 2> "$RESULTS/full-truststore-v1-container.stderr.log"
fixture_rc=$?
set -e
printf '%s\n' "$fixture_rc" > "$RESULTS/full-truststore-v1-container-exit-code.txt"
if [ "$fixture_rc" -ne 0 ]; then exit 1; fi
exit 0
