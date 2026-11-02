#!/bin/bash
set -Eeuo pipefail
SEED_DIR=${SEED_DIR:?cloud-init seed directory}
SEED_ISO=${SEED_ISO:?output seed ISO}
test -f "$SEED_DIR/user-data" && test -f "$SEED_DIR/meta-data"
test ! -e "$SEED_ISO"
/usr/bin/hdiutil makehybrid -o "$SEED_ISO" -iso -joliet -default-volume-name CIDATA "$SEED_DIR"
/usr/bin/shasum -a 256 "$SEED_ISO" > "$SEED_ISO.sha256"
