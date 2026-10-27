import importlib.util,json,tempfile,types,unittest
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).resolve().parent

def module(name):
 spec=importlib.util.spec_from_file_location(name,HERE/(name+'.py'));m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
issuer=module('issue_local_qualification_v13');prepare=module('prepare_renewal_v13')

def values():
 return {'candidate_path':'candidate.json','candidate_sha256':'c'*64,'canonical_precondition_sha256':'a'*64,'source_freeze_sha256':'b'*64,'build_manifest_sha256':'d'*64,'sidecar_sha256':'e'*64,'compatibility_sha256':'f'*64,'proof_sha256':'1'*64,'prior_evidence_rows':1577,'added_evidence_rows':6,'total_evidence_rows':1583}

class RecipeTests(unittest.TestCase):
 def test_review_is_pending_and_binds_26_ids_and_disposable_result(self):
  v=values();disp={'status':'PASS','candidate_sha256':v['candidate_sha256']};review=issuer.review_template(v,disp)
  self.assertEqual(review['status'],'PENDING_ROOT_REVIEW');self.assertEqual(review['accepted_readiness_count'],26);self.assertEqual(review['disposable_validation'],disp);self.assertFalse(review['fresh_runtime_qualification_claimed']);self.assertFalse(review['main_campaign_admitted'])
 def test_safe_paths_reject_escape_and_symlink(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td);(root/'good').write_text('x');(root/'link').symlink_to(root/'good')
   self.assertEqual(issuer.relfile(root,'good').read_text(),'x')
   for rel in ('../bad','/tmp/bad','link'):
    with self.assertRaises(ValueError):issuer.relfile(root,rel)
 def test_review_rejects_unapproved_or_changed_bound_field(self):
  v=values();disp={'status':'PASS','candidate_sha256':v['candidate_sha256']};review=issuer.review_template(v,disp)
  with tempfile.TemporaryDirectory() as td,patch.object(issuer,'ROOT',Path(td)):
   p=Path(td)/'review.json';p.write_text(json.dumps(review))
   with self.assertRaises(ValueError):issuer.verify_review(p,issuer.sha(p),v,disp)
   review.update(status='APPROVED',reviewer='Codex root synthetic fixture');p.write_text(json.dumps(review));self.assertEqual(issuer.verify_review(p,issuer.sha(p),v,disp)['status'],'APPROVED')
   p.write_text(json.dumps({**review,'accepted_readiness_count':25}))
   with self.assertRaises(ValueError):issuer.verify_review(p,issuer.sha(p),v,disp)
 def test_actual_prior_v12_ancestry_25_ids_and_rows_remains_intact(self):
  old=prepare.load_json(prepare.CANONICAL,'MISSING');self.assertEqual(prepare.sha(prepare.CANONICAL),prepare.OLD_CANONICAL_SHA256);self.assertEqual(len(old['evidence']),1577)
  ctx,proof=prepare.verify_prior_rebind(old);self.assertEqual(len(ctx['accepted_readiness_attempt_ids']),25);self.assertEqual(proof['status'],'LOCAL_IDENTICAL_RUNTIME_CONTROLLER_CONTEXT_REBIND_PROOF')
 def test_issuer_rolls_back_exact_bytes_after_production_validator_rejection(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td).resolve();canonical=root/'evidence/qualification/telemetry-allocation-x86.json';canonical.parent.mkdir(parents=True);raw=b'{"outcome":"PASS","old":true}\n';canonical.write_bytes(raw)
   (root/'config').mkdir();(root/'config/campaign.json').write_text('{}');(root/'config/telemetry-allocation-contract-v2.json').write_text('{}')
   review=root/'review.json';review.write_text('{"reviewer":"Codex root synthetic fixture"}')
   v={**values(),'canonical_precondition_sha256':issuer.sha(canonical),'candidate':{'controller_context_rebind':{},'outcome':'PASS'}}
   fake=types.SimpleNamespace(telemetry_resource_contract=lambda *_:(_ for _ in ()).throw(ValueError('synthetic rejection')),require_telemetry_allocation_qualification=lambda *_:None)
   with patch.object(issuer,'ROOT',root),patch.object(issuer,'CANONICAL',canonical),patch.object(issuer,'HISTORY',root/'evidence/qualification/history'),patch.object(issuer,'validate_candidate',return_value=v),patch.object(issuer,'disposable_validate',return_value={'status':'PASS'}),patch.object(issuer,'verify_review',return_value={'status':'APPROVED'}),patch.dict('sys.modules',{'campaign':fake}):
    result=issuer.issue(root/'candidate.json',review,issuer.sha(review),root/'issuance')
   self.assertEqual(result['status'],'ROLLED_BACK_AFTER_VALIDATOR_REJECTION');self.assertEqual(canonical.read_bytes(),raw);self.assertEqual(next((root/'evidence/qualification/history').glob('*.json')).read_bytes(),raw)
if __name__=='__main__':unittest.main()
