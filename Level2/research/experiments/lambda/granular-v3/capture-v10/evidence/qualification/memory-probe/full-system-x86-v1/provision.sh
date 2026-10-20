#!/bin/bash
set -Eeuo pipefail

IMAGE='python@sha256:2ed6491b93cd49272ee6de2b5a38440c3448360322c089fc23e370722d74179d'
TOOLS=/mnt/qual-tools
STATE=/var/lib/edinburgh-x86-qualification

mkdir -p "$TOOLS" "$STATE"
mountpoint -q "$TOOLS" || mount -t 9p -o trans=virtio,version=9p2000.L,ro qual-tools "$TOOLS"
install -m 0755 "$TOOLS/guest-run.sh" /usr/local/sbin/edinburgh-x86-qualification-run
install -m 0644 "$TOOLS/edinburgh-x86-qualification.service" /etc/systemd/system/edinburgh-x86-qualification.service
systemctl enable --now docker
docker pull --platform=linux/amd64 "$IMAGE"
docker image inspect "$IMAGE" > "$STATE/pinned-image-inspect.json"
python3 - "$STATE/pinned-image-inspect.json" "$IMAGE" <<'PY'
import json, sys
images = json.loads(open(sys.argv[1]).read())
if len(images) != 1 or sys.argv[2] not in (images[0].get("RepoDigests") or []):
    raise SystemExit("pinned Docker image digest was not present in inspect metadata")
PY
touch "$STATE/provisioned"
systemctl daemon-reload
systemctl enable edinburgh-x86-qualification.service
systemd-run --unit=edinburgh-qualification-provision-poweroff --on-active=45s /usr/bin/systemctl poweroff
