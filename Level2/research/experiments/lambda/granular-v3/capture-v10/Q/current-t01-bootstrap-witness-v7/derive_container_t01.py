#!/usr/bin/env python3
"""Create an exact, reviewable T01 specialization of the pinned W harness."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
BASE = ROOT / "evidence/qualification/repaired-instrument-linux-qualification-v1/actual-bootstrap-al2023-v2/full_bootstrap_container.py"
BASE_BYTES = 43_210
BASE_SHA256 = "8a5afc23820ce2f604e10577558e2feefb0f28450f91351e19eeb82dc791beb5"
OUT = HERE / "bootstrap_t01_container_v10.py"


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def derive() -> dict:
    raw = BASE.read_bytes()
    if len(raw) != BASE_BYTES or (BASE_SHA256 and sha(raw) != BASE_SHA256):
        raise ValueError("PINNED_BASE_HARNESS_MISMATCH")
    source = raw.decode("utf-8")
    substitutions = [
        ('parser.add_argument("--tls-key", type=Path)',
         'parser.add_argument("--tls-key", type=Path)\n    parser.add_argument("--tls-ca", type=Path)'),
        ('request["mode"] != "capture_only"',
         'request["mode"] != "auxiliary"'),
        ('    if not args.tls_cert or not args.tls_key:\n',
         '    if not args.tls_cert or not args.tls_key or not args.tls_ca:\n'),
        ('    cert, private_key = args.tls_cert, args.tls_key\n',
         '    cert, private_key, ca_cert = args.tls_cert, args.tls_key, args.tls_ca\n'),
        ('    for path in (cert, private_key):\n',
         '    for path in (cert, private_key, ca_cert):\n'),
        ('                      "SSL_CERT_FILE": str(cert), "NO_PROXY":',
         '                      "SSL_CERT_FILE": str(ca_cert), "NO_PROXY":'),
        ('                                ("x-amz-version-id", "fixture-object-v1")))', '                                ))'),
        ('                self.send_header("x-amz-version-id", "fixture-sf1-lineitem-v1")\n', ''),
        ('        if decoded_response.get("query_success") is not True or decoded_response.get("correctness_success") is not True:\n            raise ValueError("actual bootstrap did not report correct Q6 results")',
         '        if decoded_response.get("query_success") is not True or decoded_response.get("correctness_success") is not True:\n            raise ValueError("actual bootstrap did not report correct auxiliary results")'),
        ('                                ("cell_id", request["cell_id"]), ("block", request["block"])):',
         '                                ("cell_id", request["cell_id"]), ("block", request["block"])):'),
        ('        if observation.get("query_success") is not True or observation.get("correctness_success") is not True:\n            raise ValueError("uploaded worker observation does not report successful Q6 correctness")',
         '        if observation.get("query_success") is not True or observation.get("correctness_success") is not True:\n            raise ValueError("uploaded worker observation does not report successful auxiliary correctness")'),
    ]
    for old, new in substitutions:
        if source.count(old) != 1:
            raise ValueError("TRANSFORM_ANCHOR_COUNT:" + old[:100])
        source = source.replace(old, new, 1)
    mock_put_version = 'self.send_header("x-amz-version-id", "fixture-object-v1")\n'
    if source.count(mock_put_version) != 2:
        raise ValueError("MOCK_VERSION_HEADER_COUNT")
    source = source.replace(mock_put_version, "")
    bad_indent = '                                self.send_header("Connection", "close")'
    if source.count(bad_indent) != 1:
        raise ValueError("PUT_CONNECTION_HEADER_ANCHOR")
    source = source.replace(bad_indent,
                            '                self.send_header("Connection", "close")', 1)
    bad_head_indent = '                        self.send_header("Connection", "close")'
    if source.count(bad_head_indent) != 1:
        raise ValueError("HEAD_CONNECTION_HEADER_ANCHOR")
    source = source.replace(bad_head_indent,
                            '            self.send_header("Connection", "close")', 1)
    # Add T01 identity and full digest checks at the Runtime API response join.
    anchor = '        observation = json.loads(observation_raw)\n'
    inserted = '''        observation = json.loads(observation_raw)
        if request.get("mode") != "auxiliary" or request.get("auxiliary_cell_id") != "T01-sf1-m1769-n1":
            raise ValueError("T01_REQUEST_IDENTITY")
        expected_ref = json.loads(request["reference_json"])
        actual_digest = observation.get("digest")
        expected_digest = expected_ref.get("digest", {})
        if not isinstance(actual_digest, dict) or not isinstance(expected_digest, dict) or any(
                actual_digest.get(key) != value for key, value in expected_digest.items()):
            raise ValueError("T01_FULL_SF1_REFERENCE_DIGEST_MISMATCH")
        if actual_digest.get("rows") != 6001215 or actual_digest.get("algorithm") != "v3-typed-row-v1":
            raise ValueError("T01_REFERENCE_ROW_OR_ALGORITHM_MISMATCH")
'''
    if source.count(anchor) != 1:
        raise ValueError("OBSERVATION_JOIN_ANCHOR")
    source = source.replace(anchor, inserted, 1)
    output = source.encode("utf-8")
    if OUT.exists() or OUT.is_symlink():
        raise FileExistsError("OUTPUT_ALREADY_EXISTS")
    OUT.write_bytes(output)
    return {"schema": "current-t01-container-derivation-v1",
            "status": "DERIVED_CANDIDATE_NOT_EXECUTED",
            "base": {"path": str(BASE.relative_to(ROOT)), "bytes": len(raw), "sha256": sha(raw)},
            "derived": {"path": str(OUT.relative_to(HERE)), "bytes": len(output), "sha256": sha(output)},
            "scope": "T01-SF1 local loopback only; no Lambda or remote worker call",
            "transform_anchors": len(substitutions) + 1,
            "compiled_worker_validation_changed": False}


if __name__ == "__main__":
    print(json.dumps(derive(), sort_keys=True, indent=2))
