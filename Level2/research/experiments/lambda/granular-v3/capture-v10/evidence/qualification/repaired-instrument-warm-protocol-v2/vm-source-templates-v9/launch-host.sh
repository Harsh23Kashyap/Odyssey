#!/bin/bash
set -Eeuo pipefail
umask 077
export PATH=/opt/homebrew/bin:/usr/bin:/bin
WORK=${WORK:?private per-scenario workdir}
ROOT=${ROOT:?capture-v10 root}
PARENT=${PARENT_QCOW:?pinned Linux ancestor}
SEED=${SEED_ISO:?generated cloud-init seed}
IMAGE=${IMAGE_ROOT:?pinned AL2023 image directory}
OVERLAY=${PYTHON_OVERLAY:?pinned Python 3.12 overlay}
CANDIDATE=${CURRENT_CANDIDATE:?staged current helper/launcher}
INPUT=${CURRENT_INPUT:?staged current protocol fixture and frozen sources}
TOOLS=${TOOLS:?reviewed launch tools}
OUTPUT=${OUTPUT:?unique output directory}
QMP=${QMP_SOCKET:?unique QMP socket}
SERIAL=${SERIAL_LOG:?unique serial log}
test -d "$WORK" && test -d "$IMAGE" && test -d "$OVERLAY" && test -d "$CANDIDATE" && test -d "$INPUT" && test -d "$TOOLS" && test -d "$OUTPUT"
python3 - "$ROOT" "$WORK" "$OUTPUT" <<'PYFS'
import os,pathlib,sys
root=pathlib.Path(sys.argv[1]).resolve(strict=True)
for raw in sys.argv[2:]:
 p=pathlib.Path(raw).resolve(strict=True)
 if root not in p.parents or os.stat(p).st_dev!=os.stat(root).st_dev: raise SystemExit("work/output must be under root on same guarded filesystem")
PYFS
free=$(python3 -c 'import shutil,sys;print(shutil.disk_usage(sys.argv[1]).free)' "$ROOT")
test "$free" -ge $((51539607552 + 3*1024*1024*1024))
test "$(shasum -a 256 "$PARENT" | awk '{print $1}')" = 5a0a0321726472b76b64b16ec20838cf5d7410a1fbcf863e8719bbfbb831c5d7
test ! -e "$WORK/private-child.qcow2"
printf '%s
' "$QMP" > "$WORK/qmp-path.txt"
qemu-img create -f qcow2 -F qcow2 -b "$PARENT" "$WORK/private-child.qcow2" 16G
set +e
python3 "$TOOLS/storage_guard.py" --work "$WORK" --root "$ROOT" --floor-bytes 51539607552 --start-headroom-bytes 1073741824 --stop-headroom-bytes 536870912 --poll-ms 100 --receipt "$WORK/storage-guard-receipt.json" --cancel-receipt "$WORK/storage-cancel-receipt.json" --stdout "$WORK/storage-guard.stdout.log" --stderr "$WORK/storage-guard.stderr.log" -- /usr/bin/caffeinate -i python3 "$TOOLS/vm_guard.py" --phase repaired-instrument-warm-protocol --work "$WORK" --max-seconds 1800 --qmp-path-file "$WORK/qmp-path.txt" -- bash "$TOOLS/run_al2023_no_nic.sh" "$WORK/private-child.qcow2" "$SEED" "$IMAGE" "$OVERLAY" "$CANDIDATE" "$INPUT" "$TOOLS" "$OUTPUT" "$QMP" "$SERIAL"
status=$?
if ! shasum -a 256 "$PARENT" | awk '{exit !($1=="5a0a0321726472b76b64b16ec20838cf5d7410a1fbcf863e8719bbfbb831c5d7")}'; then exit 91; fi
exit "$status"
