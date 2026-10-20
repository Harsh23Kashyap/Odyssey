#!/bin/bash
set -euo pipefail
umask 077

QUAL_DIR="$(cd "$(dirname "$0")" && pwd)"
WORK="${1:?usage: run-provision.sh WORK_DIR}"
test -f "$WORK/guest.qcow2"
test -f "$WORK/provision-seed.iso"
test -f "$WORK/tools/provision.sh"
QMP="$(cat "$WORK/provision-qmp-path.txt")"
case "$QMP" in /tmp/edinburgh-qual-*.sock) ;; *) exit 2 ;; esac

exec qemu-system-x86_64 \
  -machine q35 -accel tcg,thread=single -cpu max -smp 2 -m 2G \
  -drive "file=$WORK/guest.qcow2,if=virtio,format=qcow2" \
  -drive "file=$WORK/provision-seed.iso,media=cdrom,readonly=on" \
  -virtfs "local,path=$WORK/tools,mount_tag=qual-tools,security_model=none,readonly=on" \
  -qmp "unix:$QMP,server=on,wait=off" \
  -nic user -nographic -monitor none \
  -serial "file:$WORK/provision.serial.log"
