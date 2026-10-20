#!/usr/bin/env python3
"""Small synthetic archive tests for verify_guest_archive.py; no VM or reserve."""

from __future__ import annotations

import hashlib
import importlib.util
import io
import json
from pathlib import Path
import tarfile
import tempfile
import unittest


HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location("guest_archive_verifier", HERE / "verify_guest_archive.py")
assert SPEC and SPEC.loader
verifier = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(verifier)


def build_archive(path: Path, unsafe: bool = False, link: bool = False,
                  include_supplements: bool = True) -> tuple[Path, Path]:
    cases = sorted(verifier.BASE_CASES | (verifier.SUPPLEMENTAL_CASES if include_supplements else set()))
    case_rows = "".join(f"STARTED\t{name}\n{name}\t0\n" for name in cases)
    if not include_supplements:
        case_rows += "supplemental-rlimit-witness\tSKIPPED_NO_HASH_INVENTORY\n"
        case_rows += "supplemental-fixed-heap-16m\tSKIPPED_NO_HASH_INVENTORY\n"
    files: dict[str, bytes] = {
        "cases.tsv": (case_rows + "overall_candidate_status\tALL_CASES_SUCCEEDED\n").encode(),
        "guest-exit-status.tsv": b"exit_code\t0\n",
        "guest-run.log": b"synthetic offline functional fixture log\n",
        "runtime-response/fixture/receipt.json": json.dumps({"status": "SUCCEEDED", "errors": []}).encode(),
        "remote-query-q6/query-evidence-audit.json": json.dumps({"complete": True, "missing_required_boundaries": []}).encode(),
    }
    for name in ("remote-warm-2", "remote-query-q6", "remote-fault-sink", "remote-fault-trace-cap"):
        files[f"{name}/runtime-receipt.json"] = json.dumps({"status": "SUCCEEDED", "exit_code": 0}).encode()
    files["remote-warm-2/result/fixture/evidence.json"] = json.dumps({
        "complete": True, "sequential_rounds": [{}, {}], "sampler_clock_domains_distinct": True,
    }).encode()
    files["remote-query-q6/result/fixture/evidence.json"] = json.dumps({
        "complete": True, "worker_before_runtime_done": {
            "workload": "TINY_Q6_SNAPPY_LOCAL_ONLY", "query_success": True, "correctness_success": True,
        },
    }).encode()
    for case, fault in (("remote-fault-sink", "collector_sink_failure"), ("remote-fault-trace-cap", "trace_cap")):
        files[f"{case}/result/fixture/evidence.json"] = json.dumps({
            "complete": True, "worker_before_runtime_done": {"fault_case": fault, "trace_complete": False},
            "sequential_rounds": [{"late_receipt": {"status": "INCOMPLETE"},
                                   "retention_integrity": {"audit": {"complete": True}}}],
        }).encode()
    hash_rows = []
    for name, data in sorted(files.items()):
        digest = hashlib.sha256(data).hexdigest()
        hash_rows.append(f"{digest}  {verifier.GUEST_RESULTS}/{name}\n")
    files["artifact-hashes.tsv"] = "".join(hash_rows).encode()
    with tarfile.open(path, "w:gz") as tf:
        root = tarfile.TarInfo("./")
        root.type = tarfile.DIRTYPE
        tf.addfile(root)
        for name, data in sorted(files.items()):
            member = tarfile.TarInfo("./" + name)
            member.size = len(data)
            tf.addfile(member, io.BytesIO(data))
        if unsafe:
            member = tarfile.TarInfo("./../../escape")
            member.size = 1
            tf.addfile(member, io.BytesIO(b"x"))
        if link:
            member = tarfile.TarInfo("./link-out")
            member.type = tarfile.SYMTYPE
            member.linkname = "../../outside"
            tf.addfile(member)
    receipt = Path(str(path).removesuffix(".tar.gz") + ".receipt.json")
    raw = path.read_bytes()
    receipt.write_text(json.dumps({
        "status": "RESULTS_ARCHIVED", "archive": path.name,
        "archive_bytes": len(raw), "archive_sha256": hashlib.sha256(raw).hexdigest(),
        "guest_exit_code": 0, "scope": "synthetic test fixture only",
    }))
    return path, receipt


