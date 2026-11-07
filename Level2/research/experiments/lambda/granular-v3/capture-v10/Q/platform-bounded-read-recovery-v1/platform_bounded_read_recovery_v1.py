#!/usr/bin/env python3
"""Inactive, read-only transport wrapper for one stress platform collection.

The wrapper bounds S3 GET bytes, retry count, and prefetch concurrency. It does
not change platform_logs.collect or write a gate unless an exact root review is
supplied and --execute is explicit.
"""
from __future__ import annotations

from collections import deque
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
import argparse
import json
from pathlib import Path, PurePosixPath
import sys
import threading
import time

CAP = Path(__file__).resolve().parents[2]
SELF_REL = "Q/platform-bounded-read-recovery-v1/platform_bounded_read_recovery_v1.py"
REVIEW_REL = "Q/platform-bounded-read-recovery-v1/root-review-v1.json"
MAX_GET_ATTEMPTS = 3
PREFETCH_WINDOW = 4
MAX_OBJECT_BYTES = 1024 * 1024
GLOBAL_PREFIXES = (
    "platform-raw", "platform-status", "platform-orphans",
    "platform-errors", "platform-unjoined",
)
TRANSIENT_EXCEPTION_NAMES = {
    "EndpointConnectionError", "ConnectTimeoutError", "ReadTimeoutError",
    "ConnectionClosedError", "IncompleteReadError",
}
TRANSIENT_SERVICE_CODES = {
    "InternalError", "ServiceUnavailable", "SlowDown", "RequestTimeout",
    "RequestTimeoutException", "Throttling", "ThrottlingException",
}


class BoundedReadRefused(RuntimeError):
    pass


def file_ref(root: Path, rel: str) -> dict:
    path = root / rel
    if path.is_symlink() or not path.is_file():
        raise BoundedReadRefused("PINNED_SOURCE_MISSING_OR_SYMLINK:" + rel)
    raw = path.read_bytes()
    return {"path": rel, "bytes": len(raw), "sha256": sha256(raw).hexdigest()}


def _relative_regular(root: Path, rel: str) -> Path:
    posix = PurePosixPath(rel)
    if posix.is_absolute() or not posix.parts or ".." in posix.parts:
        raise BoundedReadRefused("STRESS_REQUEST_PATH_INVALID")
    path = root
    for part in posix.parts:
        path = path / part
        if path.is_symlink():
            raise BoundedReadRefused("STRESS_REQUEST_SYMLINK")
    resolved = path.resolve(strict=True)
    if not resolved.is_relative_to(root) or not resolved.is_file():
        raise BoundedReadRefused("STRESS_REQUEST_PATH_ESCAPES_ROOT")
    if any(part.lower() in {"reserve", "sealed-reserve", "confirmation", "sealed-confirmation"}
           for part in resolved.relative_to(root).parts):
        raise BoundedReadRefused("PROTECTED_STRESS_REQUEST_PATH")
    return resolved


def stress_request_paths(root: Path, records: list[dict]) -> list[Path]:
    result = []
    for row in records:
        if row.get("record_type") != "DISPATCH":
            continue
        rel = row.get("request_path")
        if not isinstance(rel, str):
            raise BoundedReadRefused("STRESS_REQUEST_PATH_REQUIRED")
        result.append(_relative_regular(root, rel))
    if not result:
        raise BoundedReadRefused("STRESS_DISPATCHES_REQUIRED")
    return result


def reserve_ledger_is_empty_by_metadata(root: Path) -> bool:
    """Check only directory-entry/type/size metadata; never open reserve bytes."""
    path = root / "evidence/sealed-reserve/reserve.jsonl"
    if path.is_symlink():
        raise BoundedReadRefused("RESERVE_LEDGER_SYMLINK")
    try:
        stat = path.lstat()
    except FileNotFoundError:
        return True
    if not path.is_file():
        raise BoundedReadRefused("RESERVE_LEDGER_NOT_REGULAR_FILE")
    if stat.st_size != 0:
        raise BoundedReadRefused("NONEMPTY_RESERVE_BLOCKS_PLATFORM_RECOVERY")
    return True


