#!/bin/bash
set -Eeuo pipefail

STATE=/var/lib/edinburgh-x86-qualification
INPUT_MNT=/mnt/qual-input
OUTPUT_MNT=/mnt/qual-output
IMAGE='python@sha256:2ed6491b93cd49272ee6de2b5a38440c3448360322c089fc23e370722d74179d'
BUNDLE="$STATE/bundle/qualification-host-v1"
RESULTS="$STATE/results"
RUN_ID="x86-tcg-$(date -u +%Y%m%dT%H%M%SZ)"
OVERALL=0

mkdir -p "$INPUT_MNT" "$OUTPUT_MNT" "$STATE/bundle" "$RESULTS"
mountpoint -q "$INPUT_MNT" || mount -t 9p -o trans=virtio,version=9p2000.L,ro qual-input "$INPUT_MNT"
mountpoint -q "$OUTPUT_MNT" || mount -t 9p -o trans=virtio,version=9p2000.L qual-output "$OUTPUT_MNT"
test ! -e "$OUTPUT_MNT/$RUN_ID.tar.gz" && test ! -e "$OUTPUT_MNT/$RUN_ID.receipt.json" \
  || { echo "run output already exists: $RUN_ID" >&2; exit 2; }
exec >> "$RESULTS/guest-run.log" 2>&1

finish() {
  rc=$?
  trap - EXIT
  set +e
  printf 'exit_code\t%s\n' "$rc" > "$RESULTS/guest-exit-status.tsv"
  exec >/dev/null 2>&1
  find "$RESULTS" -type f ! -name artifact-hashes.tsv -print0 \
    | sort -z | xargs -0 sha256sum > "$RESULTS/artifact-hashes.tsv"
  sync
  partial="$OUTPUT_MNT/$RUN_ID.tar.gz.partial"
  final="$OUTPUT_MNT/$RUN_ID.tar.gz"
  receipt_tmp="$OUTPUT_MNT/$RUN_ID.receipt.json.partial"
  receipt="$OUTPUT_MNT/$RUN_ID.receipt.json"
  archive_path="$partial"
  archive_status=ARCHIVE_FAILED
  if tar -C "$RESULTS" -czf "$partial" . && mv "$partial" "$final"; then
    archive_path="$final"
    archive_status=RESULTS_ARCHIVED
  else
    rc=1
  fi
  python3 - "$archive_path" "$receipt_tmp" "$rc" "$archive_status" <<'PY'
import hashlib, json, pathlib, sys
archive = pathlib.Path(sys.argv[1])
if archive.is_file():
    with archive.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    size = archive.stat().st_size
else:
    digest = None
    size = None
receipt = {
    "schema_version": 1,
    "status": ("ARCHIVE_FAILED" if sys.argv[4] == "ARCHIVE_FAILED" else
               ("RESULTS_ARCHIVED" if int(sys.argv[3]) == 0 else "RESULTS_ARCHIVED_WITH_FAILURE")),
    "archive": archive.name if size is not None else None,
    "archive_bytes": size,
    "archive_sha256": digest,
    "guest_exit_code": int(sys.argv[3]),
    "scope": "QEMU TCG x86_64 Linux functional fixtures; not native performance or combined 64 MiB telemetry qualification",
}
pathlib.Path(sys.argv[2]).write_text(json.dumps(receipt, indent=2) + "\n")
PY
  mv "$receipt_tmp" "$receipt"
  sync
  touch "$STATE/test-done"
  systemctl poweroff
  exit "$rc"
}
trap finish EXIT

echo "run_id=$RUN_ID"
uname -a
cat /etc/os-release
docker version
docker image inspect "$IMAGE"
test "$(uname -m)" = x86_64
docker image inspect "$IMAGE" >/dev/null

rm -rf "$BUNDLE"
mkdir -p "$BUNDLE"
cp -a "$INPUT_MNT/qualification-host-v1/." "$BUNDLE/"
if [ -d "$INPUT_MNT/supplemental" ]; then
  rm -rf "$STATE/bundle/supplemental"
  mkdir -p "$STATE/bundle/supplemental"
  cp -a "$INPUT_MNT/supplemental/." "$STATE/bundle/supplemental/"
