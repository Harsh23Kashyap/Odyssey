#!/bin/bash
set -euo pipefail
umask 077

QUAL_DIR="$(cd "$(dirname "$0")" && pwd)"
CAPTURE="$(cd "$QUAL_DIR/../../../../" && pwd)"
WORK="${1:-$QUAL_DIR/run-001}"
ARCHIVE="${QUAL_BUNDLE_ARCHIVE:-$CAPTURE/evidence/build/qualification-host-v1/qualification-host-v1.tar.gz}"
DOWNLOADS="$QUAL_DIR/downloads-001"
EXPECTED_BUNDLE_SHA="${QUAL_BUNDLE_SHA256:-528a452387f05107b386820b73d67586226835c65723553d73239aaa95f6e799}"
BUNDLE_ROOT="${QUAL_BUNDLE_ROOT:-qualification-host-v1}"
EXPECTED_IMAGE_SHA=04e8f2461a16a44e78a370284471f29616cdd9baf1893df25807b71f985b6c94

test ! -e "$WORK" || { echo "Run path already exists: $WORK" >&2; exit 2; }
command -v qemu-system-x86_64 >/dev/null
command -v qemu-img >/dev/null
command -v hdiutil >/dev/null
command -v curl >/dev/null
command -v python3 >/dev/null
test -f "$ARCHIVE"
test -f "$DOWNLOADS/SHA256SUMS"
test -f "$DOWNLOADS/noble-server-cloudimg-amd64.img"
mkdir -p "$WORK/input" "$WORK/output" "$WORK/seed" "$WORK/tools"
for name in prepare-host.sh run-provision.sh provision.sh guest-run.sh vm_guard.py provision-user-data.yaml provision-meta-data.yaml edinburgh-x86-qualification.service; do
  cp "$QUAL_DIR/$name" "$WORK/tools/$name"
done
QMP_ID="$(python3 -c 'import uuid; print(uuid.uuid4().hex)')"
QMP_PROVISION="/tmp/edinburgh-qual-$QMP_ID-provision.sock"
QMP_OFFLINE="/tmp/edinburgh-qual-$QMP_ID-offline.sock"
printf '%s\n' "$QMP_PROVISION" > "$WORK/provision-qmp-path.txt"
printf '%s\n' "$QMP_OFFLINE" > "$WORK/offline-qmp-path.txt"

ACTUAL_BUNDLE_SHA="$(shasum -a 256 "$ARCHIVE" | awk '{print $1}')"
test "$ACTUAL_BUNDLE_SHA" = "$EXPECTED_BUNDLE_SHA" || {
  echo "Qualification bundle digest mismatch" >&2; exit 3;
}
python3 - "$ARCHIVE" "$WORK/input" "$BUNDLE_ROOT" <<'PY'
import re, sys, tarfile
from pathlib import PurePosixPath
expected_root = sys.argv[3]
if not re.fullmatch(r"[A-Za-z0-9_-]+", expected_root):
    raise SystemExit("invalid explicitly pinned bundle root")
with tarfile.open(sys.argv[1], "r:gz") as archive:
    members = archive.getmembers()
    total = 0
    for member in members:
        path = PurePosixPath(member.name)
        if path.is_absolute() or ".." in path.parts or not path.parts or path.parts[0] != expected_root:
            raise SystemExit(f"unsafe bundle path: {member.name}")
        if not (member.isfile() or member.isdir()):
            raise SystemExit(f"unsupported bundle entry: {member.name}")
        total += member.size
        if total > 350 * 1024 * 1024:
            raise SystemExit("bundle expands beyond 350 MiB")
    archive.extractall(sys.argv[2])
PY
if [ "$BUNDLE_ROOT" != qualification-host-v1 ]; then
  mv "$WORK/input/$BUNDLE_ROOT" "$WORK/input/qualification-host-v1"
fi

python3 - "$WORK/input/qualification-host-v1" <<'PY'
import hashlib, json, pathlib, sys
root = pathlib.Path(sys.argv[1]).resolve(strict=True)
manifest = json.loads((root / "selected-files.sha256.json").read_text())
for item in manifest["files"]:
    path = (root / item["path"]).resolve(strict=True)
    path.relative_to(root)
    if path.is_symlink() or not path.is_file():
        raise SystemExit(f"unexpected bundle file type: {item['path']}")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if path.stat().st_size != item["bytes"] or digest != item["sha256"]:
        raise SystemExit(f"bundle member mismatch: {item['path']}")
PY

SUPPLEMENTAL="$WORK/input/supplemental"
mkdir -p "$SUPPLEMENTAL"
WITNESS="$CAPTURE/evidence/qualification/memory-probe/native-rlimit-witness-v1/input/rlimit-witness-x86_64"
HEAP="$CAPTURE/evidence/qualification/memory-probe/fixed-heap-production16-v1/input/heap_qualify-x86_64"
if [ -f "$WITNESS" ] && [ -f "$HEAP" ]; then
  cp "$WITNESS" "$SUPPLEMENTAL/rlimit-witness-x86_64"
  cp "$HEAP" "$SUPPLEMENTAL/heap_qualify-x86_64"
  cp "$CAPTURE/evidence/qualification/memory-probe/native-rlimit-witness-v1/build-and-run-receipt.json" \
    "$SUPPLEMENTAL/rlimit-witness-build-receipt.json"
  cp "$CAPTURE/evidence/qualification/memory-probe/fixed-heap-production16-v1/build-and-run-receipt.json" \
    "$SUPPLEMENTAL/fixed-heap-build-receipt.json"
  python3 - "$SUPPLEMENTAL" <<'PY'
