#!/usr/bin/env python3
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).with_name('issue_local_qualification_v12.py')
spec = importlib.util.spec_from_file_location('issue_local_qualification_v12', SCRIPT)
issuer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(issuer)

class V12IssuerTemplateTests(unittest.TestCase):
    def test_review_template_is_candidate_and_disposable_hash_bound(self):
        v = {'candidate_path':'candidate.json','candidate_sha256':'c'*64,
             'canonical_precondition_sha256':'a'*64,'source_freeze_sha256':'b'*64,
             'build_manifest_sha256':'d'*64,'sidecar_sha256':'e'*64,
             'compatibility_sha256':'f'*64,'proof_sha256':'1'*64,
             'prior_evidence_rows':1571,'added_evidence_rows':6,'total_evidence_rows':1577}
        d = {'status':'PASS','candidate_sha256':'c'*64,
             'validators':['campaign.telemetry_resource_contract','campaign.require_telemetry_allocation_qualification'],
             'scope':'DISPOSABLE_TEMP_ROOT_ONLY','canonical_modified':False,'aws_calls':0,'reserve_access':False}
        review = issuer.review_template(v,d)
        self.assertEqual(review['status'],'PENDING_ROOT_REVIEW')
        self.assertEqual(review['candidate_sha256'],d['candidate_sha256'])
        self.assertEqual(review['disposable_validation'],d)
        self.assertFalse(review['fresh_runtime_qualification_claimed'])
        self.assertFalse(review['main_campaign_admitted'])

    def test_safe_relative_file_rejects_traversal_and_symlink(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td); (root/'ok').write_text('x')
            self.assertEqual(issuer.relfile(root,'ok').read_text(),'x')
            with self.assertRaisesRegex(ValueError,'UNSAFE_EVIDENCE_PATH'):
                issuer.relfile(root,'../escape')
            (root/'link').symlink_to(root/'ok')
            with self.assertRaisesRegex(ValueError,'SYMLINK_EVIDENCE_PATH'):
                issuer.relfile(root,'link')

    def test_review_verifier_rejects_changed_review_and_nonapproved(self):
        v={'candidate_path':'x','candidate_sha256':'c'*64,'canonical_precondition_sha256':'a'*64,
           'source_freeze_sha256':'b'*64,'build_manifest_sha256':'d'*64,'sidecar_sha256':'e'*64,
           'compatibility_sha256':'f'*64,'proof_sha256':'1'*64,'prior_evidence_rows':1571,
           'added_evidence_rows':6,'total_evidence_rows':1577}
        d={'status':'PASS','candidate_sha256':'c'*64}
        review=issuer.review_template(v,d); review.update(status='APPROVED',reviewer='root')
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/'review.json'; path.write_text(json.dumps(review))
            with self.assertRaisesRegex(ValueError,'REVIEW_RECEIPT_MISSING_OR_HASH_MISMATCH'):
                issuer.verify_review(path,'0'*64,v,d)
            self.assertEqual(issuer.verify_review(path,issuer.sha(path),v,d)['reviewer'],'root')
            path.write_text(json.dumps({**review,'candidate_sha256':'9'*64}))
            with self.assertRaisesRegex(ValueError,'REVIEW_SCOPE_MISMATCH'):
                issuer.verify_review(path,issuer.sha(path),v,d)

if __name__=='__main__': unittest.main()
