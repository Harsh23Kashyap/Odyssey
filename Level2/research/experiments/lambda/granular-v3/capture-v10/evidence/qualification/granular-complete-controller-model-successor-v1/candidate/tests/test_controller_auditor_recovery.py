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



class ReconcileAuditorClosureTests(unittest.TestCase):
    def run_case(self, settlement_error=None, close_error=None, durable=False):
        from unittest.mock import Mock
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);attempt_id=str(uuid.uuid4());base=root/'attempt';base.mkdir()
            request={'attempt_id':attempt_id,'cell_id':'cell-1'}
            request_path=base/'request.json';request_path.write_text(json.dumps(request))
            payload=base/'invoke-response.bin';payload.write_bytes(b'response')
            metadata=base/'invoke-metadata.json';metadata.write_text('{}')
            proof=root/'proof.json';proof.write_text(json.dumps({'kind':'FINAL_INVOKE_RESPONSE',
                'attempt_id':attempt_id,'response_sha256':sha(payload),'metadata_sha256':sha(metadata)}))
            ledger=controller.ledger_path(root,'readiness');ledger.parent.mkdir(parents=True,exist_ok=True)
            dispatch={'record_type':'DISPATCH','attempt_id':attempt_id,'cell_id':'cell-1',
                'request_path':str(request_path.relative_to(root)),'request_sha256':sha(request_path)}
            ledger.write_text(json.dumps(dispatch)+'\n')
            orders=root/'evidence/orders';orders.mkdir(parents=True)
            (orders/'readiness.json').write_text(json.dumps([{'cell_id':'cell-1'}]))
            auditor=Mock();auditor.close.side_effect=close_error
            lambda_client=Mock();outcome={'record_type':'OUTCOME','attempt_id':attempt_id,'cell_id':'cell-1','cohort':'test'}
            def settle(*args,**kwargs):
                self.assertIs(kwargs['auditor'],auditor)
                if durable:controller.append_jsonl(ledger,outcome)
                if settlement_error is not None:raise settlement_error
                return outcome
            with patch.object(controller,'session_clients',return_value=(object(),lambda_client,object(),{})), \
                 patch.object(controller,'create_archive_auditor_client',return_value=auditor), \
                 patch.object(controller,'settle_response',side_effect=settle) as settle_mock:
                caught=None;result=None
                try:result=controller.resolve_attempt(root,'readiness',attempt_id,proof,
                    config={'blocks':{'readiness':{'cells':1,'cap':1}}})
                except BaseException as error:caught=error
                auditor.close.assert_called_once_with();settle_mock.assert_called_once()
                lambda_client.invoke.assert_not_called()
                rows=controller.read_records(ledger)
                self.assertEqual(sum(r['record_type']=='DISPATCH' for r in rows),1)
                self.assertEqual(sum(r['record_type']=='OUTCOME' for r in rows),int(durable))
                receipts=[json.loads(p.read_text()) for p in base.glob('recovery-auditor-close-error-*.json')]
                self.assertEqual(len(receipts),int(close_error is not None))
                if receipts:
                    self.assertEqual(receipts[0]['error_type'],type(close_error).__name__)
                    self.assertFalse(receipts[0]['worker_reinvoked'])
                if durable:
                    before=ledger.read_bytes()
                    with self.assertRaisesRegex(ValueError,'NOT_AN_UNRESOLVED_ATTEMPT'):
                        controller.resolve_attempt(root,'readiness',attempt_id,proof,
                            config={'blocks':{'readiness':{'cells':1,'cap':1}}})
                    self.assertEqual(ledger.read_bytes(),before)
                    auditor.close.assert_called_once_with();settle_mock.assert_called_once()
                return caught,result

    def test_success_closes_exactly_once(self):
        error,result=self.run_case(durable=True)
        self.assertIsNone(error);self.assertFalse(result['attempt_cap_refunded'])

    def test_presettlement_failure_closes_and_preserves_original(self):
        original=ValueError('settlement failed')
        error,_=self.run_case(settlement_error=original)
        self.assertIs(error,original)

    def test_postsettlement_cache_hold_closes_without_duplicate_outcome(self):
        from remote_archive import CacheHoldError
        original=CacheHoldError('after outcome')
        error,_=self.run_case(settlement_error=original,durable=True)
        self.assertIs(error,original)

    def test_close_failure_records_secondary_without_masking_cache_hold(self):
        from remote_archive import CacheHoldError
        original=CacheHoldError('after outcome')
        error,_=self.run_case(settlement_error=original,close_error=RuntimeError('close failed'),durable=True)
        self.assertIs(error,original)
        self.assertIn('AUDITOR_CLOSE_FAILED:RuntimeError',error.__notes__)

    def test_close_failure_after_success_propagates_without_undoing_outcome(self):
        close=RuntimeError('close failed')
        error,_=self.run_case(close_error=close,durable=True)
        self.assertIs(error,close)

if __name__ == '__main__':
    unittest.main()
