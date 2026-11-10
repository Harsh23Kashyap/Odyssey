"""Mac-safe source-contract checks; this does not compile or run the C payload."""
from __future__ import annotations

import datetime
import hashlib
import json
import re
import sys
from pathlib import Path

Q = Path(__file__).resolve().parent
CAP = Q.parents[1]
SOURCE = Q / "rlimit_as_probe.c"
LAUNCHER = CAP / "src/bin/telemetry_limit_launcher.c"
RESULT = Q / "source-validation.json"
EXPECTED_LAUNCHER_PATH = "/opt/granular-telemetry/telemetry-extension"


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def check_source(text: str) -> list[str]:
    requirements = {
        "linux_anonymous_mmap": "MAP_ANONYMOUS" in text,
        "address_space_limit_read_before": bool(re.search(r"getrlimit\s*\(\s*RLIMIT_AS\s*,\s*&before\s*\)", text)),
        "address_space_limit_read_after": bool(re.search(r"getrlimit\s*\(\s*RLIMIT_AS\s*,\s*&after\s*\)", text)),
        "hard_cap_40_mib": "40U * 1024U * 1024U" in text,
        "native_malloc_attempt": bool(re.search(r"\bmalloc\s*\(\s*request_bytes\s*\)", text)),
        "malloc_null_and_enomem_required": "allocation == NULL && malloc_errno == ENOMEM" in text,
        "anonymous_mmap_attempt": bool(re.search(r"\bmmap\s*\(\s*NULL\s*,\s*request_bytes", text)),
        "mmap_failed_and_enomem_required": "mapping == MAP_FAILED && mmap_errno == ENOMEM" in text,
        "request_exceeds_hard_cap": "request_bytes > (size_t)before.rlim_max" in text,
        "limits_compared_before_after": "limits_unchanged(&before, &after)" in text,
        "nonzero_failure_exit": "return pass ? 0 : 1;" in text,
        "bounded_json": "JSON_CAP ((size_t)1024U)" in text and "snprintf(json, sizeof(json)" in text,
        "labels_probe_not_helper_pressure": '"helper_pressure_verified\\":false' in text,
        "no_bulk_touch_or_fill": not any(x in text for x in ("memset(", "memcpy(", "for (volatile", "while (touch")),
    }
    return [name for name, ok in requirements.items() if not ok]


if RESULT.exists():
    raise SystemExit("REFUSE_OVERWRITE:" + str(RESULT))
if SOURCE.is_symlink() or LAUNCHER.is_symlink() or not SOURCE.is_file() or not LAUNCHER.is_file():
    raise SystemExit("SOURCE_OR_LAUNCHER_NOT_REGULAR")
source_raw = SOURCE.read_bytes()
launcher_raw = LAUNCHER.read_bytes()
source_text = source_raw.decode("utf-8")
launcher_text = launcher_raw.decode("utf-8")
missing = check_source(source_text)
if missing:
    raise SystemExit("SOURCE_CONTRACT_MISSING:" + ",".join(missing))
launcher_contract = (
    f'#define EXPORTER_PATH "{EXPECTED_LAUNCHER_PATH}"' in launcher_text
    and "#define LIMIT_BYTES (40ULL * 1024ULL * 1024ULL)" in launcher_text
    and "execve(EXPORTER_PATH, argv, child_env)" in launcher_text
)
if not launcher_contract:
    raise SystemExit("EXISTING_LAUNCHER_CONTRACT_MISMATCH")

# Negative controls prove the source-only validator rejects loss of each central guard.
negative_mutations = {
    "malloc_errno_removed": source_text.replace("malloc_errno == ENOMEM", "malloc_errno == EINVAL", 1),
    "mmap_enomem_removed": source_text.replace("mmap_errno == ENOMEM", "mmap_errno == EINVAL", 1),
    "post_limit_read_removed": source_text.replace("getrlimit(RLIMIT_AS, &after)", "getrlimit(RLIMIT_CPU, &after)", 1),
    "cap_preservation_removed": source_text.replace("limits_unchanged(&before, &after)", "1", 1),
}
negative_results = {}
for name, mutated in negative_mutations.items():
    rejected = bool(check_source(mutated))
    negative_results[name] = {"rejected": rejected}
    if not rejected:
        raise SystemExit("NEGATIVE_CONTROL_NOT_REJECTED:" + name)

result = {
    "schema_version": 1,
    "status": "SOURCE_CONTRACT_AND_NEGATIVE_CONTROLS_PASS_NO_COMPILE",
    "validated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    "argv": [sys.executable, str(Path(__file__).resolve())],
    "source": {"path": str(SOURCE.relative_to(CAP)), "bytes": len(source_raw), "sha256": sha(source_raw)},
    "existing_launcher_source": {"path": str(LAUNCHER.relative_to(CAP)), "bytes": len(launcher_raw), "sha256": sha(launcher_raw), "launcher_path": EXPECTED_LAUNCHER_PATH},
    "checks": {"source_contract_missing": missing, "existing_launcher_contract": launcher_contract,
               "negative_controls": negative_results},
    "compilation_or_execution": "NOT_DONE_LINUX_ONLY",
    "probe_component": "standalone C payload under existing launcher; not telemetry helper pressure evidence",
    "reserve_access": False,
    "source_or_gate_changes": False,
}
RESULT.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
print(json.dumps({"status": result["status"], "source_sha256": result["source"]["sha256"],
                  "launcher_sha256": result["existing_launcher_source"]["sha256"],
                  "result": str(RESULT.relative_to(CAP))}, sort_keys=True))