def derive_scope(root: Path, config: dict, records: list[dict]) -> tuple[set[str], set[str]]:
    campaign_id = config.get("campaign_id")
    if not isinstance(campaign_id, str) or not campaign_id or "/" in campaign_id:
        raise BoundedReadRefused("CAMPAIGN_ID_INVALID")
    prefix_root = f"campaigns/{campaign_id}/"
    global_prefixes = {prefix_root + kind + "/" for kind in GLOBAL_PREFIXES}
    attempt_prefixes = set()
    for request_path in stress_request_paths(root, records):
        request = json.loads(request_path.read_bytes())
        prefix = request.get("artifact_prefix")
        if not isinstance(prefix, str):
            raise BoundedReadRefused("ARTIFACT_PREFIX_MISSING")
        clean = PurePosixPath(prefix)
        if (clean.is_absolute() or ".." in clean.parts or clean.as_posix() != prefix
                or not prefix.startswith(prefix_root + "stress/")):
            raise BoundedReadRefused("ARTIFACT_PREFIX_OUT_OF_CAMPAIGN")
        attempt_prefixes.add(prefix.rstrip("/") + "/platform/")
    return global_prefixes, attempt_prefixes


def _transient(error: BaseException) -> bool:
    if type(error).__name__ in TRANSIENT_EXCEPTION_NAMES:
        return True
    response = getattr(error, "response", None)
    if not isinstance(response, dict):
        return False
    meta = response.get("ResponseMetadata", {})
    code = response.get("Error", {}).get("Code")
    status = meta.get("HTTPStatusCode")
    return code in TRANSIENT_SERVICE_CODES or status in (429, 500, 502, 503, 504)


@dataclass(frozen=True)
class ReadSummary:
    listed_pages: int
    get_attempts: int
    retry_count: int
    bytes_read: int
    maximum_active_gets: int
    maximum_prefetch_window: int


