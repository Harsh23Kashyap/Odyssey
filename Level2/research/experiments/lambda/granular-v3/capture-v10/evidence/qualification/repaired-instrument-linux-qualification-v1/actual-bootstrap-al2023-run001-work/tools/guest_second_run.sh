#!/bin/bash
set -Eeuo pipefail
umask 077
INPUT=/mnt/qual-input; BUNDLE=/mnt/qual-bundle; OUTPUT=/mnt/qual-output
TOOLS=/mnt/qual-tools; IMAGES=/mnt/qual-images; OVERLAY=/mnt/qual-overlay
mkdir -p "$INPUT" "$BUNDLE" "$OUTPUT" "$TOOLS" "$IMAGES" "$OVERLAY"
mountpoint -q "$INPUT" || mount -t 9p -o trans=virtio,version=9p2000.L,ro qual-input "$INPUT"
mountpoint -q "$BUNDLE" || mount -t 9p -o trans=virtio,version=9p2000.L,ro qual-bundle "$BUNDLE"
mountpoint -q "$OUTPUT" || mount -t 9p -o trans=virtio,version=9p2000.L qual-output "$OUTPUT"
mountpoint -q "$TOOLS" || mount -t 9p -o trans=virtio,version=9p2000.L,ro qual-tools "$TOOLS"
mountpoint -q "$IMAGES" || mount -t 9p -o trans=virtio,version=9p2000.L,ro qual-images "$IMAGES"
mountpoint -q "$OVERLAY" || mount -t 9p -o trans=virtio,version=9p2000.L,ro qual-overlay "$OVERLAY"
test -e /var/lib/edinburgh-x86-qualification/test-done
set +e
python3 "$TOOLS/al2023_guest_runner.py" "$1" "$2" "$3"
rc=$?
set -e
sync
systemctl poweroff
exit "$rc"
