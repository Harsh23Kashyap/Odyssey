#!/bin/bash
set -Eeuo pipefail
umask 077
exec bash /mnt/qual-tools/guest_al2023_warmoff_diagnostic_v1.sh \
  /mnt/qual-images \
  /mnt/qual-overlay \
  44773d5ce97f8f5c015d5ba75a4b1f5d52fdb5796d092081c06f1ed97f02ca04 \
  /mnt/qual-candidate \
  /mnt/qual-output/warm-off-run001 \
  /mnt/qual-diagnostic