class BoundedS3ReadProxy:
    """S3 get/list proxy with single-use fresh prefetch windows and strict scope."""
    def __init__(self, client, *, bucket: str, global_prefixes: set[str],
                 attempt_prefixes: set[str], max_object_bytes: int = MAX_OBJECT_BYTES,
                 max_get_attempts: int = MAX_GET_ATTEMPTS, prefetch_window: int = PREFETCH_WINDOW,
                 sleep=time.sleep):
        if not isinstance(bucket, str) or not bucket:
            raise BoundedReadRefused("S3_BUCKET_REQUIRED")
        if (type(max_object_bytes) is not int or max_object_bytes != MAX_OBJECT_BYTES
                or max_get_attempts != MAX_GET_ATTEMPTS or prefetch_window != PREFETCH_WINDOW):
            raise BoundedReadRefused("BOUNDED_READ_LIMITS_MUST_MATCH_REVIEWED_CONSTANTS")
        self._client = client
        self.bucket = bucket
        self.global_prefixes = frozenset(global_prefixes)
        self.attempt_prefixes = frozenset(attempt_prefixes)
        self.max_object_bytes = max_object_bytes
        self.max_get_attempts = max_get_attempts
        self.prefetch_window = prefetch_window
        self._sleep = sleep
        self._executor = ThreadPoolExecutor(max_workers=prefetch_window,
                                            thread_name_prefix="platform-s3-read")
        self._lock = threading.Lock()
        self._window: dict[str, Future] = {}
        self._listed_keys: deque[str] = deque()
        self._listed_pages = 0
        self._get_count = 0
        self._retry_count = 0
        self._bytes_read = 0
        self._active_gets = 0
        self._maximum_active_gets = 0
        self._maximum_prefetch_window = 0

    def _allowed_key(self, key) -> bool:
        return (isinstance(key, str) and not key.startswith("/") and ".." not in PurePosixPath(key).parts
                and any(key.startswith(prefix) for prefix in (*self.global_prefixes, *self.attempt_prefixes)))

    def _check_bucket(self, kwargs):
        if kwargs.get("Bucket") != self.bucket:
            raise BoundedReadRefused("S3_BUCKET_SCOPE_REJECTED")

    def list_objects_v2(self, **kwargs):
        self._check_bucket(kwargs)
        if set(kwargs) - {"Bucket", "Prefix", "MaxKeys", "ContinuationToken"}:
            raise BoundedReadRefused("S3_LIST_ARGUMENTS_REJECTED")
        prefix = kwargs.get("Prefix")
        if prefix not in self.global_prefixes and prefix not in self.attempt_prefixes:
            raise BoundedReadRefused("S3_LIST_PREFIX_SCOPE_REJECTED")
        max_keys = kwargs.get("MaxKeys", 1000)
        if type(max_keys) is not int or max_keys < 1 or max_keys > 1000:
            raise BoundedReadRefused("S3_LIST_MAX_KEYS_REJECTED")
        if self._window:
            raise BoundedReadRefused("S3_PREFETCH_PAGE_NOT_DRAINED")
        response = self._client.list_objects_v2(**kwargs)
        contents = response.get("Contents", [])
        if not isinstance(contents, list):
            raise BoundedReadRefused("S3_LIST_CONTENTS_INVALID")
        keys = [item.get("Key") for item in contents if isinstance(item, dict)]
        if len(keys) != len(contents) or any(not self._allowed_key(key) for key in keys):
            raise BoundedReadRefused("S3_LIST_RETURNED_OUT_OF_SCOPE_KEY")
        self._listed_keys = deque(keys)
        self._listed_pages += 1
        self._fill_window()
        return response

    def _fill_window(self):
        while self._listed_keys and len(self._window) < self.prefetch_window:
            key = self._listed_keys.popleft()
            if key in self._window:
                raise BoundedReadRefused("S3_PREFETCH_DUPLICATE_KEY")
            self._window[key] = self._executor.submit(self._get_fresh_response, key)
        with self._lock:
            self._maximum_prefetch_window = max(self._maximum_prefetch_window, len(self._window))

    def _read_body(self, body) -> bytes:
        chunks = bytearray()
        try:
            while len(chunks) <= self.max_object_bytes:
                chunk = body.read(min(64 * 1024, self.max_object_bytes + 1 - len(chunks)))
                if not chunk:
                    break
                chunks.extend(chunk)
            if len(chunks) > self.max_object_bytes:
                raise BoundedReadRefused("S3_OBJECT_EXCEEDS_COLLECTOR_BYTE_BOUND")
            return bytes(chunks)
        finally:
            close = getattr(body, "close", None)
            if callable(close):
                close()

    def _get_fresh_response(self, key):
        last_error = None
        for attempt in range(1, self.max_get_attempts + 1):
            with self._lock:
                self._active_gets += 1
                self._maximum_active_gets = max(self._maximum_active_gets, self._active_gets)
                self._get_count += 1
            try:
                response = self._client.get_object(Bucket=self.bucket, Key=key)
                content_length = response.get("ContentLength")
                if (content_length is not None and
                        (type(content_length) is not int or content_length < 0 or content_length > self.max_object_bytes)):
                    body = response.get("Body")
                    if callable(getattr(body, "close", None)):
                        body.close()
                    raise BoundedReadRefused("S3_OBJECT_CONTENT_LENGTH_EXCEEDS_COLLECTOR_BOUND")
                body_bytes = self._read_body(response["Body"])
                if content_length is not None and len(body_bytes) != content_length:
                    raise BoundedReadRefused("S3_OBJECT_BODY_LENGTH_MISMATCH")
                with self._lock:
                    self._bytes_read += len(body_bytes)
                copied = dict(response)
                copied["Body"] = BytesIO(body_bytes)
                return copied
            except BaseException as error:
                last_error = error
                if attempt >= self.max_get_attempts or not _transient(error):
                    raise
                with self._lock:
                    self._retry_count += 1
                self._sleep(min(0.05 * (2 ** (attempt - 1)), 0.2))
            finally:
                with self._lock:
                    self._active_gets -= 1
        raise last_error  # pragma: no cover - guarded by the fixed three-attempt loop

    def get_object(self, **kwargs):
        self._check_bucket(kwargs)
        if set(kwargs) - {"Bucket", "Key"}:
            raise BoundedReadRefused("S3_GET_ARGUMENTS_REJECTED")
        key = kwargs.get("Key")
        if not self._allowed_key(key):
            raise BoundedReadRefused("S3_GET_KEY_SCOPE_REJECTED")
        future = self._window.pop(key, None)
        if future is None:
            # Nested raw-batch references are not part of Contents. They still
            # use the same bounded executor, with no reuse across get_object calls.
            future = self._executor.submit(self._get_fresh_response, key)
            response = future.result()
            return response
        response = future.result()
        self._fill_window()
        return response

    def summary(self) -> dict:
        with self._lock:
            return {
                "schema": "platform-bounded-s3-read-transport-v1",
                "listed_pages": self._listed_pages,
                "get_attempts": self._get_count,
                "retry_count": self._retry_count,
                "bytes_read": self._bytes_read,
                "maximum_active_gets": self._maximum_active_gets,
                "maximum_prefetch_window": self._maximum_prefetch_window,
                "max_get_attempts": self.max_get_attempts,
                "max_object_bytes": self.max_object_bytes,
                "prefetch_window": self.prefetch_window,
                "cache_policy": "SINGLE_USE_FRESH_BYTES_PER_LISTED_GET; NO_CROSS_CALL_STATUS_CACHE",
                "methods_allowed": ["get_object", "list_objects_v2"],
                "put_delete_invoke": False,
            }

    def close(self):
        self._executor.shutdown(wait=True, cancel_futures=True)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.close()