import hashlib, json, pathlib, sys
root = pathlib.Path(sys.argv[1])
expected = {
    "rlimit-witness-x86_64": (44592, "ebd173b323937fa34a180d3fe3e1d0e98ce1c1a0cc38c63747f4172642caa007"),
    "heap_qualify-x86_64": (407240, "831edcfdb2b3448c968809441f14eb5d9cc68a052eea312dd6734edbd4e9d926"),
}
files = {}
for name, (size, digest) in expected.items():
    path = root / name
    actual = hashlib.sha256(path.read_bytes()).hexdigest()
    if path.stat().st_size != size or actual != digest:
        raise SystemExit(f"supplemental binary identity mismatch: {name}")
    files[name] = {"bytes": size, "sha256": digest}
for name in ("rlimit-witness-build-receipt.json", "fixed-heap-build-receipt.json"):
    path = root / name
    files[name] = {"bytes": path.stat().st_size,
                   "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
(root / "supplemental-manifest.json").write_text(json.dumps({
    "schema_version": 1,
    "scope": "supplemental mechanism witnesses only; not combined telemetry qualification",
    "files": files,
}, indent=2) + "\n")
PY
fi

QEMU_DEVICES="$(qemu-system-x86_64 -device help 2>&1)"
if ! grep -q 'virtio-9p' <<< "$QEMU_DEVICES"; then
  echo "QEMU build lacks virtio-9p support" >&2; exit 4
fi

SUMS_IMAGE_SHA="$(awk '$2 == "*noble-server-cloudimg-amd64.img" {print $1}' "$DOWNLOADS/SHA256SUMS")"
test "$SUMS_IMAGE_SHA" = "$EXPECTED_IMAGE_SHA" || { echo "Unexpected official Ubuntu checksum-list entry" >&2; exit 5; }
ACTUAL_IMAGE_SHA="$(shasum -a 256 "$DOWNLOADS/noble-server-cloudimg-amd64.img" | awk '{print $1}')"
test "$ACTUAL_IMAGE_SHA" = "$EXPECTED_IMAGE_SHA" || { echo "Ubuntu image checksum mismatch" >&2; exit 6; }

cp "$WORK/tools/provision-user-data.yaml" "$WORK/seed/user-data"
cp "$WORK/tools/provision-meta-data.yaml" "$WORK/seed/meta-data"
hdiutil makehybrid -o "$WORK/provision-seed.iso" -iso -joliet \
  -default-volume-name CIDATA "$WORK/seed"
qemu-img create -f qcow2 -F qcow2 -b "$DOWNLOADS/noble-server-cloudimg-amd64.img" \
  "$WORK/guest.qcow2" 16G
qemu-img create -f qcow2 -F qcow2 -b "$WORK/guest.qcow2" \
  "$WORK/offline-run.qcow2" 16G
cat > "$WORK/run-offline.sh" <<EOF
#!/bin/bash
set -euo pipefail
umask 077
exec qemu-system-x86_64 \\
  -machine q35 -accel tcg,thread=single -cpu max -smp 2 -m 2G \\
  -drive file='$WORK/offline-run.qcow2',if=virtio,format=qcow2 \\
  -drive file='$WORK/provision-seed.iso',media=cdrom,readonly=on \\
  -virtfs local,path='$WORK/input',mount_tag=qual-input,security_model=none,readonly=on \\
  -virtfs local,path='$WORK/output',mount_tag=qual-output,security_model=none \\
  -nic none -nographic -monitor none \\
  -qmp unix:'$QMP_OFFLINE',server=on,wait=off \\
  -serial file:'$WORK/offline-run.serial.log'
EOF
chmod +x "$WORK/run-offline.sh"

{
  echo "bundle_archive=$ARCHIVE"
  echo "bundle_archive_root=$BUNDLE_ROOT"
  echo "bundle_extracted_root=qualification-host-v1"
  echo "bundle_expected_sha256=$EXPECTED_BUNDLE_SHA"
  echo "bundle_sha256=$ACTUAL_BUNDLE_SHA"
  echo "ubuntu_sha256s_url=https://cloud-images.ubuntu.com/noble/20261017/SHA256SUMS"
  echo "ubuntu_image_url=https://cloud-images.ubuntu.com/noble/20261017/noble-server-cloudimg-amd64.img"
  echo "ubuntu_image_sha256=$ACTUAL_IMAGE_SHA"
  echo "ubuntu_sha256s_file_sha256=$(shasum -a 256 "$DOWNLOADS/SHA256SUMS" | awk '{print $1}')"
  echo "ubuntu_image_path=$DOWNLOADS/noble-server-cloudimg-amd64.img"
  echo "supplemental_manifest_present=$([ -f "$SUPPLEMENTAL/supplemental-manifest.json" ] && echo true || echo false)"
  qemu-system-x86_64 --version | head -n 1
  qemu-img --version | head -n 1
  echo "provisioning_qemu_command=bash $QUAL_DIR/run-provision.sh $WORK"
  echo "offline_qemu_command=$WORK/run-offline.sh"
  shasum -a 256 "$WORK/tools/run-provision.sh" "$WORK/tools/provision.sh" \
    "$WORK/tools/guest-run.sh" "$WORK/tools/edinburgh-x86-qualification.service" \
    "$WORK/tools/prepare-host.sh" "$WORK/tools/vm_guard.py" \
    "$WORK/tools/provision-user-data.yaml" "$WORK/tools/provision-meta-data.yaml" \
    "$WORK/run-offline.sh"
} > "$WORK/host-inputs.txt"
cp "$WORK/host-inputs.txt" "$WORK/input/host-inputs.txt"

cat <<EOF
Prepared run inputs at: $WORK
Provisioning boot (outbound user-mode NAT; no host forwarding):
bash '$QUAL_DIR/run-provision.sh' '$WORK'

After the provision VM powers off, start the offline tests with:
$WORK/run-offline.sh
EOF
