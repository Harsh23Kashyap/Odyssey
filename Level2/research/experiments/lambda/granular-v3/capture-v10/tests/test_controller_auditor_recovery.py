import base64
import hashlib
import json
import sys
import tempfile
import uuid
from pathlib import Path
import unittest
from unittest.mock import patch

STAGE = Path(__file__).resolve().parent
ROOT = STAGE.parents[3]
sys.path[:0] = [str(STAGE), str(ROOT / "python")]
import controller


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class AuditorBlockModeTests(unittest.TestCase):
    def test_reserve_flag_is_capability_not_normal_mode_selector(self):
        self.assertTrue(controller.archive_auditor_block_enabled(
            {"reserve_integrity_only_enabled": True}, "readiness"))
        self.assertTrue(controller.archive_auditor_block_enabled(
            {"reserve_integrity_only_enabled": False}, "readiness"))
        self.assertTrue(controller.archive_auditor_block_enabled(
            {"reserve_integrity_only_enabled": True}, "reserve"))
        self.assertFalse(controller.archive_auditor_block_enabled(
            {"reserve_integrity_only_enabled": False}, "reserve"))

    def test_reconcile_forwards_the_ledger_block_to_the_auditor_factory(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            block = "readiness"
            attempt_id = str(uuid.uuid4())
            base = root / "attempt"
            base.mkdir()
            request = {"attempt_id": attempt_id, "cell_id": "cell-1"}
            request_path = base / "request.json"
            request_path.write_text(json.dumps(request))
            proof_path = root / "proof.json"
            payload_path = base / "invoke-response.bin"
            metadata_path = base / "invoke-metadata.json"
            payload_path.write_bytes(b"response")
            metadata_path.write_text(json.dumps({"LogResult": base64.b64encode(b"").decode()}))
            proof_path.write_text(json.dumps({"kind": "FINAL_INVOKE_RESPONSE",
                "attempt_id": attempt_id, "response_sha256": sha(payload_path),
                "metadata_sha256": sha(metadata_path)}))

            ledger = controller.ledger_path(root, block)
            ledger.parent.mkdir(parents=True, exist_ok=True)
            ledger.write_text(json.dumps({"record_type": "DISPATCH", "attempt_id": attempt_id,
                "cell_id": "cell-1", "request_path": str(request_path.relative_to(root)),
                "request_sha256": sha(request_path)}) + "\n")
            orders = root / "evidence/orders"
            orders.mkdir(parents=True)
            (orders / "readiness.json").write_text(json.dumps([{"cell_id": "cell-1"}]))

            captured = {}
            def auditor_factory(_root, _config, _session, received_block):
                captured["block"] = received_block
                return None
            with patch.object(controller, "session_clients", return_value=(object(), None, object(), {})), \
                 patch.object(controller, "create_archive_auditor_client", side_effect=auditor_factory), \
                 patch.object(controller, "settle_response", return_value={"cohort": "test"}):
                result = controller.resolve_attempt(root, block, attempt_id, proof_path,
                    config={"blocks": {block: {"cells": 1, "cap": 1}}})
            self.assertEqual(captured["block"], block)
            self.assertEqual(result["recovery"], "FINAL_INVOKE_RESPONSE")
            self.assertFalse(result["attempt_cap_refunded"])


if __name__ == "__main__":
    unittest.main()
