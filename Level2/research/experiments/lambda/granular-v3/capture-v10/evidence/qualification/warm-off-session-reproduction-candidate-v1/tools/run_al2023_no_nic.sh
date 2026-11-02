#!/bin/bash
set -Eeuo pipefail
umask 077
VM_DISK=${1:?usage: run_al2023_no_nic.sh VM_DISK SEED_ISO IMAGE_ROOT PYTHON_OVERLAY CANDIDATE DIAGNOSTIC TOOLS OUTPUT QMP_SOCKET SERIAL_LOG}
SEED_ISO=${2:?missing seed ISO}
IMAGE_ROOT=${3:?missing pinned AL2023 image root}
PYTHON_OVERLAY=${4:?missing pinned Python overlay}
CANDIDATE=${5:?missing unchanged warm20-run011 candidate}
DIAGNOSTIC=${6:?missing warm-off diagnostic packet}
TOOLS=${7:?missing no-NIC guest tools}
OUTPUT=${8:?missing unique output directory}
QMP_SOCKET=${9:?missing unique QMP socket path}
SERIAL_LOG=${10:?missing unique serial log path}
exec qemu-system-x86_64 \
  -machine q35 -accel tcg,thread=multi -cpu max -smp 2 -m 2G -snapshot \
  -drive "file=$VM_DISK,if=virtio,format=qcow2" \
  -drive "file=$SEED_ISO,media=cdrom,readonly=on" \
  -virtfs "local,path=$IMAGE_ROOT,mount_tag=qual-images,security_model=none,readonly=on" \
  -virtfs "local,path=$PYTHON_OVERLAY,mount_tag=qual-overlay,security_model=none,readonly=on" \
  -virtfs "local,path=$CANDIDATE,mount_tag=qual-candidate,security_model=none,readonly=on" \
  -virtfs "local,path=$TOOLS,mount_tag=qual-tools,security_model=none,readonly=on" \
  -virtfs "local,path=$DIAGNOSTIC,mount_tag=qual-diagnostic,security_model=none,readonly=on" \
  -virtfs "local,path=$OUTPUT,mount_tag=qual-output,security_model=none" \
  -nic none -nographic -monitor none -qmp "unix:$QMP_SOCKET,server=on,wait=off" \
  -serial "file:$SERIAL_LOG"