fi
python3 - "$BUNDLE" <<'PY'
import hashlib, json, pathlib, sys
root = pathlib.Path(sys.argv[1]).resolve(strict=True)
manifest = json.loads((root / "selected-files.sha256.json").read_text())
for item in manifest["files"]:
    path = (root / item["path"]).resolve(strict=True)
    path.relative_to(root)
    if path.is_symlink() or not path.is_file():
        raise SystemExit(f"unexpected bundle member: {item['path']}")
    if path.stat().st_size != item["bytes"] or hashlib.sha256(path.read_bytes()).hexdigest() != item["sha256"]:
        raise SystemExit(f"bundle member hash mismatch: {item['path']}")
PY

# 9p copies preserve the macOS numeric owner and restrictive 0700 mode.
# The cap-drop=ALL fixture cannot use DAC override. Normalize guest-only copies
# after content verification; never mutate the immutable host input share.
chown -R 0:0 "$BUNDLE"
if [ -d "$STATE/bundle/supplemental" ]; then chown -R 0:0 "$STATE/bundle/supplemental"; fi
chmod 0755 "$BUNDLE/binaries/"*
if [ -d "$STATE/bundle/supplemental" ]; then
  chmod 0755 "$STATE/bundle/supplemental/rlimit-witness-x86_64" \
    "$STATE/bundle/supplemental/heap_qualify-x86_64"
fi

SRC="$BUNDLE/source"
BIN="$BUNDLE/binaries"
PYTHON=python3
RUNNER="$SRC/python/native_remote_trace_runner.py"
cp "$INPUT_MNT/host-inputs.txt" "$RESULTS/host-inputs.txt"
sha256sum /usr/local/sbin/edinburgh-x86-qualification-run \
  /etc/systemd/system/edinburgh-x86-qualification.service \
  > "$RESULTS/guest-installed-wrapper-hashes.txt"

run_case() {
  name=$1
  shift
  printf 'STARTED\t%s\n' "$name" >> "$RESULTS/cases.tsv"
  set +e
  "$@" > "$RESULTS/$name.stdout.log" 2> "$RESULTS/$name.stderr.log"
  rc=$?
  set -e
  printf '%s\t%s\n' "$name" "$rc" >> "$RESULTS/cases.tsv"
  if [ "$rc" -ne 0 ]; then OVERALL=1; fi
  return 0
}

BASE_ARGS=(--architecture amd64 --image "$IMAGE" \
  --extension "$BIN/telemetry-extension" \
  --launcher "$BIN/telemetry-limit-launcher")

run_case remote-warm-2 "$PYTHON" "$RUNNER" "${BASE_ARGS[@]}" \
  --probe "$BIN/remote-trace-probe" --rounds 2 --output "$RESULTS/remote-warm-2"
run_case remote-query-q6 "$PYTHON" "$RUNNER" "${BASE_ARGS[@]}" \
  --probe "$BIN/remote-query-probe" --rounds 1 --output "$RESULTS/remote-query-q6"
if [ -f "$RESULTS/remote-query-q6/runtime-receipt.json" ] \
  && grep -q '"status": "SUCCEEDED"' "$RESULTS/remote-query-q6/runtime-receipt.json"; then
  run_case remote-query-q6-audit "$PYTHON" "$SRC/python/audit_native_query.py" "$RESULTS/remote-query-q6"
else
  printf 'remote-query-q6-audit\tSKIPPED_RUN_FAILED\n' >> "$RESULTS/cases.tsv"
  OVERALL=1
fi
run_case remote-fault-sink "$PYTHON" "$RUNNER" "${BASE_ARGS[@]}" \
  --probe "$BIN/remote-trace-probe" --rounds 1 --fault-case collector_sink_failure \
  --output "$RESULTS/remote-fault-sink"
run_case remote-fault-trace-cap "$PYTHON" "$RUNNER" "${BASE_ARGS[@]}" \
  --probe "$BIN/remote-trace-probe" --rounds 1 --fault-case trace_cap \
  --output "$RESULTS/remote-fault-trace-cap"
