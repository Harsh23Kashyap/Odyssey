import hashlib
import re
import time
from pathlib import Path

FAILURE_LINE = re.compile(rb"(?:^|\n)GRANULAR_TELEMETRY_ALLOC_FAILURE kind=(\S+) requested_bytes=(\d+) cap_bytes=(\d+) live_bytes=(\d+) high_water_bytes=(\d+) denied_allocations=(\d+) vm_size_available=(\d+) vm_size_bytes=(\d+)\r?\n")


def read_allocator_failure_interval(path, start_offset, timeout=1.0, cap=64 * 1024):
    """Read only the helper stderr bytes emitted after Begin; require a whole line."""
    deadline = time.monotonic() + timeout
    raw = b""
    while time.monotonic() < deadline:
        size = path.stat().st_size
        if size - start_offset > cap:
            raise ValueError("helper failure interval exceeds 64 KiB bound")
        with path.open("rb") as stream:
            stream.seek(start_offset)
            raw = stream.read(cap + 1)
        if FAILURE_LINE.search(raw):
            break
        time.sleep(0.02)
    if len(raw) > cap:
        raise ValueError("helper failure interval exceeds 64 KiB bound")
    rows = []
    for match in FAILURE_LINE.finditer(raw):
        names = ("kind", "requested_bytes", "cap_bytes", "live_bytes", "high_water_bytes", "denied_allocations", "vm_size_available", "vm_size_bytes")
        values = [match.group(1).decode("ascii"), *(int(v) for v in match.groups()[1:])]
        rows.append(dict(zip(names, values)))
    return {"start_offset": start_offset, "end_offset": start_offset + len(raw),
            "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest(),
            "text": raw.decode("utf-8", "replace"), "allocator_failure_rows": rows}
