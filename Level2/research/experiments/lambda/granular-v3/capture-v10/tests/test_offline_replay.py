import json
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'python'))
from actions import atomic_create_json, append_jsonl, digest
from archive import create_manifest
from controller import export_block, read_records
from offline_replay import deny_external_io, replay
import models
from test_models import row, record


class ReplayTests(unittest.TestCase):
    def test_scoped_network_and_child_process_denial(self):
        with deny_external_io():
            with self.assertRaisesRegex(RuntimeError, 'DENIED'):
                socket.create_connection(('example.com', 443))
            with self.assertRaisesRegex(RuntimeError, 'DENIED'):
                subprocess.Popen(['true'])

    def test_actual_model_predictions_derived_tables_and_report_regenerate(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'python').mkdir()
            for name in ('controller.py','application_timing.py','plan_diff.py','rust_debug.py','operations.py','actions.py'):
                (root / 'python' / name).write_bytes((Path(__file__).resolve().parents[1] / 'python' / name).read_bytes())
            config = {'campaign_id': 'test', 'blocks': {'confirmation': {'conditioning': 0, 'retained': 1, 'cap': 2}}}
            atomic_create_json(root / 'config/campaign.json', config)
            rec = record(2, 'confirmation'); rec.update(process_uuid='p', identities={})
            cell = dict(rec['spec'], cell_id=rec['cell_id'])
            atomic_create_json(root / 'evidence/orders/confirmation.json', [cell])
            bundle = models.freeze([row(i) for i in range(15)])
            atomic_create_json(root / 'evidence/models/frozen.json', bundle)
            request = {'campaign_id': 'test', 'block': 'confirmation', 'cell_id': rec['cell_id'],
                'attempt_id': rec['attempt_id'], 'spec': rec['spec'], 'expected_identities': {},
                'preinvoke_snapshot': rec['feature_snapshots']['preinvoke']}
            request_path = root / 'evidence/attempts/request.json'; atomic_create_json(request_path, request)
            pred = models.receipt(bundle, dict(request, feature_snapshots=rec['feature_snapshots']))
            rec['prediction_receipt_sha256'] = pred['receipt_sha256']; rec['dispatch_started_utc_ns'] = pred['issued_utc_ns'] + 1
            append_jsonl(root / 'evidence/predictions/confirmation.jsonl', pred)
            ledger = root / 'evidence/raw/confirmation.jsonl'
            append_jsonl(ledger, {'record_type': 'DISPATCH', 'attempt_id': rec['attempt_id'], 'cell_id': rec['cell_id'],
                'request_path': str(request_path.relative_to(root)), 'request_sha256': digest(request_path)})
            flags = {key: rec[key] for key in ('benchmark_eligible', 'trace_complete', 'archive_complete')}
            append_jsonl(ledger, {'record_type': 'OUTCOME', 'attempt_id': rec['attempt_id'], 'cell_id': rec['cell_id'],
                'block': 'confirmation', 'cohort': 'retained', 'observation': rec, 'qualification': flags})
            derived = root / 'evidence/derived/confirmation.jsonl'; export_block(root, 'confirmation', derived)
            states = json.loads(derived.with_suffix('.cells.json').read_text())['cells']
            report = models.evaluate(bundle, read_records(derived), [pred], 1, states)
            atomic_create_json(root / 'evidence/reports/confirmation.json', report)
            manifest = root / 'archive.json'; create_manifest(root, [root / 'config', root / 'evidence', root / 'python'], manifest)
            result = replay(root, manifest, root / 'replayed')
            self.assertEqual(result['status'], 'OFFLINE_DERIVATIONS_PREDICTIONS_AND_REPORT_REPRODUCED')
            self.assertEqual(result['prediction_count'], 1)
            self.assertTrue(result['report_match'])
            self.assertTrue(result['derived_comparisons'][0]['derivation_provenance_match'])
            self.assertTrue(any(str(path).endswith('.provenance.json') for path in result['artifact_paths']))
            # Analysis replay remains real with an explicitly declared evicted raw payload.
            # Actual remote registration/restore is exercised separately in test_remote_closure.
            from unittest.mock import patch
            import hashlib
            payload=b'raw trace'; relative='evidence/attempts/trace/chunk.gtrace'
            reference={'path':relative,'bytes':len(payload),'sha256':hashlib.sha256(payload).hexdigest(),
                'remote':{'bucket':'b','key':'raw','bytes':len(payload),'sha256':hashlib.sha256(payload).hexdigest()}}
            remote_manifest=root/'remote-archive.json'
            with patch('remote_archive.external_references',return_value=[reference]), patch('remote_archive.raw_remote_objects',return_value=[]):
                create_manifest(root,[root/'config',root/'evidence',root/'python'],remote_manifest,
                    remote_references=[reference],remote_objects=[])
                with self.assertRaisesRegex(ValueError,'ARCHIVE_CONTENT_MISMATCH'):
                    replay(root,remote_manifest,root/'strict-replay')
                analysis=replay(root,remote_manifest,root/'analysis-replayed',archive_scope='local-analysis')
                self.assertTrue(analysis['report_match'])
                self.assertEqual(analysis['archive_integrity']['external_only_files'],1)
                self.assertFalse(analysis['archive_integrity']['remote_availability_audited'])
                self.assertFalse(analysis['raw_payload_rehydration_performed'])
                self.assertEqual(analysis['archive_scope'],'local-analysis')
                with self.assertRaisesRegex(ValueError,'LOCAL_SCOPE'):
                    replay(root,remote_manifest,root/'bad-scope',archive_scope='remote-complete')



if __name__ == '__main__':
    unittest.main()
