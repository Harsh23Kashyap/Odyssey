#!/bin/bash
set -Eeuo pipefail
umask 077

INPUT=/mnt/qual-candidate
TOOLS=/mnt/qual-tools
OUTPUT=/mnt/qual-output
STATE=/var/lib/edinburgh-buffer-repair-protocol-v1
WORK="$STATE/work"
RESULTS="$STATE/results"
IMAGE='python@sha256:2ed6491b93cd49272ee6de2b5a38440c3448360322c089fc23e370722d74179d'
MAX_RESULT_BYTES=$((2 * 1024 * 1024 * 1024))
RUN_ID="remote-buffer-repair-protocol-v1-$(cat /proc/sys/kernel/random/uuid)"

mkdir -p "$INPUT" "$TOOLS" "$OUTPUT" "$WORK" "$RESULTS" "$RESULTS/cases"
mountpoint -q "$INPUT" || mount -t 9p -o trans=virtio,version=9p2000.L,ro qual-candidate "$INPUT"
mountpoint -q "$OUTPUT" || mount -t 9p -o trans=virtio,version=9p2000.L qual-output "$OUTPUT"
mountpoint -q "$TOOLS" || mount -t 9p -o trans=virtio,version=9p2000.L,ro qual-tools "$TOOLS"
test -e /var/lib/edinburgh-x86-qualification/test-done
test ! -e "$OUTPUT/$RUN_ID.tar.gz" && test ! -e "$OUTPUT/$RUN_ID.receipt.json"
exec >> "$RESULTS/guest-run.log" 2>&1

suite_rc=0
finish() {
  rc=$?
  trap - EXIT
  set +e
  [ "$suite_rc" -ne 0 ] && rc=1
  printf '%s\n' "$rc" > "$RESULTS/guest-exit-code.txt"
  find "$RESULTS" -type f ! -name artifact-hashes.tsv -print0 | sort -z | xargs -0 sha256sum > "$RESULTS/artifact-hashes.tsv"
  bytes=$(du -sb "$RESULTS" | awk '{print $1}')
  archive="$OUTPUT/$RUN_ID.tar.gz"
  if [ "$bytes" -le "$MAX_RESULT_BYTES" ] && tar -C "$RESULTS" -czf "$archive.partial" .; then
    mv "$archive.partial" "$archive"
    python3 - "$OUTPUT/$RUN_ID.receipt.json" "$archive" "$rc" "$bytes" "$RUN_ID" <<'PY'
import hashlib,json,pathlib,sys
p=pathlib.Path(sys.argv[2]);h=hashlib.sha256()
with p.open('rb') as f:
    for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
pathlib.Path(sys.argv[1]).write_text(json.dumps({
 'schema_version':1,'status':'RESULTS_ARCHIVED' if int(sys.argv[3])==0 else 'RESULTS_ARCHIVED_WITH_FAILURE',
 'classification':'LOCAL_PROTOCOL_INTEGRATION_ONLY_NOT_ADMISSION','admission_eligible':False,
 'run_id':sys.argv[5],'archive':p.name,'archive_bytes':p.stat().st_size,'archive_sha256':h.hexdigest(),
 'raw_results_bytes':int(sys.argv[4]),'guest_exit_code':int(sys.argv[3]),
 'scope':'Current source-freeze-4b8ed543 x86 helper/launcher plus rebuilt protocol probes in a no-NIC QEMU guest; component integration only, not combined 64 MiB qualification.'
},indent=2,sort_keys=True)+'\n')
PY
  else
    rc=1
    printf '%s\n' 'ARCHIVE_FAILED_OR_OVER_CAP_RESULTS_RETAINED_IN_GUEST_OVERLAY' > "$RESULTS/archive-status.txt"
    python3 - "$OUTPUT/$RUN_ID.receipt.json" "$bytes" "$RUN_ID" <<'PY'
import json,pathlib,sys
pathlib.Path(sys.argv[1]).write_text(json.dumps({'schema_version':1,'status':'ARCHIVE_FAILED_OR_OVER_CAP',
 'classification':'LOCAL_PROTOCOL_INTEGRATION_ONLY_NOT_ADMISSION','admission_eligible':False,
 'run_id':sys.argv[3],'archive':None,'raw_results_bytes':int(sys.argv[2]),'guest_exit_code':1,
 'results_preserved_in_guest_overlay':True,
 'scope':'Current source-freeze-4b8ed543 x86 helper/launcher plus rebuilt protocol probes; not combined 64 MiB qualification.'
},indent=2,sort_keys=True)+'\n')
PY
  fi
  sync
  touch "$STATE/test-done"
  systemctl poweroff
  exit "$rc"
}
trap finish EXIT