def build_input_root(root: Path) -> None:
    bundle = root / "qualification-host-v1"
    identities = bundle / "build-identities"
    identities.mkdir(parents=True)
    content = {
        "canonical-packages/worker.zip": b"worker",
        "canonical-packages/telemetry-layer.zip": b"layer",
        "binaries/bootstrap": b"bootstrap",
        "binaries/remote-query-probe": b"query",
        "binaries/remote-trace-probe": b"trace",
        "binaries/runtime-response-probe": b"response",
        "binaries/telemetry-extension": b"extension",
        "binaries/telemetry-limit-launcher": b"launcher",
    }
    manifest_files = []
    for name, data in content.items():
        path = bundle / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        manifest_files.append({"path": name, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()})
    worker_sha = hashlib.sha256(content["canonical-packages/worker.zip"]).hexdigest()
    layer_sha = hashlib.sha256(content["canonical-packages/telemetry-layer.zip"]).hexdigest()
    freeze = "a" * 64
    build = {"package_sha256": worker_sha, "telemetry_layer_sha256": layer_sha,
             "source_freeze_sha256": freeze}
    (identities / "canonical-build-manifest.json").write_text(json.dumps(build))
    binary_names = {
        "bootstrap": "binaries/bootstrap", "remote_query_probe": "binaries/remote-query-probe",
        "remote_trace_probe": "binaries/remote-trace-probe", "runtime_response_probe": "binaries/runtime-response-probe",
        "telemetry_extension": "binaries/telemetry-extension", "telemetry_limit_launcher": "binaries/telemetry-limit-launcher",
    }
    binaries = {key: {"bytes": len(content[name]), "sha256": hashlib.sha256(content[name]).hexdigest()}
                for key, name in binary_names.items()}
    (identities / "x86-v3-binaries.json").write_text(json.dumps({"architecture": "x86_64", "binaries": binaries}))
    (bundle / "source-freeze-link.json").write_text(json.dumps({"source_freeze_sha256": freeze}))
    (bundle / "selected-files.sha256.json").write_text(json.dumps({"files": manifest_files}))


class GuestArchiveVerifierTests(unittest.TestCase):
    def test_input_package_and_binary_identities_are_bound(self):
        with tempfile.TemporaryDirectory(prefix="guest-archive-input-") as directory:
            root = Path(directory)
            build_input_root(root)
            result = verifier.validate_input_identities(root)
            self.assertEqual(result["source_freeze_sha256"], "a" * 64)
            self.assertEqual(result["selected_file_count"], 8)

    def test_missing_optional_supplements_are_partial(self):
        with tempfile.TemporaryDirectory(prefix="guest-archive-input-") as directory:
            root = Path(directory)
            output = root / "output"
            output.mkdir()
            input_root = root / "input"
            build_input_root(input_root)
            archive, _receipt = build_archive(output / "x86-tcg-20261020T190333Z.tar.gz",
                                               include_supplements=False)
            result = verifier.verify(output, input_root)
            self.assertEqual(result["status"], "PARTIAL")
            self.assertEqual(result["archive"]["sha256"], hashlib.sha256(archive.read_bytes()).hexdigest())
            self.assertTrue(result["errors"])

    def test_valid_synthetic_archive_verifies_without_extracting(self):
        with tempfile.TemporaryDirectory(prefix="guest-archive-verifier-") as directory:
            archive, receipt = build_archive(Path(directory) / "x86-tcg-20261020T190333Z.tar.gz")
            result = verifier.inspect_archive(archive, receipt, verifier.BASE_CASES | verifier.SUPPLEMENTAL_CASES)
            self.assertEqual(result["status"], "SUCCEEDED")
            self.assertTrue(result["artifact_hashes"]["paths_rebased_safely"])

    def test_traversal_member_is_rejected(self):
        with tempfile.TemporaryDirectory(prefix="guest-archive-verifier-") as directory:
            archive, receipt = build_archive(Path(directory) / "x86-tcg-20261020T190333Z.tar.gz", unsafe=True)
            with self.assertRaises(verifier.VerificationError):
                verifier.inspect_archive(archive, receipt, verifier.BASE_CASES | verifier.SUPPLEMENTAL_CASES)

    def test_archive_link_is_rejected_without_following_it(self):
        with tempfile.TemporaryDirectory(prefix="guest-archive-verifier-") as directory:
            archive, receipt = build_archive(Path(directory) / "x86-tcg-20261020T190333Z.tar.gz", link=True)
            with self.assertRaises(verifier.VerificationError):
                verifier.inspect_archive(archive, receipt, verifier.BASE_CASES | verifier.SUPPLEMENTAL_CASES)

    def test_guest_nonzero_is_failed_even_if_archive_exists(self):
        with tempfile.TemporaryDirectory(prefix="guest-archive-verifier-") as directory:
            archive, receipt = build_archive(Path(directory) / "x86-tcg-20261020T190333Z.tar.gz")
            raw = json.loads(receipt.read_text())
            raw["guest_exit_code"] = 1
            receipt.write_text(json.dumps(raw))
            result = verifier.inspect_archive(archive, receipt, verifier.BASE_CASES | verifier.SUPPLEMENTAL_CASES)
            self.assertEqual(result["status"], "FAILED")
            self.assertEqual(result["errors"]["guest_exit_code"], 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
