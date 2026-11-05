#!/usr/bin/env python3
"""Read only selected ZIP diagnostics over bounded HTTP ranges from a GitHub artifact."""
from __future__ import annotations
import argparse, hashlib, http.client, io, json, os, subprocess, sys, urllib.error, urllib.request, zipfile
from pathlib import Path

ARTIFACT_ID = 13433480090
ARTIFACT_SIZE = 78968231
ARTIFACT_SHA256 = "a9d993dbe8cc5c9bf7e777c43611d5dd4dd481dce6979b4447a6e9de7ef4a124"
BLOCK = 64 * 1024
MAX_REQUEST = 64 * 1024
MAX_RANGE_BYTES = 8 * 1024 * 1024
MAX_MEMBER_BYTES = 2 * 1024 * 1024
STATIC_MEMBERS = {
    "container.stdout.log",
    "container.stderr.log",
    "healthy/report.json",
    "healthy/evidence.json",
}
TRACE_DIRS = {"trace_cap", "trace-cap", "tracecap", "failure-trace_cap", "fault-trace_cap"}

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

def get_signed_url(api_url: str) -> str:
    token = subprocess.run(["gh", "auth", "token", "--hostname", "github.com"],
                           check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           text=True, timeout=15).stdout.strip()
    if not token:
        raise RuntimeError("GITHUB_AUTH_TOKEN_EMPTY")
    request = urllib.request.Request(api_url, headers={
        "Authorization": "Bearer " + token,
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "bounded-range-diagnostics",
    })
    opener = urllib.request.build_opener(NoRedirect())
    try:
        response = opener.open(request, timeout=30)
    except urllib.error.HTTPError as exc:
        if exc.code not in (301, 302, 303, 307, 308):
            raise RuntimeError("ARTIFACT_REDIRECT_HTTP_" + str(exc.code)) from None
        location = exc.headers.get("Location")
        if not location:
            raise RuntimeError("ARTIFACT_REDIRECT_LOCATION_MISSING") from None
        return location
    else:
        response.close()
        raise RuntimeError("ARTIFACT_ENDPOINT_DID_NOT_REDIRECT")

