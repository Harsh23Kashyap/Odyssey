#!/usr/bin/env python3
"""Recover and verify a pinned image archive without a Docker daemon.

This helper resolves an explicitly digest-pinned AWS Lambda ECR Public image,
selects linux/amd64, pulls it into go-containerregistry's legacy Docker-load
archive format, then verifies the archived config and each uncompressed layer
against the selected registry manifest. It never invokes Docker, writes only
new output paths, and does not extract archive members to the filesystem.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time


ALLOWED_IMAGE = re.compile(r"^public\.ecr\.aws/lambda/(?:provided|python)@sha256:[0-9a-f]{64}$")
CRANE_MODULE = "github.com/google/go-containerregistry/cmd/crane"
CRANE_VERSION = "v0.20.3"
CRANE_ORIGIN_HASH = "c4dd792fa06c1f8b780ad90c8ab4f38b4eac05bd"
PINNED_CRANE_SHA256 = "f1048805290147a3ce05de021e784230e92ae7b40fc553d764851699e1de0ee5"
METADATA_TIMEOUT_SECONDS = 90
PULL_TIMEOUT_SECONDS = 600
MAX_TAR_BYTES = 512 * 1024 * 1024
MAX_JSON_BYTES = 8 * 1024 * 1024
MAX_TAR_MEMBERS = 100_000
HEX64 = re.compile(r"^[0-9a-f]{64}$")


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def digest_hex(value: object, field: str) -> str:
    if not isinstance(value, str) or not value.startswith("sha256:"):
        raise ValueError(f"invalid SHA-256 digest field: {field}")
    result = value.removeprefix("sha256:")
    if not HEX64.fullmatch(result):
        raise ValueError(f"invalid SHA-256 digest field: {field}")
    return result


def run_json(argv: list[str], *, cwd: Path, env: dict[str, str]) -> tuple[dict, str]:
    result = subprocess.run(argv, cwd=cwd, env=env, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, check=False, timeout=METADATA_TIMEOUT_SECONDS)
    if result.returncode != 0:
        # Preserve only the executable/arguments and return code; stderr may
        # contain registry authentication details and is deliberately omitted.
        raise RuntimeError(f"command failed (exit {result.returncode}): {argv!r}")
    if len(result.stdout) > MAX_JSON_BYTES:
        raise ValueError(f"command output exceeds {MAX_JSON_BYTES} bytes: {argv[0]}")
    parsed = json.loads(result.stdout)
    if not isinstance(parsed, dict):
        raise ValueError(f"expected JSON object from {argv[0]}")
    return parsed, result.stdout.decode("utf-8")


def run_text(argv: list[str], *, cwd: Path, env: dict[str, str]) -> str:
    result = subprocess.run(argv, cwd=cwd, env=env, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, check=False, timeout=METADATA_TIMEOUT_SECONDS)
    if result.returncode != 0:
        raise RuntimeError(f"command failed (exit {result.returncode}): {argv!r}")
    if len(result.stdout) > 4096:
        raise ValueError(f"command output unexpectedly large: {argv[0]}")
    return result.stdout.decode("utf-8").strip()


def check_paths(output: Path, receipt: Path) -> None:
    for path in (output, receipt):
        if path.exists() or path.is_symlink():
            raise FileExistsError(f"refusing to overwrite existing output: {path}")
        path.parent.mkdir(parents=True, exist_ok=True)
    if output.resolve() == receipt.resolve():
        raise ValueError("archive and receipt paths must differ")


def publish_new_file(temporary: Path, final: Path) -> None:
    """Atomically publish without replacing a concurrently-created path."""
    os.link(temporary, final)
    temporary.unlink()


def select_amd64(root_manifest: dict, root_digest: str, platform_digest: str) -> None:
    manifests = root_manifest.get("manifests")
    if manifests is None:
        if platform_digest != root_digest:
            raise ValueError("platform digest differs from single-image root digest")
        return
    if not isinstance(manifests, list):
        raise ValueError("root image index has malformed manifests")
    matches = []
    for row in manifests:
        if not isinstance(row, dict):
            continue
        platform = row.get("platform")
        if isinstance(platform, dict) and platform.get("os") == "linux" and platform.get("architecture") == "amd64":
            matches.append(row)
    if len(matches) != 1:
        raise ValueError(f"expected one linux/amd64 image in index, found {len(matches)}")
    if digest_hex(matches[0].get("digest"), "root index linux/amd64 descriptor") != platform_digest:
        raise ValueError("selected platform digest does not match root index descriptor")


def hash_member(stream, size: int) -> tuple[str, int]:
    h = hashlib.sha256()
    seen = 0
    while True:
        block = stream.read(1024 * 1024)
        if not block:
            break
        seen += len(block)
        if seen > size:
            raise ValueError("tar member exceeds declared size")
        h.update(block)
    if seen != size:
        raise ValueError("tar member length differs from its header")
    return h.hexdigest(), seen


def parse_small_member(tf: tarfile.TarFile, member: tarfile.TarInfo, cap: int) -> bytes:
    if member.size > cap:
        raise ValueError(f"tar metadata member exceeds {cap} bytes: {member.name}")
    f = tf.extractfile(member)
    if f is None:
        raise ValueError(f"cannot read tar metadata member: {member.name}")
    data = f.read(cap + 1)
    if len(data) != member.size:
        raise ValueError(f"tar metadata member size mismatch: {member.name}")
    return data


def verify_tar(path: Path, root_digest: str, platform_digest: str,
               platform_manifest: dict) -> dict:
    if path.stat().st_size > MAX_TAR_BYTES:
        raise ValueError(f"archive exceeds {MAX_TAR_BYTES} byte cap")
    expected_config = digest_hex(platform_manifest.get("config", {}).get("digest"), "manifest.config.digest")
    expected_layers = platform_manifest.get("layers")
    if not isinstance(expected_layers, list):
        raise ValueError("selected platform manifest has no layer array")

    config_data = None
    archive_manifest_data = None
    repositories_found = False
    layer_hashes: dict[str, tuple[str, int]] = {}
    seen_names: set[str] = set()
    members_seen = 0
    with tarfile.open(path, mode="r|*") as tf:
        for member in tf:
            members_seen += 1
            if members_seen > MAX_TAR_MEMBERS:
                raise ValueError(f"archive exceeds member count cap {MAX_TAR_MEMBERS}")
            name = member.name
            pure = PurePosixPath(name)
            if pure.is_absolute() or ".." in pure.parts or "\\" in name or not name:
                raise ValueError(f"unsafe archive member path: {name!r}")
            if name in seen_names:
                raise ValueError(f"duplicate archive member: {name}")
            seen_names.add(name)
            if not member.isfile():
                raise ValueError(f"unexpected non-file in image archive: {name}")
            if name == "manifest.json":
                archive_manifest_data = parse_small_member(tf, member, MAX_JSON_BYTES)
            elif name == "repositories":
                repositories_found = True
                parse_small_member(tf, member, MAX_JSON_BYTES)
            elif name == f"{expected_config}.json":
                config_data = parse_small_member(tf, member, MAX_JSON_BYTES)
            elif name.endswith("/layer.tar"):
                f = tf.extractfile(member)
                if f is None:
                    raise ValueError(f"cannot read layer member: {name}")
                layer_hashes[name] = hash_member(f, member.size)
            else:
                # Legacy archives include each layer's json and VERSION
                # metadata; reject unknown members so archive scope is clear.
                parts = pure.parts
                if len(parts) == 2 and HEX64.fullmatch(parts[0]) and parts[1] in {"json", "VERSION"}:
                    if member.size > MAX_JSON_BYTES:
                        raise ValueError(f"layer metadata unexpectedly large: {name}")
                    parse_small_member(tf, member, MAX_JSON_BYTES)
                elif not HEX64.fullmatch(name.removesuffix(".json")):
                    raise ValueError(f"unexpected legacy archive member: {name}")

    if archive_manifest_data is None or config_data is None or not repositories_found:
        raise ValueError("archive lacks legacy manifest, repositories, or expected config")
    if sha256_bytes(config_data) != expected_config:
        raise ValueError("archived config digest differs from selected registry manifest")
    config = json.loads(config_data)
    if config.get("os") != "linux" or config.get("architecture") != "amd64":
        raise ValueError("archived config is not linux/amd64")
    diff_ids = config.get("rootfs", {}).get("diff_ids")
    if not isinstance(diff_ids, list) or len(diff_ids) != len(expected_layers):
        raise ValueError("config rootfs.diff_ids do not match manifest layer count")

    archive_manifest = json.loads(archive_manifest_data)
    if not isinstance(archive_manifest, list) or len(archive_manifest) != 1:
        raise ValueError("legacy archive must contain exactly one image manifest")
    descriptor = archive_manifest[0]
    if descriptor.get("Config") != f"{expected_config}.json":
        raise ValueError("archive manifest config path is not the selected config digest")
    archive_layers = descriptor.get("Layers")
    if not isinstance(archive_layers, list) or len(archive_layers) != len(expected_layers):
        raise ValueError("archive layer path list does not match selected manifest layer count")

    layer_rows = []
    for index, (archive_name, layer, diff_id) in enumerate(zip(archive_layers, expected_layers, diff_ids)):
        if not isinstance(archive_name, str) or not archive_name.endswith("/layer.tar"):
            raise ValueError(f"invalid legacy layer path at index {index}")
        digest = digest_hex(diff_id, f"config.rootfs.diff_ids[{index}]")
        row = layer_hashes.get(archive_name)
        if row is None or row[0] != digest:
            raise ValueError(f"uncompressed layer digest mismatch at index {index}")
        layer_rows.append({"index": index, "archive_member": archive_name,
                           "uncompressed_sha256": digest, "bytes": row[1],
                           "registry_compressed_digest": layer.get("digest"),
                           "registry_compressed_size": layer.get("size")})

    return {
        "root_manifest_digest": f"sha256:{root_digest}",
        "selected_platform_manifest_digest": f"sha256:{platform_digest}",
        "config_sha256": expected_config,
        "config_bytes": len(config_data),
        "platform": {"os": config["os"], "architecture": config["architecture"]},
        "layers": layer_rows,
        "legacy_archive_manifest": descriptor,
        "archive_bytes": path.stat().st_size,
        "archive_sha256": sha256_file(path),
        "archive_member_count": members_seen,
        "docker_load_compatible_format": "go-containerregistry-legacy-tarball",
        "docker_daemon_used": False,
        "archive_role": "verified identity evidence; guest loads image already sealed in parent VM",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image-reference", required=True, help="immutable public.ecr.aws/lambda/provided@sha256:... or public.ecr.aws/lambda/python@sha256:... reference")
    parser.add_argument("--crane-binary", type=Path, required=True, help="previously built crane binary")
    parser.add_argument("--expected-crane-sha256", required=True, help="must equal the pinned local crane binary SHA-256")
    parser.add_argument("--archive", type=Path, required=True, help="new output path for legacy image tar")
    parser.add_argument("--receipt", type=Path, required=True, help="new output path for verification receipt JSON")
    args = parser.parse_args()
    image = args.image_reference
    if not ALLOWED_IMAGE.fullmatch(image):
        parser.error("image reference must be an immutable digest from an explicitly allowed AWS Lambda ECR Public repository")
    if args.expected_crane_sha256 != PINNED_CRANE_SHA256:
        parser.error("expected crane hash does not match the pinned build")
    crane = args.crane_binary.expanduser().resolve()
    if not crane.is_file() or crane.is_symlink():
        parser.error("crane binary must be an existing regular file")
    crane_binary_sha256 = sha256_file(crane)
    if crane_binary_sha256 != PINNED_CRANE_SHA256:
        parser.error("crane binary hash differs from the pinned build")
    build_receipt = Path(__file__).with_name("crane-build-receipt-v1.json")
    build_data = json.loads(build_receipt.read_text(encoding="utf-8"))
    source = build_data.get("source", {})
    origin = source.get("origin", {})
    if (source.get("module") != "github.com/google/go-containerregistry"
            or source.get("version") != CRANE_VERSION
            or origin.get("Hash") != CRANE_ORIGIN_HASH
            or build_data.get("build", {}).get("crane_binary_sha256") != crane_binary_sha256):
        parser.error("crane build receipt does not match pinned source and binary")
    archive = args.archive.expanduser().absolute()
    receipt = args.receipt.expanduser().absolute()
    check_paths(archive, receipt)

    env = os.environ.copy()
    env["GOTOOLCHAIN"] = "local"
    crane_version = run_text([str(crane), "version"], cwd=Path.cwd(), env=env)

    root_digest = run_text([str(crane), "digest", image], cwd=Path.cwd(), env=env)
    platform_digest = run_text([str(crane), "--platform", "linux/amd64", "digest", image],
                               cwd=Path.cwd(), env=env)
    root_hex = digest_hex(root_digest, "crane root digest")
    platform_hex = digest_hex(platform_digest, "crane linux/amd64 digest")
    if root_hex != image.split("@sha256:", 1)[1]:
        raise ValueError("resolved root digest differs from the pinned image reference")
    root_manifest, root_manifest_text = run_json([str(crane), "manifest", image], cwd=Path.cwd(), env=env)
    platform_manifest, platform_manifest_text = run_json([str(crane), "--platform", "linux/amd64", "manifest", image],
                                    cwd=Path.cwd(), env=env)
    manifest_payloads = {}
    for label, text, expected in (("root", root_manifest_text, root_hex),
                                  ("linux_amd64", platform_manifest_text, platform_hex)):
        payload = text.encode("utf-8")
        if sha256_bytes(payload) != expected and payload.endswith(b"\n"):
            payload = payload[:-1]  # crane adds one presentation newline.
        if sha256_bytes(payload) != expected:
            raise ValueError(f"{label} manifest bytes do not match its registry digest")
        manifest_payloads[label] = {"utf8": payload.decode("utf-8"), "sha256": expected,
                                    "bytes": len(payload)}
    select_amd64(root_manifest, root_hex, platform_hex)
    temporary_archive = archive.with_name(f".{archive.name}.{os.getpid()}.partial")
    if temporary_archive.exists() or temporary_archive.is_symlink():
        raise FileExistsError(f"temporary archive already exists: {temporary_archive}")
    try:
        # RLIMIT_FSIZE constrains the child process, preventing an archive
        # larger than the evidence policy even if a layer expands greatly.
        import resource

        def limit_file_size() -> None:
            resource.setrlimit(resource.RLIMIT_FSIZE, (MAX_TAR_BYTES, MAX_TAR_BYTES))

        subprocess.run([str(crane), "--platform", "linux/amd64", "pull", "--format=legacy",
                        image, str(temporary_archive)], cwd=Path.cwd(), env=env,
                       stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, check=True,
                       preexec_fn=limit_file_size, timeout=PULL_TIMEOUT_SECONDS)
        verification = verify_tar(temporary_archive, root_hex, platform_hex, platform_manifest)
        publish_new_file(temporary_archive, archive)
    finally:
        if temporary_archive.exists():
            temporary_archive.unlink()

    receipt_data = {
        "schema_version": 1,
        "status": "VERIFIED_DAEMONLESS_PINNED_IMAGE_ARCHIVE",
        "created_unix_time": int(time.time()),
        "image_reference": image,
        "archive_path": str(archive),
        "receipt_path": str(receipt),
        "toolchain": {"build_receipt_path": str(build_receipt), "build_receipt_sha256": sha256_file(build_receipt),
                       "crane_source_module": "github.com/google/go-containerregistry@v0.20.3",
                       "crane_origin_commit": CRANE_ORIGIN_HASH, "crane_version_output": crane_version,
                       "crane_binary_path": str(crane), "crane_binary_sha256": crane_binary_sha256,
                       "metadata_command_timeout_seconds": METADATA_TIMEOUT_SECONDS,
                       "archive_pull_timeout_seconds": PULL_TIMEOUT_SECONDS},
        "commands": {
            "root_digest": ["crane", "digest", image],
            "linux_amd64_digest": ["crane", "--platform", "linux/amd64", "digest", image],
            "root_manifest": ["crane", "manifest", image],
            "linux_amd64_manifest": ["crane", "--platform", "linux/amd64", "manifest", image],
            "legacy_pull": ["crane", "--platform", "linux/amd64", "pull", "--format=legacy", image,
                            str(archive)],
        },
        "root_manifest": root_manifest,
        "platform_manifest": platform_manifest,
        "manifest_payloads": manifest_payloads,
        "verification": verification,
        "limits": {"max_archive_bytes": MAX_TAR_BYTES, "max_json_bytes": MAX_JSON_BYTES,
                   "max_archive_members": MAX_TAR_MEMBERS},
    }
    receipt_tmp = receipt.with_name(f".{receipt.name}.{os.getpid()}.partial")
    if receipt_tmp.exists() or receipt_tmp.is_symlink():
        raise FileExistsError(f"temporary receipt already exists: {receipt_tmp}")
    try:
        with receipt_tmp.open("x", encoding="utf-8") as stream:
            json.dump(receipt_data, stream, indent=2, sort_keys=True)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        publish_new_file(receipt_tmp, receipt)
    finally:
        if receipt_tmp.exists():
            receipt_tmp.unlink()
    print(json.dumps({"status": receipt_data["status"], "archive": str(archive),
                      "receipt": str(receipt), **verification}, sort_keys=True))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"pinned image recovery failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
