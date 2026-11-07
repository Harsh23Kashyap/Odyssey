#!/usr/bin/env python3
"""Fetch exactly the pinned SF1 object through a short-lived presigned URL."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
from datetime import datetime, timezone
import shutil
import stat
import urllib.error
import urllib.request
from urllib.parse import parse_qs, unquote, urlsplit

HERE = Path(__file__).resolve().parent
CAP = HERE.parents[1]
CONTRACT = HERE / "contract-v5.json"
MAX_OBJECT_BYTES = 128 * 1024 * 1024
SECRET_NAMES = {
    "input": "T01_SF1_PRESIGNED_GET_URL",
    "image": "OUTPUT_W_IMAGE_READ_URL",
    "python_overlay": "OUTPUT_W_PYTHON_OVERLAY_READ_URL",
}


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_args, **_kwargs):
        return None


def need(value: bool, code: str) -> None:
    if not value:
        raise ValueError(code)


def sha_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def fetch(url: str, expected_host: str, expected_path: str, destination: Path,
          expected_bytes: int, expected_sha256: str, key: str) -> dict:
    contract = json.loads(CONTRACT.read_bytes())
    parts = urlsplit(url)
    need(parts.scheme == "https" and parts.hostname == expected_host, "PRESIGNED_URL_HOST")
    need(parts.username is None and parts.password is None and not parts.fragment,
         "PRESIGNED_URL_COMPONENTS")
    allowed_paths = (key, contract["input"]["bucket"] + "/" + key)
    need(parts.path == expected_path and unquote(parts.path).lstrip("/") in allowed_paths,
         "PRESIGNED_URL_OBJECT_PATH")
    query = parse_qs(parts.query, keep_blank_values=True, strict_parsing=True)
    need(query.get("X-Amz-Algorithm") == ["AWS4-HMAC-SHA256"] and
         len(query.get("X-Amz-Date", [])) == 1 and len(query.get("X-Amz-Expires", [])) == 1 and
         len(query.get("X-Amz-Signature", [])) == 1,
         "PRESIGNED_URL_SIGV4_FIELDS")
    try:
        signed_at = datetime.strptime(query["X-Amz-Date"][0], "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
        expires_seconds = int(query["X-Amz-Expires"][0])
    except (ValueError, OverflowError):
        raise ValueError("PRESIGNED_URL_TIME_FIELDS") from None
    now = datetime.now(timezone.utc)
    age = (now - signed_at).total_seconds()
    need(1 <= expires_seconds <= 900 and -60 <= age < expires_seconds,
         "PRESIGNED_URL_LIFETIME")
    need(not destination.exists() and not destination.is_symlink(), "DESTINATION_EXISTS")
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name("." + destination.name + ".partial")
    need(not temporary.exists() and not temporary.is_symlink(), "TEMPORARY_EXISTS")
    opener = urllib.request.build_opener(NoRedirect(), urllib.request.ProxyHandler({}))
    request = urllib.request.Request(url, method="GET", headers={"Accept-Encoding": "identity"})
    digest = hashlib.sha256()
    count = 0
    try:
        with opener.open(request, timeout=60) as response:
            need(response.status == 200, "PRESIGNED_GET_STATUS")
            need(response.headers.get("Content-Encoding", "identity").lower() == "identity",
                 "PRESIGNED_GET_CONTENT_ENCODING")
            length = response.headers.get("Content-Length")
            need(length is not None and length.isdigit() and int(length) == expected_bytes,
                 "PRESIGNED_GET_LENGTH")
            flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
            fd = os.open(temporary, flags, 0o600)
            with os.fdopen(fd, "wb") as sink:
                while True:
                    block = response.read(64 * 1024)
                    if not block:
                        break
                    count += len(block)
                    need(count <= max(expected_bytes, MAX_OBJECT_BYTES), "PRESIGNED_GET_CAP")
                    digest.update(block)
                    sink.write(block)
                sink.flush()
                os.fsync(sink.fileno())
        need(count == expected_bytes and digest.hexdigest() == expected_sha256,
             "PRESIGNED_GET_IDENTITY")
        os.replace(temporary, destination)
        os.chmod(destination, 0o600)
        st = destination.stat()
        need(stat.S_ISREG(st.st_mode) and st.st_size == expected_bytes and
             sha_file(destination) == expected_sha256, "DESTINATION_RECHECK")
        return {"schema": "current-t01-sf1-input-fetch-v1",
                "status": "FULL_OBJECT_SHA256_VERIFIED",
                "key": key, "bytes": count, "sha256": digest.hexdigest(),
                "version_id": None, "request_url_recorded": False,
                "aws_credentials_used": False, "lambda_invoked": False}
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError) as error:
        temporary.unlink(missing_ok=True)
        destination.unlink(missing_ok=True)
        raise ValueError("PRESIGNED_GET_TRANSPORT_FAILED:" + type(error).__name__) from None
    except BaseException:
        temporary.unlink(missing_ok=True)
        destination.unlink(missing_ok=True)
        raise


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--object", choices=tuple(SECRET_NAMES), required=True)
    parser.add_argument("--review", type=Path, required=True)
    parser.add_argument("--review-sha256", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--receipt", type=Path, required=True)
    args = parser.parse_args()
    review_raw = args.review.read_bytes()
    need(hashlib.sha256(review_raw).hexdigest() == args.review_sha256, "ROOT_REVIEW_SHA")
    review = json.loads(review_raw)
    need(review.get("schema") == "current-t01-bootstrap-local-root-review-v1" and
         review.get("status") == "ROOT_APPROVED_CURRENT_W_T01_LOCAL_BOOTSTRAP_WITNESS",
         "ROOT_REVIEW_STATUS")
    contract_raw = CONTRACT.read_bytes()
    need(review.get("contract_sha256") == hashlib.sha256(contract_raw).hexdigest(),
         "ROOT_REVIEW_CONTRACT_BINDING")
    need(review.get("ci_execution_authorized") is True and
         review.get("lambda_invoked") is False and review.get("campaign_admission") is False,
         "ROOT_REVIEW_SCOPE")
    fetcher_ref = review.get("pinned_files", {}).get("fetcher")
    fetcher_path = Path(__file__).resolve()
    need(isinstance(fetcher_ref, dict) and
         fetcher_ref.get("path") == str(fetcher_path.relative_to(CAP)) and
         fetcher_ref.get("bytes") == fetcher_path.stat().st_size and
         fetcher_ref.get("sha256") == sha_file(fetcher_path), "ROOT_REVIEW_FETCHER_PIN")
    secret_name = SECRET_NAMES[args.object]
    source = review.get("presigned_sources", {}).get(args.object)
    need(isinstance(source, dict) and source.get("secret_env") == secret_name,
         "ROOT_REVIEW_SOURCE_BINDING")
    contract = json.loads(CONTRACT.read_bytes())
    expected = contract["input"] if args.object == "input" else contract["runtime"][args.object]
    need(source.get("bytes") == expected["bytes"] and source.get("sha256") == expected["sha256"],
         "ROOT_REVIEW_OBJECT_PIN")
    need(source.get("key") == expected["key"], "ROOT_REVIEW_OBJECT_KEY")
    secret = os.environ.get(secret_name)
    need(bool(secret), secret_name + "_REQUIRED")
    result = fetch(secret, source.get("host"), source.get("path"), args.output,
                   expected["bytes"], expected["sha256"], source.get("key"))
    result["object"] = args.object
    need(not args.receipt.exists() and not args.receipt.is_symlink(), "RECEIPT_ALREADY_EXISTS")
    args.receipt.parent.mkdir(parents=True, exist_ok=True)
    args.receipt.write_text(json.dumps(result, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
