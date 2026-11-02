"""Ordered bounded S3 range reader for full-object integrity verification.

The caller owns HEAD-before/after validation, whole-object hashing, archive
member decoding, and source-freeze checks. This reader only proves that it
consumed contiguous, exact HTTP 206 ranges for the pinned object identity.
"""
from __future__ import annotations

from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
import hashlib
import threading
import time
from typing import Any

from botocore.exceptions import ConnectionClosedError, EndpointConnectionError, IncompleteReadError, ReadTimeoutError

MAX_OBJECT_BYTES = 4 * 1024**3
MAX_WORKERS = 16
MAX_RANGE_BYTES = 16 * 1024**2
MAX_READ_BYTES = 16 * 1024**2
MAX_BUFFER_BYTES = 128 * 1024**2
MAX_TRANSPORT_ATTEMPTS = 3
TRANSPORT_ERRORS = (ConnectionClosedError, EndpointConnectionError, IncompleteReadError, ReadTimeoutError)


class RangeReadError(RuntimeError):
    """A range response failed an identity, framing, or transport check."""


def validate_head_response(
    response: dict[str, Any], *, bucket: str, key: str, owner: str,
    expected_bytes: int, expected_etag: str, version_id: str | None = None,
) -> dict[str, Any]:
    """Validate a caller-issued HeadObject response against its pinned object.

    The caller must send ExpectedBucketOwner and VersionId (when pinned) on
    HeadObject. S3 does not echo the owner, so this helper validates the
    response identity while binding the expected request parameters in output.
    """
    _validate_identity(bucket, key, owner, expected_bytes, expected_etag, version_id)
    meta = response.get("ResponseMetadata", {})
    if meta.get("HTTPStatusCode") != 200 or not meta.get("RequestId"):
        raise RangeReadError("HEAD_HTTP_IDENTITY")
    if meta.get("RetryAttempts", 0) != 0:
        raise RangeReadError("HEAD_RETRY_OBSERVED")
    if response.get("ContentLength") != expected_bytes or response.get("ETag") != expected_etag:
        raise RangeReadError("HEAD_OBJECT_IDENTITY")
    if response.get("VersionId") != version_id:
        raise RangeReadError("HEAD_VERSION_IDENTITY")
    return {
        "bucket": bucket, "key": key, "expected_bucket_owner": owner,
        "bytes": expected_bytes, "etag": expected_etag,
        "version_id": version_id, "request_id": meta["RequestId"],
        "retry_attempts": 0,
    }


def _validate_identity(bucket, key, owner, expected_bytes, expected_etag, version_id):
    if not all(isinstance(x, str) and x for x in (bucket, key, owner, expected_etag)):
        raise ValueError("BUCKET_KEY_OWNER_ETAG_REQUIRED")
    if type(expected_bytes) is not int or not 0 < expected_bytes <= MAX_OBJECT_BYTES:
        raise ValueError("OBJECT_SIZE_OUT_OF_RANGE")
    if version_id is not None and (not isinstance(version_id, str) or not version_id):
        raise ValueError("INVALID_VERSION_ID")