mkdir -p "$RESULTS/runtime-response"
run_case runtime-response docker run --rm --pull=never --platform=linux/amd64 \
  --network=none --read-only --memory=192m --memory-swap=192m --cpus=2 \
  --pids-limit=96 --cap-drop=ALL --security-opt=no-new-privileges \
  --user "$(id -u):$(id -g)" \
  --tmpfs /tmp:rw,nosuid,nodev,size=96m \
  --env PYTHONDONTWRITEBYTECODE=1 \
  --mount "type=bind,src=$SRC,dst=/sources,readonly" \
  --mount "type=bind,src=$BIN/runtime-response-probe,dst=/input/runtime-response-probe,readonly" \
  --mount "type=bind,src=$RESULTS/runtime-response,dst=/output" \
  "$IMAGE" python3 /sources/python/runtime_response_fixture.py \
  --binary /input/runtime-response-probe --source-root /sources --output /output/fixture

SUPPLEMENTAL="$BUNDLE/../supplemental"
SUPPLEMENTAL_MANIFEST="$SUPPLEMENTAL/supplemental-manifest.json"
if [ -f "$SUPPLEMENTAL_MANIFEST" ]; then
  if python3 - "$SUPPLEMENTAL" "$SUPPLEMENTAL_MANIFEST" <<'PY'
import hashlib, json, pathlib, sys
root = pathlib.Path(sys.argv[1]).resolve(strict=True)
manifest = json.loads(pathlib.Path(sys.argv[2]).read_text())
files = manifest.get("files")
required = {"rlimit-witness-x86_64", "heap_qualify-x86_64"}
if not isinstance(files, dict) or not required.issubset(files):
    raise SystemExit("supplemental manifest lacks required binaries")
for name, identity in files.items():
    path = (root / name).resolve(strict=True)
    path.relative_to(root)
    if path.is_symlink() or not path.is_file():
        raise SystemExit(f"unexpected supplemental member: {name}")
    if path.stat().st_size != identity["bytes"] or hashlib.sha256(path.read_bytes()).hexdigest() != identity["sha256"]:
        raise SystemExit(f"supplemental member hash mismatch: {name}")
PY
  then
    run_case supplemental-rlimit-witness docker run --rm --pull=never --platform=linux/amd64 \
      --network=none --read-only --memory=128m --memory-swap=128m --cpus=1 \
      --pids-limit=64 --cap-drop=ALL --security-opt=no-new-privileges \
      --tmpfs /tmp:rw,nosuid,nodev,size=32m \
      --mount "type=bind,src=$BIN/telemetry-limit-launcher,dst=/input/telemetry-limit-launcher,readonly" \
      --mount "type=bind,src=$SUPPLEMENTAL/rlimit-witness-x86_64,dst=/opt/granular-telemetry/telemetry-extension,readonly" \
      --entrypoint /input/telemetry-limit-launcher "$IMAGE"
    run_case supplemental-fixed-heap-16m docker run --rm --pull=never --platform=linux/amd64 \
      --network=none --read-only --memory=128m --memory-swap=128m --cpus=1 \
      --pids-limit=64 --cap-drop=ALL --security-opt=no-new-privileges \
      --tmpfs /tmp:rw,nosuid,nodev,size=32m \
      --mount "type=bind,src=$SUPPLEMENTAL/heap_qualify-x86_64,dst=/input/heap_qualify-x86_64,readonly" \
      --entrypoint /input/heap_qualify-x86_64 "$IMAGE" --run
  else
    printf 'supplemental-rlimit-witness\tSKIPPED_INVALID_HASH_INVENTORY\n' >> "$RESULTS/cases.tsv"
    printf 'supplemental-fixed-heap-16m\tSKIPPED_INVALID_HASH_INVENTORY\n' >> "$RESULTS/cases.tsv"
    printf 'supplementals_skipped_count\t2\n' >> "$RESULTS/cases.tsv"
  fi
else
  printf 'supplemental-rlimit-witness\tSKIPPED_NO_HASH_INVENTORY\n' >> "$RESULTS/cases.tsv"
  printf 'supplemental-fixed-heap-16m\tSKIPPED_NO_HASH_INVENTORY\n' >> "$RESULTS/cases.tsv"
  printf 'supplementals_skipped_count\t2\n' >> "$RESULTS/cases.tsv"
fi

printf 'overall_candidate_status\t%s\n' "$([ "$OVERALL" -eq 0 ] && echo ALL_CASES_SUCCEEDED || echo CASE_FAILURES)" \
  >> "$RESULTS/cases.tsv"
exit "$OVERALL"