def expected_input_refs(root: Path, ledger_path: Path, request_paths: list[Path]) -> list[dict]:
    rels = [
        "Q/platform-bounded-read-recovery-v1/platform_bounded_read_recovery_v1.py",
        "python/platform_logs.py", "python/campaign.py", "python/controller.py", "python/actions.py",
        "config/campaign.json",
    ]
    rels.extend(p.relative_to(root).as_posix() for p in request_paths)
    rows = [file_ref(root, rel) for rel in sorted(set(rels))]
    rows.append({"path": ledger_path.relative_to(root).as_posix(),
                 "bytes": ledger_path.stat().st_size,
                 "sha256": _sha_path(ledger_path)})
    return sorted(rows, key=lambda row: row["path"])


def _sha_path(path: Path) -> str:
    h = sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def review_candidate(root: Path, review_path: Path, expected_sha: str, expected_refs: list[dict], binding: dict) -> dict:
    expected_path = root / REVIEW_REL
    if review_path.resolve() != expected_path.resolve() or review_path.is_symlink() or not review_path.is_file():
        raise BoundedReadRefused("ROOT_REVIEW_PATH_INVALID")
    raw = review_path.read_bytes()
    if sha256(raw).hexdigest() != expected_sha:
        raise BoundedReadRefused("ROOT_REVIEW_SHA_MISMATCH")
    review = json.loads(raw)
    if (review.get("schema") != "platform-stress-bounded-read-recovery-root-review-v1"
            or review.get("status") != "ROOT_REVIEWED_PLATFORM_STRESS_BOUNDED_READ_RECOVERY"
            or review.get("source_refs") != expected_refs
            or review.get("stress_ledger_binding") != binding
            or review.get("max_get_attempts") != MAX_GET_ATTEMPTS
            or review.get("prefetch_window") != PREFETCH_WINDOW
            or review.get("max_object_bytes") != MAX_OBJECT_BYTES
            or review.get("block") != "stress"
            or review.get("reserve_read") is not False
            or review.get("lambda_invoked") is not False
            or review.get("dispatch_authorized") is not False):
        raise BoundedReadRefused("ROOT_REVIEW_BINDING_INVALID")
    return review


def _assert_reserve_empty(root: Path):
    reserve_ledger_is_empty_by_metadata(root)


