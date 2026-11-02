#!/bin/bash
set -euo pipefail
umask 077
exec qemu-system-x86_64 \
  -machine q35 -accel tcg,thread=multi -cpu max -smp 2 -m 2G \
  -drive file='/Users/harshkashyap/Projects/Research/University of Edinburgh/Level2/research/experiments/lambda/granular-v3/capture-v10/evidence/qualification/repaired-instrument-linux-qualification-v1/actual-bootstrap-al2023-run001-work/fresh-overlay.qcow2',if=virtio,format=qcow2 \
  -drive file='/Users/harshkashyap/Projects/Research/University of Edinburgh/Level2/research/experiments/lambda/granular-v3/capture-v10/evidence/qualification/repaired-instrument-linux-qualification-v1/actual-bootstrap-al2023-run001-work/seed.iso',media=cdrom,readonly=on \
  -virtfs local,path='/Users/harshkashyap/Projects/Research/University of Edinburgh/Level2/research/experiments/lambda/granular-v3/capture-v10/evidence/qualification/repaired-instrument-linux-qualification-v1/actual-bootstrap-al2023-v2',mount_tag=qual-input,security_model=none,readonly=on \
  -virtfs local,path='/Users/harshkashyap/Projects/Research/University of Edinburgh/Level2/research/experiments/lambda/granular-v3/capture-v10/evidence/qualification/repaired-instrument-linux-qualification-v1/actual-bootstrap-al2023-bundle',mount_tag=qual-bundle,security_model=none,readonly=on \
  -virtfs local,path='/Users/harshkashyap/Projects/Research/University of Edinburgh/Level2/research/experiments/lambda/granular-v3/capture-v10/evidence/qualification/platform-group-allocation-v1/al2023-analysis/preflight-run009-work/input-images',mount_tag=qual-images,security_model=none,readonly=on \
  -virtfs local,path='/Users/harshkashyap/Projects/Research/University of Edinburgh/Level2/research/experiments/lambda/granular-v3/capture-v10/evidence/qualification/platform-group-allocation-v1/al2023-analysis/images/python312-overlay-run001',mount_tag=qual-overlay,security_model=none,readonly=on \
  -virtfs local,path='/Users/harshkashyap/Projects/Research/University of Edinburgh/Level2/research/experiments/lambda/granular-v3/capture-v10/evidence/qualification/repaired-instrument-linux-qualification-v1/actual-bootstrap-al2023-run001-work/tools',mount_tag=qual-tools,security_model=none,readonly=on \
  -virtfs local,path='/Users/harshkashyap/Projects/Research/University of Edinburgh/Level2/research/experiments/lambda/granular-v3/capture-v10/evidence/qualification/repaired-instrument-linux-qualification-v1/actual-bootstrap-al2023-run001-output',mount_tag=qual-output,security_model=none \
  -nic none -nographic -monitor none \
  -qmp unix:'/tmp/edinburgh-qual-full-bootstrap-25565e45feaf434ea7d53d7ac0e0c123.sock',server=on,wait=off \
  -serial file:'/Users/harshkashyap/Projects/Research/University of Edinburgh/Level2/research/experiments/lambda/granular-v3/capture-v10/evidence/qualification/repaired-instrument-linux-qualification-v1/actual-bootstrap-al2023-run001-work/serial.log'
