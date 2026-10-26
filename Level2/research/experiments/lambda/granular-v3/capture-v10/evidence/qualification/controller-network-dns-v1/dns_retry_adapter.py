#!/usr/bin/env python3
"""Run one approved local Python entrypoint with bounded DNS-only retries.

This wrapper retries only socket.gaierror from getaddrinfo for *.amazonaws.com
hosts. It does not retry HTTP/AWS operations, override addresses, or alter TLS
host names. This script is prepared for review; it does not run any target by
itself unless explicitly invoked with ``--`` and a target path.
"""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import runpy
import socket
import sys
import threading
import time

ROOT = Path(__file__).resolve().parents[3]
RETRY_DELAYS = (0.25, 0.5, 1.0, 2.0)  # initial lookup plus at most four retries
DEFAULT_TTL_SECONDS = 30.0
OUTPUT_ROOT = Path(__file__).resolve().parent


def _aws_host(host: object) -> bool:
    if isinstance(host, bytes):
        try:
            host = host.decode("ascii")
        except UnicodeDecodeError:
            return False
    if not isinstance(host, str):
        return False
    normalized = host.rstrip(".").lower()
    return normalized.endswith(".amazonaws.com")


def _safe_cache_key(args: tuple, kwargs: dict):
    try:
        key = (args, tuple(sorted(kwargs.items())))
        hash(key)
        return key
        # getaddrinfo arguments are normally strings and ints. Unknown mutable
        # argument shapes simply bypass the optional cache.
    except TypeError:
        return None


def _hash_host(host: object) -> str:
    raw = host if isinstance(host, bytes) else str(host).encode("utf-8", "replace")
    if isinstance(raw, str):
        raw = raw.encode("utf-8", "replace")
    return hashlib.sha256(raw).hexdigest()