def run_recovery(root: Path, review_path: Path, review_sha: str) -> dict:
    root = Path(root).resolve()
    # Fixed project files are imported only by this inactive Q-only script.
    sys.path.insert(0, str(root / "python"))
    import campaign
    from actions import campaign_lock, digest, run_action
    from controller import block_ledger_binding, ledger_path, read_records
    import platform_logs

    with campaign_lock(root):
        _assert_reserve_empty(root)
        config = campaign.configuration(root)
        config_path = root / "config/campaign.json"
        stress_ledger = ledger_path(root, "stress")
        records = read_records(stress_ledger)
        binding = block_ledger_binding(root, config, "stress")
        if binding.get("terminal_full_block") is not True:
            raise BoundedReadRefused("STRESS_LEDGER_NOT_TERMINAL_FULL")
        request_paths = stress_request_paths(root, records)
        refs = expected_input_refs(root, stress_ledger, request_paths)
        review_candidate(root, review_path, review_sha, refs, binding)
        if config.get("platform_capture", {}).get("mode") == "cloudwatch_only":
            raise BoundedReadRefused("TELEMETRY_API_STRESS_PROFILE_REQUIRED")
        extension = config.get("telemetry_resource_contract", {}).get("extension", {})
        if extension.get("max_platform_record_bytes") != MAX_OBJECT_BYTES:
            raise BoundedReadRefused("PLATFORM_RECORD_BOUND_DRIFT")
        global_prefixes, attempt_prefixes = derive_scope(root, config, records)

        import boto3
        from botocore.config import Config
        aws = config["aws"]
        controls = config["controls"]
        session = boto3.Session(profile_name=aws["profile"], region_name=aws["region"])
        one_attempt = Config(
            connect_timeout=controls["controller_connect_timeout_seconds"],
            read_timeout=controls["controller_read_timeout_seconds"],
            retries={"total_max_attempts": 1},
            s3={"addressing_style": "path"},
        )
        logs_client = session.client("logs", config=one_attempt)
        s3_client = session.client("s3", config=one_attempt)
        argv = ["platform-stress-bounded-read-recovery", "--root", str(root),
                "--review", REVIEW_REL, "--review-sha256", review_sha]
        action_inputs = [root / row["path"] for row in refs]

        def collect_action(_action_dir):
            _assert_reserve_empty(root)
            if block_ledger_binding(root, config, "stress") != binding:
                raise BoundedReadRefused("STRESS_LEDGER_CHANGED_BEFORE_READ")
            identity = session.client(
                "sts", config=Config(retries={"total_max_attempts": 1})
            ).get_caller_identity()
            if identity.get("Account") != aws["account"]:
                raise BoundedReadRefused("AWS_ACCOUNT_MISMATCH")
            with BoundedS3ReadProxy(s3_client, bucket=aws["bucket"],
                                    global_prefixes=global_prefixes,
                                    attempt_prefixes=attempt_prefixes) as proxy:
                result = platform_logs.collect(root, config, "stress", logs_client=logs_client,
                                               s3_client=proxy)
                transport = proxy.summary()
            if (result.get("ledger_binding") != binding
                    or result.get("collection_complete") is not True
                    or result.get("platform_gate_eligible") is not True):
                raise BoundedReadRefused("PLATFORM_STRESS_COLLECTION_INCOMPLETE")
            result["bounded_read_recovery"] = {
                **transport,
                "wrapper_sha256": digest(Path(__file__)),
                "collector_sha256": digest(root / "python/platform_logs.py"),
                "stress_ledger_binding": binding,
                "reserve_read": False,
                "lambda_invoked": False,
                "dispatch_authorized": False,
            }
            return result

        receipt = run_action(root, "platform-stress-bounded-read-recovery", argv,
                             collect_action, inputs=action_inputs,
                             why="Recover the reviewed stress platform capture with bounded read-only S3 transport.")
        _assert_reserve_empty(root)
        if receipt.get("status") == "SUCCEEDED" and receipt.get("result", {}).get("platform_gate_eligible") is True:
            campaign.mark_gate(root, "platform-stress", receipt)
        return {"action_id": receipt["action_id"], "status": receipt["status"],
                "result": receipt.get("result", {}),
                "gate_written": bool(receipt.get("status") == "SUCCEEDED"
                                     and receipt.get("result", {}).get("platform_gate_eligible") is True)}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=CAP)
    parser.add_argument("--review", type=Path, default=Path(REVIEW_REL))
    parser.add_argument("--review-sha256", required=True)
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    review_path = args.review if args.review.is_absolute() else root / args.review
    if not args.execute:
        raise BoundedReadRefused("EXPLICIT_EXECUTE_FLAG_REQUIRED_AFTER_ROOT_REVIEW")
    print(json.dumps(run_recovery(root, review_path, args.review_sha256), sort_keys=True))


if __name__ == "__main__":
    main()
