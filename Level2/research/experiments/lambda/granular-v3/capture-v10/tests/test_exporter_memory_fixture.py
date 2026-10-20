import json
import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "python"))
from exporter_memory_fixture import (
    PROCESS_AS_CAP_BYTES,
    RUST_ALLOCATOR_CAP_BYTES,
    evidence_complete,
    expected_worker_payloads,
    frame_ipc_message,
    parse_ipc_frame,
    read_body,
    conditional_identity_matches,
    validate_immutable_put,
    validate_registration,
    validate_subscription,
    parse_allocator_snapshots,
    parse_launcher_rlimit,
    synthetic_payload,
)


class ExporterMemoryFixtureTests(unittest.TestCase):
    def test_ipc_framing_round_trips_and_rejects_bad_lengths(self):
        message = {"kind": "chunk", "request": {"ordinal": 0}}
        self.assertEqual(parse_ipc_frame(frame_ipc_message(message)), message)
        with self.assertRaises(ValueError):
            parse_ipc_frame(b"\x00\x00\x00\x00")
        with self.assertRaises(ValueError):
            parse_ipc_frame(b"\x00\x00\x40\x01" + b"x" * 16385)

    def test_synthetic_worker_payload_size_is_bounded_and_deterministic(self):
        self.assertEqual(len(synthetic_payload(b"SYNTHETIC", 58)), 58)
        self.assertEqual(synthetic_payload(b"SYNTHETIC", 1024), synthetic_payload(b"SYNTHETIC", 1024))
        with self.assertRaises(ValueError):
            synthetic_payload(b"SYNTHETIC", 57)
        with self.assertRaises(ValueError):
            synthetic_payload(b"SYNTHETIC", 8 * 1024 * 1024 + 1)

    def test_http_body_reader_requires_length_and_enforces_cap(self):
        class FakeHandler:
            headers = {"Content-Length": "4"}

            class Body:
                def read(self, length):
                    return b"data"[:length]

            rfile = Body()

        self.assertEqual(read_body(FakeHandler(), 4), b"data")
        with self.assertRaises(ValueError):
            read_body(FakeHandler(), 3)
        FakeHandler.headers = {}
        with self.assertRaises(ValueError):
            read_body(FakeHandler(), 4)

    def test_runtime_registration_and_subscription_contracts(self):
        self.assertTrue(validate_registration(
            {"Lambda-Extension-Name": "granular-telemetry", "Content-Type": "application/json"},
            {"events": ["INVOKE", "SHUTDOWN"]}))
        self.assertFalse(validate_registration(
            {"Lambda-Extension-Name": "other", "Content-Type": "application/json"},
            {"events": ["INVOKE", "SHUTDOWN"]}))
        subscription = {"schemaVersion": "2025-01-29", "types": ["platform"],
                        "buffering": {"maxItems": 1000, "maxBytes": 262144, "timeoutMs": 1000},
                        "destination": {"protocol": "HTTP", "URI": "http://sandbox.localdomain:4243"}}
        self.assertTrue(validate_subscription(
            {"Lambda-Extension-Identifier": "fixture-extension-id", "Content-Type": "application/json"}, subscription))
        subscription["destination"]["URI"] = "http://elsewhere/"
        self.assertFalse(validate_subscription(
            {"Lambda-Extension-Identifier": "fixture-extension-id", "Content-Type": "application/json"}, subscription))

    def test_s3_immutable_write_and_reconciliation_identity(self):
        body = b"fixture"
        import hashlib
        metadata = {"etag": '"etag"', "sha256": hashlib.sha256(body).hexdigest()}
        self.assertTrue(validate_immutable_put({"If-None-Match": "*",
                                                "x-amz-meta-sha256": metadata["sha256"]}, body))
        self.assertFalse(validate_immutable_put({"If-None-Match": "*",
                                                 "x-amz-meta-sha256": "wrong"}, body))
        self.assertTrue(conditional_identity_matches(metadata, '"etag"', "fixture-v1"))
        self.assertFalse(conditional_identity_matches(metadata, '"other"', "fixture-v1"))
        self.assertFalse(conditional_identity_matches(metadata, '"etag"', "wrong"))

    def test_verifier_rejects_zero_upload_or_incomplete_shutdown(self):
        import hashlib
        expected = expected_worker_payloads()
        uploaded_objects = []
        worker_replies = {}
        for kind, (key, payload) in expected.items():
            digest = hashlib.sha256(payload).hexdigest()
            uploaded_objects.append({"key": key, "sha256": digest, "bytes": len(payload),
                                     "body_present": True, "body_sha256_verified": True})
            worker_replies[kind] = {"ok": True, "reference": json.dumps({
                "key": key, "sha256": digest, "bytes": len(payload)})}
        evidence = {"exit_code": 0, "runtime_events": ["register", "subscribe", "invoke", "shutdown"],
                    "telemetry_ack": True, "runtime_drain_observed": True,
                    "worker_acks": ["artifact", "chunk"],
                    "worker_replies": worker_replies, "uploaded_objects": uploaded_objects,
                    "uploaded_keys": ["campaigns/x/platform-raw/a", "campaigns/x/platform/a",
                                      "campaigns/x/platform-status/a", "campaigns/x/fixture-artifact.bin",
                                      "campaigns/x/trace/chunk-00000000.gtrace"],
                    "rlimit_readback": {"requested_bytes": PROCESS_AS_CAP_BYTES,
                                        "effective_bytes": PROCESS_AS_CAP_BYTES,
                                        "readback_bytes": PROCESS_AS_CAP_BYTES,
                                        "hard_bytes": PROCESS_AS_CAP_BYTES,
                                        "process_vm_size_bytes": 20 * 1024 * 1024},
                    "launcher_rlimit": {"requested_bytes": PROCESS_AS_CAP_BYTES,
                                        "effective_bytes": PROCESS_AS_CAP_BYTES,
                                        "hard_bytes": PROCESS_AS_CAP_BYTES,
                                        "vm_size_before_bytes": 1 * 1024 * 1024},
                    "allocator_snapshots": [
                        {"boundary": "startup", "cap_bytes": RUST_ALLOCATOR_CAP_BYTES,
                         "live_bytes": 100, "high_water_bytes": 100, "denied_allocations": 0},
                        {"boundary": "shutdown", "cap_bytes": RUST_ALLOCATOR_CAP_BYTES,
                         "live_bytes": 100, "high_water_bytes": 200, "denied_allocations": 0}],
                    "final_status": {"shutdown_flush_complete": True, "pending_files": 0,
                                     "orphan_files": 0, "export_errors": 0,
                                     "receive_errors": 0, "invocation_drain_failures": 0,
                                     "pending_bytes": 0, "accepted_batches": 1, "exported_batches": 1,
                                     "status_write_errors": 0, "remote_status_errors": 0,
                                     "malformed_batches": 0, "aws_drop_notifications": 0,
                                     "unjoined_events": 0,
                                     "runtime_done_archived_requests": ["fixture-req-1"]}}
        self.assertTrue(evidence_complete(evidence))
        evidence["uploaded_keys"] = []
        self.assertFalse(evidence_complete(evidence))
        evidence["uploaded_keys"] = ["campaigns/x/platform-raw/a", "campaigns/x/platform/a",
                                     "campaigns/x/platform-status/a", "campaigns/x/fixture-artifact.bin",
                                     "campaigns/x/trace/chunk-00000000.gtrace"]
        evidence["final_status"]["shutdown_flush_complete"] = False
        self.assertFalse(evidence_complete(evidence))
        evidence["final_status"]["shutdown_flush_complete"] = True
        evidence["rlimit_readback"]["readback_bytes"] = 64 * 1024 * 1024
        self.assertFalse(evidence_complete(evidence))
        evidence["rlimit_readback"]["readback_bytes"] = PROCESS_AS_CAP_BYTES
        evidence["launcher_rlimit"] = None
        self.assertFalse(evidence_complete(evidence))
        evidence["launcher_rlimit"] = {"requested_bytes": PROCESS_AS_CAP_BYTES,
                                       "effective_bytes": PROCESS_AS_CAP_BYTES,
                                       "hard_bytes": PROCESS_AS_CAP_BYTES,
                                       "vm_size_before_bytes": 1 * 1024 * 1024}
        evidence["final_status"]["malformed_batches"] = 1
        self.assertFalse(evidence_complete(evidence))
        evidence["final_status"]["malformed_batches"] = 0
        evidence["uploaded_objects"][0]["sha256"] = "wrong"
        self.assertFalse(evidence_complete(evidence))

    def test_parses_launcher_and_allocator_records(self):
        logs = (b"GRANULAR_TELEMETRY_LAUNCHER_RLIMIT_AS requested_bytes=41943040 effective_bytes=41943040 hard_bytes=41943040 vm_size_before_bytes=196608\n"
                b"GRANULAR_TELEMETRY_RUST_ALLOCATOR boundary=startup cap_bytes=32505856 live_bytes=548 high_water_bytes=548 denied_allocations=0 coverage=rust_global_alloc_only\n"
                b"GRANULAR_TELEMETRY_RUST_ALLOCATOR boundary=shutdown cap_bytes=32505856 live_bytes=84435 high_water_bytes=1223059 denied_allocations=0 coverage=rust_global_alloc_only\n")
        self.assertEqual(parse_launcher_rlimit(logs)["effective_bytes"], PROCESS_AS_CAP_BYTES)
        snapshots = parse_allocator_snapshots(logs)
        self.assertEqual({item["boundary"] for item in snapshots}, {"startup", "shutdown"})
        self.assertEqual({item["cap_bytes"] for item in snapshots}, {RUST_ALLOCATOR_CAP_BYTES})
        self.assertNotEqual(parse_launcher_rlimit(logs)["effective_bytes"], snapshots[0]["cap_bytes"])


if __name__ == "__main__":
    unittest.main()
