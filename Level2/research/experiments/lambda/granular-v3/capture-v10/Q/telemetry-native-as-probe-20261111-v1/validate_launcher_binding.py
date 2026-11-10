"""Read-only pin of the existing launcher binary to its current build manifest."""
from __future__ import annotations

import datetime
import hashlib
import json
from pathlib import Path

CAP = Path(__file__).resolve().parents[2]
BUILD = CAP / "evidence/build/manifest.json"
SOURCE = CAP / "src/bin/telemetry_limit_launcher.c"
OUTPUT = Path(__file__).resolve().parent / "launcher-binding.json"
EXPECTED_BUILD_SHA = "5b5f180df38ce2dc1b493bedf9462dcdb608a8dac088b13dfe4d822096f81472"
EXPECTED_SOURCE_FREEZE_SHA = "31016dbed7d5a8ae51f3a384861271a55f3be97cbf3d26b5b7946f8a51adc38b"
EXPECTED_EXPORTER = "/opt/granular-telemetry/telemetry-extension"


def sha_file(path: Path) -> tuple[str, int]:
    if path.is_symlink() or not path.is_file():
        raise RuntimeError("NOT_REGULAR:" + str(path))
    data = path.read_bytes()
    return hashlib.sha256(data).hexdigest(), len(data)


if OUTPUT.exists():
    raise SystemExit("REFUSE_OVERWRITE:" + str(OUTPUT))
build_sha, build_bytes = sha_file(BUILD)
if build_sha != EXPECTED_BUILD_SHA:
    raise RuntimeError("BUILD_MANIFEST_CHANGED")
build = json.loads(BUILD.read_bytes())
if build.get("source_freeze_sha256") != EXPECTED_SOURCE_FREEZE_SHA:
    raise RuntimeError("SOURCE_FREEZE_IDENTITY_CHANGED")
source_sha, source_bytes = sha_file(SOURCE)
if source_sha != build.get("launcher_source_sha256"):
    raise RuntimeError("LAUNCHER_SOURCE_IDENTITY_MISMATCH")
source_text = SOURCE.read_text()
if f'#define EXPORTER_PATH "{EXPECTED_EXPORTER}"' not in source_text:
    raise RuntimeError("LAUNCHER_EXPORTER_PATH_MISMATCH")
binary_relative = str(Path(build["lambda_dir"]).parent / "telemetry-limit-launcher")
binary = CAP / binary_relative
binary_sha, binary_bytes = sha_file(binary)
if binary_sha != build.get("launcher_sha256"):
    raise RuntimeError("LAUNCHER_BINARY_IDENTITY_MISMATCH")
result = {
    "schema_version": 1,
    "status": "EXISTING_LAUNCHER_SOURCE_AND_BINARY_HASH_BOUND_NOT_EXECUTED",
    "checked_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    "build_manifest": {"path": str(BUILD.relative_to(CAP)), "bytes": build_bytes, "sha256": build_sha},
    "source_freeze_sha256": build["source_freeze_sha256"],
    "launcher_source": {"path": str(SOURCE.relative_to(CAP)), "bytes": source_bytes, "sha256": source_sha},
    "launcher_binary": {"path": binary_relative, "bytes": binary_bytes, "sha256": binary_sha},
    "hardcoded_payload_path": EXPECTED_EXPORTER,
    "recompiled_or_modified_launcher": False,
    "reserve_access": False,
}
OUTPUT.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
print(json.dumps({"status": result["status"], "launcher_binary": result["launcher_binary"],
                  "receipt": str(OUTPUT.relative_to(CAP))}, sort_keys=True))