class DNSRetryAdapter:
    """A narrow getaddrinfo wrapper with injectable clock/sleep for unit tests."""

    def __init__(self, original=None, log_path: Path | None = None, ttl: float = DEFAULT_TTL_SECONDS,
                 clock=time.monotonic, utc_ns=time.time_ns, sleeper=time.sleep):
        if ttl < 0 or ttl > DEFAULT_TTL_SECONDS:
            raise ValueError("DNS_CACHE_TTL_MUST_BE_BETWEEN_0_AND_30_SECONDS")
        self.original = original or socket.getaddrinfo
        self.log_path = Path(log_path) if log_path else None
        self.ttl = ttl
        self.clock = clock
        self.utc_ns = utc_ns
        self.sleeper = sleeper
        self.lock = threading.Lock()
        self.cache: dict[tuple, tuple[float, int, list]] = {}

    def _event(self, event: str, host: object, **fields) -> None:
        if self.log_path is None:
            return
        row = {"schema_version": 1, "event": event, "host_sha256": _hash_host(host),
               "utc_ns": self.utc_ns(), **fields}
        encoded = (json.dumps(row, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(self.log_path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        try:
            with os.fdopen(fd, "ab", closefd=False) as stream:
                fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
                stream.write(encoded)
                stream.flush()
                os.fsync(stream.fileno())
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)
        finally:
            os.close(fd)

    def getaddrinfo(self, host, *args, **kwargs):
        if not _aws_host(host):
            return self.original(host, *args, **kwargs)

        cache_key = _safe_cache_key((host, *args), kwargs) if self.ttl else None
        if cache_key is not None:
            now = self.clock()
            with self.lock:
                cached = self.cache.get(cache_key)
                if cached and now - cached[0] <= self.ttl:
                    origin_mono, origin_utc_ns, answer = cached
                    age = max(0.0, now - origin_mono)
                    self._event("success_cache_hit", host, cache_ttl_seconds=self.ttl,
                                cache_age_ms=round(age * 1000, 3),
                                origin_lookup_utc_ns=origin_utc_ns,
                                served_from_cache=True)
                    return list(answer)
                if cached:
                    self.cache.pop(cache_key, None)

        for retry_index in range(len(RETRY_DELAYS) + 1):
            try:
                answer = self.original(host, *args, **kwargs)
            except socket.gaierror as error:
                if retry_index >= len(RETRY_DELAYS):
                    self._event("dns_resolution_failed", host, retry_count=retry_index,
                                gaierror_errno=getattr(error, "errno", None))
                    raise
                delay = RETRY_DELAYS[retry_index]
                self._event("dns_retry", host, retry_number=retry_index + 1,
                            retry_limit=len(RETRY_DELAYS), delay_seconds=delay,
                            gaierror_errno=getattr(error, "errno", None))
                self.sleeper(delay)
                continue
            if cache_key is not None:
                with self.lock:
                    self.cache[cache_key] = (self.clock(), self.utc_ns(), list(answer))
            return answer
        raise AssertionError("unreachable")


def _validated_target(root: Path, raw_target: str) -> Path:
    candidate = Path(raw_target)
    candidate = candidate if candidate.is_absolute() else root / candidate
    try:
        relative = candidate.relative_to(root)
    except ValueError as exc:
        raise ValueError("TARGET_MUST_BE_INSIDE_PROJECT_ROOT") from exc
    current = root
    for part in relative.parts:
        current = current / part
        if current.is_symlink():
            raise ValueError("TARGET_PATH_CONTAINS_SYMLINK")
    if not candidate.is_file() or candidate.suffix != ".py":
        raise ValueError("TARGET_MUST_BE_A_LOCAL_PYTHON_FILE")
    return candidate


def _run_target(target: Path, target_args: list[str], log_path: Path, root: Path):
    caller_path = sys.path[:]
    sys.path.insert(0, str(root / "python"))
    from actions import run_action
    sys.path[:] = caller_path

    adapter = DNSRetryAdapter(log_path=log_path)
    original_getaddrinfo = socket.getaddrinfo
    original_argv = sys.argv[:]
    original_path = [entry for entry in caller_path
                     if Path(entry or os.getcwd()).resolve() != OUTPUT_ROOT]
    safe_action_argv = [str(Path(__file__).resolve()), "--root", str(root),
                        "--log", str(log_path), "--", str(target), *target_args]

    def execute(_action_dir):
        socket.getaddrinfo = adapter.getaddrinfo
        # Match direct ``python target.py ...`` import and argv behavior while
        # preserving the rest of the embedding interpreter's sys.path.
        sys.path[:] = [str(target.parent), *[entry for entry in original_path if entry != str(target.parent)]]
        sys.argv[:] = [str(target), *target_args]
        try:
            try:
                runpy.run_path(str(target), run_name="__main__")
            except SystemExit as exit_request:
                if exit_request.code not in (None, 0):
                    raise
        finally:
            socket.getaddrinfo = original_getaddrinfo
            sys.argv[:] = original_argv
            sys.path[:] = original_path
        return {"status": "TARGET_RETURNED_NORMALLY", "target_path": str(target.relative_to(root)),
                "target_sha256": _sha(target), "dns_event_log_path": str(log_path.relative_to(root)),
                "dns_retry_limit": len(RETRY_DELAYS), "dns_cache_ttl_seconds": adapter.ttl,
                "http_or_aws_retries_added": False, "ip_overrides": False,
                "artifact_paths": [log_path] if log_path.is_file() else []}

    return run_action(root, "run-local-entrypoint-with-bounded-dns-retries", safe_action_argv,
        execute, inputs=[Path(__file__).resolve(), target],
        why="Run the named local Python entrypoint unchanged except for bounded getaddrinfo retries on amazonaws.com DNS gaierror; no HTTP/AWS request retries or IP overrides.")


def _sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--log", type=Path, required=True,
                        help="Append-only DNS retry/cache event JSONL path under --root")
    parser.add_argument("target_and_args", nargs=argparse.REMAINDER,
                        help="Use -- followed by a local .py path and its original arguments")
    parsed = parser.parse_args(argv)
    if not parsed.target_and_args or parsed.target_and_args[0] != "--":
        parser.error("supply -- followed by the approved target .py and its arguments")
    rest = parsed.target_and_args[1:]
    if not rest:
        parser.error("target .py path is required")
    root = parsed.root.resolve(strict=True)
    target = _validated_target(root, rest[0])
    log_path = parsed.log if parsed.log.is_absolute() else root / parsed.log
    log_path = log_path.absolute()
    if not log_path.resolve(strict=False).is_relative_to(OUTPUT_ROOT):
        parser.error("DNS event log must stay inside the adapter evidence directory")
    current = root
    try:
        log_relative = log_path.relative_to(root)
    except ValueError:
        parser.error("DNS event log must be under --root")
    for part in log_relative.parts:
        current = current / part
        if current.is_symlink():
            parser.error("DNS event log path cannot contain symlinks")
    if log_path.exists() and not log_path.is_file():
        parser.error("DNS event log must be a regular file")
    sensitive_fragments = ("password", "token", "secret", "access-key", "access_key",
                           "secret-key", "secret_key", "credential", "session-key")
    if any(any(fragment in token.lower().split("=", 1)[0].lstrip("-")
                   for fragment in sensitive_fragments) for token in rest[1:]):
        parser.error("secret-bearing target arguments are not accepted in the action argv")
    result = _run_target(target, rest[1:], log_path, root)
    print(json.dumps(result, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