class RangeZipFile(io.RawIOBase):
    def __init__(self, signed_url: str, size: int):
        self._url = signed_url
        self._size = size
        self._pos = 0
        self._cache_start = -1
        self._cache = b""
        self.bytes_received = 0
        self.range_requests = 0

    def readable(self): return True
    def seekable(self): return True
    def tell(self): return self._pos

    def seek(self, offset, whence=io.SEEK_SET):
        if whence == io.SEEK_SET: pos = offset
        elif whence == io.SEEK_CUR: pos = self._pos + offset
        elif whence == io.SEEK_END: pos = self._size + offset
        else: raise ValueError("invalid seek whence")
        if not isinstance(pos, int) or pos < 0 or pos > self._size:
            raise ValueError("seek outside artifact")
        self._pos = pos
        return pos

    def _block(self, start):
        if self._cache_start == start:
            return
        end = min(start + BLOCK, self._size) - 1
        if end < start or end - start + 1 > MAX_REQUEST:
            raise RuntimeError("RANGE_REQUEST_BOUND")
        request = urllib.request.Request(self._url, headers={"Range": f"bytes={start}-{end}"})
        try:
            response = urllib.request.urlopen(request, timeout=30)
        except urllib.error.HTTPError as exc:
            raise RuntimeError("RANGE_HTTP_" + str(exc.code)) from None
        try:
            if response.status != 206:
                raise RuntimeError("RANGE_STATUS_NOT_206")
            expected = f"bytes {start}-{end}/{self._size}"
            if response.headers.get("Content-Range") != expected:
                raise RuntimeError("RANGE_CONTENT_RANGE_MISMATCH")
            body = response.read(MAX_REQUEST + 1)
            if len(body) != end - start + 1:
                raise RuntimeError("RANGE_LENGTH_MISMATCH")
        finally:
            response.close()
        self.bytes_received += len(body)
        self.range_requests += 1
        if self.bytes_received > MAX_RANGE_BYTES:
            raise RuntimeError("RANGE_TOTAL_BUDGET_EXCEEDED")
        self._cache_start, self._cache = start, body

    def read(self, size=-1):
        if size is None or size < 0:
            size = self._size - self._pos
        size = min(size, self._size - self._pos)
        if size == 0:
            return b""
        out = bytearray()
        while size:
            start = (self._pos // BLOCK) * BLOCK
            self._block(start)
            within = self._pos - start
            take = min(size, len(self._cache) - within)
            if take <= 0:
                raise RuntimeError("RANGE_CACHE_SHORT")
            out.extend(self._cache[within:within + take])
            self._pos += take
            size -= take
        return bytes(out)

def is_selected(name: str) -> bool:
    if name in STATIC_MEMBERS:
        return True
    parts = name.split("/")
    return len(parts) == 2 and parts[0] in TRACE_DIRS and parts[1] in {
        "report.json", "evidence.json", "extension.stdout.log",
        "extension.stderr.log", "probe.stdout.log", "probe.stderr.log"
    }

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--metadata", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    meta = json.loads(args.metadata.read_bytes())
    matches = [a for a in meta.get("artifacts", []) if a.get("id") == ARTIFACT_ID]
    if len(matches) != 1:
        raise RuntimeError("ARTIFACT_METADATA_ID_MISMATCH")
    artifact = matches[0]
    if artifact.get("size_in_bytes") != ARTIFACT_SIZE or artifact.get("digest") != "sha256:" + ARTIFACT_SHA256:
        raise RuntimeError("ARTIFACT_METADATA_PIN_MISMATCH")
    if args.output.exists() or args.output.is_symlink():
        raise RuntimeError("OUTPUT_ALREADY_EXISTS")
    signed_url = get_signed_url(artifact["archive_download_url"])
    reader = RangeZipFile(signed_url, ARTIFACT_SIZE)
    with zipfile.ZipFile(reader) as archive:
        infos = archive.infolist()
        if len(infos) > 256:
            raise RuntimeError("ZIP_MEMBER_COUNT_BOUND")
        names = [info.filename for info in infos]
        if len(names) != len(set(names)):
            raise RuntimeError("ZIP_DUPLICATE_MEMBER")
        selected = [info for info in infos if is_selected(info.filename)]
        if not any(i.filename == "healthy/report.json" for i in selected):
            raise RuntimeError("HEALTHY_REPORT_MISSING")
        trace_reports = [i for i in selected if i.filename.endswith("/report.json") and i.filename != "healthy/report.json"]
        if len(trace_reports) != 1:
            raise RuntimeError("TRACE_REPORT_NOT_UNIQUE")
        args.output.mkdir(parents=True, mode=0o700)
        records = []
        for info in selected:
            if info.file_size > MAX_MEMBER_BYTES or info.is_dir():
                raise RuntimeError("SELECTED_MEMBER_SIZE_OR_TYPE")
            target = args.output / info.filename
            target.parent.mkdir(parents=True, exist_ok=True)
            data = archive.read(info)  # zipfile verifies decompressed size and CRC at EOF.
            if len(data) != info.file_size:
                raise RuntimeError("SELECTED_MEMBER_SIZE_MISMATCH")
            with target.open("xb") as out:
                out.write(data)
            records.append({"member": info.filename, "bytes": len(data),
                            "sha256": hashlib.sha256(data).hexdigest(),
                            "zip_crc32": f"{info.CRC:08x}", "crc_verified_by_zipfile": True})
        receipt = {
            "schema": "github-artifact-range-zip-partial-diagnostics-v1",
            "status": "PARTIAL_RANGE_DIAGNOSTICS_NOT_FULL_ARCHIVE_VERIFIED",
            "artifact_id": ARTIFACT_ID,
            "artifact_size_bytes": ARTIFACT_SIZE,
            "artifact_sha256_claimed_metadata_only": ARTIFACT_SHA256,
            "full_archive_downloaded": False,
            "full_archive_sha256_verified": False,
            "selected_members": records,
            "central_directory_member_count": len(infos),
            "range_bytes_received": reader.bytes_received,
            "range_request_count": reader.range_requests,
            "max_range_bytes": MAX_RANGE_BYTES,
            "max_request_bytes": MAX_REQUEST,
        }
    args.output.mkdir(exist_ok=True)
    (args.output / "partial-range-receipt.json").write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n")
    print(json.dumps({"status": receipt["status"], "selected": [r["member"] for r in records],
                      "range_bytes_received": reader.bytes_received, "range_request_count": reader.range_requests}))
if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        # Deliberately omit exception text because URL-bearing library messages can disclose signed URLs.
        print(type(exc).__name__ + ":" + (str(exc) if str(exc).startswith(("ARTIFACT_", "RANGE_", "ZIP_", "OUTPUT_", "HEALTHY_", "TRACE_", "SELECTED_", "GITHUB_", "RUNTIME_")) else "READ_FAILED"), file=sys.stderr)
        raise SystemExit(2)