class OrderedRangeReader:
    """File-like ordered reader backed by bounded parallel S3 range GETs.

    S3 client retry policy must be explicitly set to total_max_attempts=1 and
    max_pool_connections must be at least `workers`. Each range response is
    fully read and closed in its worker before becoming visible to read().
    `read(n)` caps n to MAX_READ_BYTES; negative/read-all requests are rejected.
    A complete proof requires the caller to observe EOF after consuming all
    expected bytes. Call close() in a finally block.
    """

    def __init__(
        self, s3, bucket: str, key: str, owner: str, expected_bytes: int,
        expected_etag: str, version_id: str | None = None, workers: int = 8,
        range_bytes: int = 4 * 1024**2,
        attempt_callback=None,
    ):
        _validate_identity(bucket, key, owner, expected_bytes, expected_etag, version_id)
        if type(workers) is not int or not 1 <= workers <= MAX_WORKERS:
            raise ValueError("WORKERS_OUT_OF_RANGE")
        if type(range_bytes) is not int or not 1 <= range_bytes <= MAX_RANGE_BYTES:
            raise ValueError("RANGE_BYTES_OUT_OF_RANGE")
        # Account for range responses, one-byte overflow probes, the capped
        # read assembly buffer, and its bytes() return copy.
        if workers * (range_bytes + 1) + 2 * MAX_READ_BYTES > MAX_BUFFER_BYTES:
            raise ValueError("BUFFER_BUDGET_EXCEEDED")
        meta = getattr(s3, "meta", None)
        cfg = getattr(meta, "config", None)
        retries = getattr(cfg, "retries", None)
        if not isinstance(retries, dict) or retries.get("total_max_attempts") != 1:
            raise ValueError("SDK_TOTAL_MAX_ATTEMPTS_MUST_EQUAL_ONE")
        if getattr(cfg, "max_pool_connections", 0) < workers:
            raise ValueError("SDK_CONNECTION_POOL_BELOW_WORKERS")
        self._s3 = s3
        self.bucket, self.key, self.owner = bucket, key, owner
        self.expected_bytes, self.expected_etag = expected_bytes, expected_etag
        self.version_id, self.workers, self.range_bytes = version_id, workers, range_bytes
        self._attempt_callback = attempt_callback
        self._attempt_lock = threading.Lock()
        self._range_attempts: list[dict[str, Any]] = []
        self._failed_read_count = 0
        self._range_count = (expected_bytes + range_bytes - 1) // range_bytes
        self._executor = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="s3-range")
        self._lock = threading.Lock()
        self._pending: dict[int, Future] = {}
        self._current: tuple[int, bytes, int, dict[str, Any]] | None = None
        self._next_submit = 0
        self._position = 0
        self._eof = False
        self._closed = False
        self._failed: BaseException | None = None
        self._records: list[dict[str, Any] | None] = [None] * self._range_count
        self._completed_ranges = 0
        self._completed_bytes = 0
        self._peak_held_bytes = 0
        self._held_bytes = 0

    def _request_range(self, index: int) -> tuple[bytes, dict[str, Any]]:
        start = index * self.range_bytes
        end = min(start + self.range_bytes, self.expected_bytes) - 1
        length = end - start + 1
        request = {
            "Bucket": self.bucket, "Key": self.key,
            "Range": f"bytes={start}-{end}", "IfMatch": self.expected_etag,
            "ExpectedBucketOwner": self.owner,
        }
        if self.version_id is not None:
            request["VersionId"] = self.version_id
        response = None
        raw = None
        rec = None
        for attempt in range(1, MAX_TRANSPORT_ATTEMPTS + 1):
            started = time.monotonic()
            body = None
            try:
                response = self._s3.get_object(**request)
                body = response.get("Body")
                if body is None:
                    raise RangeReadError("RANGE_BODY_MISSING")
                meta = response.get("ResponseMetadata", {})
                expected_content_range = f"bytes {start}-{end}/{self.expected_bytes}"
                if meta.get("HTTPStatusCode") != 206 or not meta.get("RequestId"):
                    raise RangeReadError("RANGE_HTTP_IDENTITY")
                if meta.get("RetryAttempts", 0) != 0:
                    raise RangeReadError("RANGE_RETRY_OBSERVED")
                if response.get("ETag") != self.expected_etag:
                    raise RangeReadError("RANGE_ETAG_MISMATCH")
                if response.get("ContentRange") != expected_content_range:
                    raise RangeReadError("RANGE_CONTENT_RANGE_MISMATCH")
                if response.get("ContentLength") != length:
                    raise RangeReadError("RANGE_CONTENT_LENGTH_MISMATCH")
                if response.get("VersionId") != self.version_id:
                    raise RangeReadError("RANGE_VERSION_MISMATCH")
                raw = body.read(length + 1)
                if not isinstance(raw, bytes) or len(raw) != length:
                    raise RangeReadError("RANGE_BODY_LENGTH_MISMATCH")
                if body.read(1) != b"":
                    raise RangeReadError("RANGE_BODY_TRAILING_BYTES")
                rec = {
                    "range_index": index, "start": start, "end": end,
                    "bytes": length, "content_range": expected_content_range,
                    "etag": response.get("ETag"), "version_id": response.get("VersionId"),
                    "request_id": meta["RequestId"], "retry_attempts": 0,
                    "sha256": hashlib.sha256(raw).hexdigest(),
                }
                with self._attempt_lock:
                    self._range_attempts.append({"range_index": index, "attempt": attempt,
                        "elapsed_seconds": time.monotonic() - started, "outcome": "SUCCESS",
                        "request_id": response.get("ResponseMetadata", {}).get("RequestId")})
                return raw, rec
            except TRANSPORT_ERRORS as exc:
                row = {"range_index": index, "attempt": attempt,
                       "elapsed_seconds": time.monotonic() - started, "outcome": "TRANSPORT_FAILURE",
                       "error_type": type(exc).__name__, "message": str(exc)}
                with self._attempt_lock:
                    self._range_attempts.append(row)
                    self._failed_read_count += 1
                if self._attempt_callback is not None:
                    self._attempt_callback(dict(row))
                if attempt == MAX_TRANSPORT_ATTEMPTS:
                    raise
            finally:
                if body is not None:
                    body.close()

    def _submit(self):
        while (not self._closed and self._next_submit < self._range_count
               and len(self._pending) + (self._current is not None) < self.workers):
            index = self._next_submit
            self._next_submit += 1
            self._pending[index] = self._executor.submit(self._request_range, index)
            held = len(self._pending) * min(self.range_bytes, self.expected_bytes)
            held += len(self._current[1]) if self._current else 0
            self._peak_held_bytes = max(self._peak_held_bytes, held)

    def _take_next(self):
        if self._failed is not None:
            raise RangeReadError("READER_FAILED") from self._failed
        if self._current is not None or self._position >= self.expected_bytes:
            return
        self._submit()
        future = self._pending.get(self._completed_ranges)
        if future is None:
            raise RangeReadError("RANGE_SEQUENCE_GAP")
        try:
            raw, record = future.result()
        except BaseException as exc:
            self._failed = exc
            self._cancel_pending()
            raise RangeReadError("RANGE_REQUEST_FAILED") from exc
        del self._pending[self._completed_ranges]
        index = self._completed_ranges
        self._records[index] = record
        self._completed_ranges += 1
        self._completed_bytes += len(raw)
        self._current = (index, raw, 0, record)
        self._held_bytes = len(raw) + sum(
            min(self.range_bytes, self.expected_bytes - i * self.range_bytes)
            for i in self._pending
        )
        self._peak_held_bytes = max(self._peak_held_bytes, self._held_bytes)

    def read(self, size: int = -1) -> bytes:
        if self._closed:
            raise ValueError("I/O operation on closed range reader")
        if type(size) is not int:
            raise TypeError("size must be an integer")
        if size < 0:
            raise ValueError("UNBOUNDED_READ_REFUSED")
        if size == 0:
            return b""
        if self._failed is not None:
            raise RangeReadError("READER_FAILED") from self._failed
        wanted = min(size, MAX_READ_BYTES)
        out = bytearray()
        while len(out) < wanted and self._position < self.expected_bytes:
            self._take_next()
            if self._current is None:
                raise RangeReadError("RANGE_SEQUENCE_GAP")
            index, raw, offset, record = self._current
            take = min(wanted - len(out), len(raw) - offset)
            out.extend(memoryview(raw)[offset:offset + take])
            offset += take
            self._position += take
            if offset == len(raw):
                self._current = None
                self._held_bytes = sum(
                    min(self.range_bytes, self.expected_bytes - i * self.range_bytes)
                    for i in self._pending
                )
                self._submit()
            else:
                self._current = (index, raw, offset, record)
        if self._position == self.expected_bytes and len(out) < size:
            self._eof = True
        return bytes(out)

    def _cancel_pending(self):
        for future in self._pending.values():
            future.cancel()
        self._executor.shutdown(wait=True, cancel_futures=True)
        self._closed = True

    def close(self):
        if self._closed:
            return
        self._closed = True
        for future in self._pending.values():
            future.cancel()
        self._executor.shutdown(wait=True, cancel_futures=True)

    def proof(self) -> dict[str, Any]:
        if self._failed is not None:
            raise RangeReadError("INCOMPLETE_FAILED_RANGE_READ") from self._failed
        if not self._eof or self._position != self.expected_bytes:
            raise RangeReadError("RANGE_READ_NOT_CONSUMED_THROUGH_EOF")
        if (self._completed_ranges != self._range_count or self._completed_bytes != self.expected_bytes
                or any(row is None for row in self._records) or self._pending or self._current is not None):
            raise RangeReadError("RANGE_ACCOUNTING_INCOMPLETE")
        return {
            "status": "RANGE_GET_OBJECT_COMPLETE_NOT_SINGLE_FULL_GET",
            "bucket": self.bucket, "key": self.key,
            "expected_bucket_owner": self.owner, "expected_bytes": self.expected_bytes,
            "expected_etag": self.expected_etag, "version_id": self.version_id,
            "range_bytes": self.range_bytes, "range_count": self._range_count,
            "completed_range_count": self._completed_ranges,
            "completed_bytes": self._completed_bytes,
            "eof_observed": self._eof,
            "workers": self.workers,
            "max_held_response_bytes": self.workers * self.range_bytes,
            "peak_held_response_bytes": self._peak_held_bytes,
            "range_request_attempts": list(self._range_attempts),
            "failed_read_count": self._failed_read_count,
            "successful_request_count": sum(r["outcome"] == "SUCCESS" for r in self._range_attempts),
            "ranges": list(self._records),
        }


__all__ = ["OrderedRangeReader", "RangeReadError", "validate_head_response"]