test "$(uname -m)" = x86_64
docker image inspect "$IMAGE" >/dev/null
df -P /var/lib | awk 'NR==2 { if ($4 * 1024 < 2 * 1024 * 1024 * 1024) exit 1 }'
mkdir -p "$WORK/candidate" "$WORK/scratch" "$WORK/cases"
cp -a "$INPUT/." "$WORK/candidate/"
cp "$TOOLS/preparation-receipt.json" "$RESULTS/preparation-receipt.json"
cp "$WORK/candidate/candidate-manifest.json" "$RESULTS/candidate-manifest.json"
python3 - "$WORK/candidate" <<'PY'
import hashlib,json,pathlib,sys
root=pathlib.Path(sys.argv[1]).resolve(strict=True)
m=json.loads((root/'candidate-manifest.json').read_text())
if m.get('status')!='PREPARED_NOT_EXECUTED' or m.get('admission_eligible') is not False: raise SystemExit('candidate state mismatch')
if m.get('source_freeze_sha256')!='4b8ed54372a49ae885e5f874b388a488590bc465dba52b5cf0f8b6abb6b1c6f0': raise SystemExit('source freeze mismatch')
build_path=root/'identities/canonical-build-manifest.json'
if hashlib.sha256(build_path.read_bytes()).hexdigest()!=m.get('canonical_build_manifest_sha256'): raise SystemExit('build manifest identity mismatch')
rows=m.get('files')
if not isinstance(rows,list) or len(rows)>100000: raise SystemExit('invalid bounded candidate manifest')
seen=set()
for r in rows:
 rel=r.get('path') if isinstance(r,dict) else None
 if not isinstance(rel,str) or pathlib.PurePosixPath(rel).is_absolute() or '..' in pathlib.PurePosixPath(rel).parts or rel in seen: raise SystemExit('unsafe/duplicate candidate path')
 seen.add(rel);p=root/rel;probe=root
 for part in pathlib.PurePosixPath(rel).parts:
  probe=probe/part
  if probe.is_symlink(): raise SystemExit('candidate path traverses symlink')
 p=p.resolve(strict=True);p.relative_to(root)
 if not p.is_file() or p.stat().st_size!=r.get('bytes'): raise SystemExit('candidate size mismatch: '+rel)
 h=hashlib.sha256()
 with p.open('rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
 if h.hexdigest()!=r.get('sha256'): raise SystemExit('candidate hash mismatch: '+rel)
required=['binaries/telemetry-extension','binaries/telemetry-limit-launcher','binaries/remote_trace_probe','binaries/remote_query_probe','binaries/runtime_response_probe','source/python/remote_trace_protocol_fixture.py','source/python/runtime_response_fixture.py']
if any(x not in seen for x in required): raise SystemExit('required source or binary absent')
print(json.dumps({'candidate_file_count':len(rows),'classification':m['scope'],'helper_sha256':m['binaries']['telemetry-extension'],'launcher_sha256':m['binaries']['telemetry-limit-launcher'],'probe_hashes':{k:v for k,v in m['binaries'].items() if k.endswith('_probe')}},sort_keys=True))
PY
chown -R 65534:65534 "$WORK/candidate" "$WORK/cases" "$WORK/scratch"
chmod -R a+rX "$WORK/candidate"
chmod 0755 "$WORK/candidate/binaries/telemetry-extension" "$WORK/candidate/binaries/telemetry-limit-launcher" "$WORK/candidate/binaries/remote_trace_probe" "$WORK/candidate/binaries/remote_query_probe" "$WORK/candidate/binaries/runtime_response_probe"
SRC="$WORK/candidate/source"
BIN="$WORK/candidate/binaries"

run_protocol_case() {
  name="$1"; probe="$2"; rounds="$3"; fault="${4:-}"
  cmd=(python3 /sources/python/remote_trace_protocol_fixture.py
       --binary /input/telemetry-limit-launcher
       --probe-binary "/input/$probe"
       --source-root /sources --output "/output/$name"
       --timeout-seconds 90 --rounds "$rounds")
  if [ -n "$fault" ]; then cmd+=(--fault-case "$fault"); fi
  set +e
  docker run --rm --pull=never --platform=linux/amd64 --network=none --read-only \
    --memory=192m --memory-swap=192m --cpus=2 --pids-limit=96 --cap-drop=ALL \
    --security-opt=no-new-privileges --user 65534:65534 \
    --add-host=sandbox.localdomain:127.0.0.1 --tmpfs /tmp:rw,nosuid,nodev,size=96m \
    --env PYTHONPATH=/sources/python --env PYTHONDONTWRITEBYTECODE=1 \
    --env AWS_EC2_METADATA_DISABLED=true --env AWS_DEFAULT_REGION=us-east-1 \
    --env AWS_REGION=us-east-1 --env AWS_ACCESS_KEY_ID=fixture --env AWS_SECRET_ACCESS_KEY=fixture \
    --mount "type=bind,src=$SRC,dst=/sources,readonly" \
    --mount "type=bind,src=$BIN/telemetry-extension,dst=/opt/granular-telemetry/telemetry-extension,readonly" \
    --mount "type=bind,src=$BIN/telemetry-limit-launcher,dst=/input/telemetry-limit-launcher,readonly" \
    --mount "type=bind,src=$BIN/$probe,dst=/input/$probe,readonly" \
    --mount "type=bind,src=$WORK/cases,dst=/output" \
    "$IMAGE" "${cmd[@]}" > "$RESULTS/$name.container.stdout.log" 2> "$RESULTS/$name.container.stderr.log"
  rc=$?
  set -e
  printf '%s\n' "$rc" > "$RESULTS/$name.container-exit-code.txt"
  if [ "$rc" -ne 0 ]; then suite_rc=1; fi
}

run_protocol_case normal-single-round remote_trace_probe 1
run_protocol_case warm-two-rounds remote_trace_probe 2
run_protocol_case tiny-q6-query remote_query_probe 1
run_protocol_case collector-sink-failure remote_trace_probe 1 collector_sink_failure
run_protocol_case trace-cap-failure remote_trace_probe 1 trace_cap

RESPONSE_OUT="$WORK/cases/runtime-response"
set +e
docker run --rm --pull=never --platform=linux/amd64 --network=none --read-only \
  --memory=192m --memory-swap=192m --cpus=2 --pids-limit=96 --cap-drop=ALL \
  --security-opt=no-new-privileges --user 65534:65534 \
  --tmpfs /tmp:rw,nosuid,nodev,size=32m \
  --env PYTHONDONTWRITEBYTECODE=1 \
  --mount "type=bind,src=$SRC,dst=/sources,readonly" \
  --mount "type=bind,src=$BIN/runtime_response_probe,dst=/input/runtime-response-probe,readonly" \
    --mount "type=bind,src=$WORK/cases,dst=/output" \
  "$IMAGE" python3 /sources/python/runtime_response_fixture.py \
    --binary /input/runtime-response-probe --source-root /sources --output /output/runtime-response \
    > "$RESULTS/runtime-response.container.stdout.log" 2> "$RESULTS/runtime-response.container.stderr.log"
response_rc=$?
set -e
printf '%s\n' "$response_rc" > "$RESULTS/runtime-response.container-exit-code.txt"
if [ "$response_rc" -ne 0 ]; then suite_rc=1; fi
cp -a "$WORK/cases/." "$RESULTS/cases/"

python3 - "$RESULTS" <<'PY'
import json,pathlib,sys
root=pathlib.Path(sys.argv[1]); cases=[]
for name in ('normal-single-round','warm-two-rounds','tiny-q6-query','collector-sink-failure','trace-cap-failure'):
 p=root/'cases'/name/'report.json'
 item={'case':name,'report_present':p.is_file()}
 if p.is_file():
  d=json.loads(p.read_text());item.update({'complete':d.get('complete'),'fault_case':d.get('fault_case'),
   'requested_rounds':d.get('requested_rounds'),'trace_complete':d.get('worker_before_runtime_done',{}).get('trace_complete'),
   'probe_sha256':d.get('probe_sha256')})
  worker=d.get('worker_before_runtime_done',{})
  if name=='tiny-q6-query':
   lines=d.get('probe_stdout_lines',[])
   rec=next((x[len('WORKER_FINISHED '):] for x in lines if x.startswith('WORKER_FINISHED ')),None)
   if rec:
    parsed=json.loads(rec);item['query_success']=parsed.get('query_success');item['correctness_success']=parsed.get('correctness_success');item['input_verification_success']=parsed.get('input_verification_success')
  if name=='warm-two-rounds':item.update({'worker_identity_same_across_rounds':d.get('worker_identity_same_across_rounds'),'helper_pid_same_across_rounds':d.get('helper_pid_same_across_rounds'),'sampler_clock_domains_distinct':d.get('sampler_clock_domains_distinct')})
 cases.append(item)
response=root/'cases/runtime-response/receipt.json'
response_row={'case':'runtime-response-serialization','receipt_present':response.is_file()}
if response.is_file():
 d=json.loads(response.read_text());response_row.update({'status':d.get('status'),'probe_status':d.get('probe',{}).get('status'),'scope':d.get('scope')})
cases.append(response_row)
report={'schema_version':1,'status':'RAW_CASE_SUMMARY_NOT_QUALIFICATION','admission_eligible':False,
 'combined_64_mib_qualified':False,'cases':cases,
 'interpretation':'Each scenario is a separate isolated container; the two-round warm case alone verifies same-worker/helper reuse. Synthetic query and fault cases are functional probes, not campaign outcomes.'}
(root/'protocol-suite-summary.json').write_text(json.dumps(report,indent=2,sort_keys=True)+'\n')
PY
exit "$suite_rc"
