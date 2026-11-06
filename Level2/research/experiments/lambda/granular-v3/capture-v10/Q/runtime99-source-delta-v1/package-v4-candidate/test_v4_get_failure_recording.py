"""Pure regression for preserving GET request metadata on ClientError."""
from __future__ import annotations

import importlib.util
from pathlib import Path
import unittest

UPLOADER = Path(__file__).with_name("preserve_runtime99_source_package_v4_candidate.py")
spec = importlib.util.spec_from_file_location("runtime99_v4_uploader_under_test", UPLOADER)
assert spec is not None and spec.loader is not None
uploader = importlib.util.module_from_spec(spec)
spec.loader.exec_module(uploader)


class FakeClientError(Exception):
    def __init__(self):
        super().__init__("private fake error message must not be copied")
        self.response = {
            "Error": {"Code": "503", "Message": "must-not-be-logged"},
            "ResponseMetadata": {"HTTPStatusCode": 503, "RequestId": "fake-get-request-123"},
        }


class GetFailureRecordingTest(unittest.TestCase):
    def test_none_get_slot_is_initialized_and_request_id_retained(self):
        obj = {"get": None, "status": "PENDING"}
        err = FakeClientError()
        details = uploader.record_get_client_error(obj, err)
        self.assertEqual(details, {"http_status": 503, "request_id": "fake-get-request-123", "error_code": "503"})
        self.assertEqual(obj["get"], {**details, "failed": True})
        self.assertNotIn("Message", obj["get"])
        self.assertNotIn("private fake error message", str(obj["get"]))

    def test_existing_response_metadata_is_preserved(self):
        obj = {"get": {"http_status": 503, "request_id": "response-seen"}}
        result = uploader.update_get_record(obj, {"failed": True, "error_class": "ReadFailure"})
        self.assertIs(result, obj["get"])
        self.assertEqual(result["http_status"], 503)
        self.assertEqual(result["request_id"], "response-seen")
        self.assertTrue(result["failed"])


if __name__ == "__main__":
    unittest.main()
