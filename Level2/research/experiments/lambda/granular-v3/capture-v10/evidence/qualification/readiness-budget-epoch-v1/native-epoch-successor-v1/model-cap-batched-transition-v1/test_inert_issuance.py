import importlib.util,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
H=Path(__file__).resolve().parent;sp=importlib.util.spec_from_file_location('inert_issuer',H/'issue_inert_source_authority.py');m=importlib.util.module_from_spec(sp);sp.loader.exec_module(m)
class IssuerTests(unittest.TestCase):
 def test_no_untyped_or_budget_decision_can_issue(self):
  for doc in ({'owner_approved':True},{'status':m.i.INERT_MODE,'authority_issuance_authorized':True,'cap_activation_authorized':True,'query_dispatch_authorized':False,'owner_consent':None}):
   with patch.object(m.i,'bound',return_value=json.dumps(doc).encode()):
    with self.assertRaisesRegex(ValueError,'INERT_ISSUANCE_DECISION_REQUIRED'):m.issue_material(Path('/unused'),{})
 def test_source_only_decision_must_pin_exact_issuer_and_installer(self):
  d={'status':m.i.INERT_MODE,'authority_issuance_authorized':True,'cap_activation_authorized':False,'query_dispatch_authorized':False,'owner_consent':None,'issuer_sha256':'0'*64,'installer_sha256':'0'*64}
  with patch.object(m.i,'bound',return_value=json.dumps(d).encode()):
   with self.assertRaisesRegex(ValueError,'ISSUER_INSTALLER_PIN'):m.issue_material(Path('/unused'),{})
 def test_unbound_real_draft_preserves_entire_original_budget_and_native_scope(self):
  root=next(p for p in H.parents if(p/'python/record_command.py').is_file());d=json.loads((H/'combined-stage-v4/derivation.json').read_bytes());old=json.loads((root/m.i.OLD_AUTH).read_bytes());new=d['authority_draft'];mutable={'status','normalized_gate_sha256','readiness_epoch_controller_patches','cumulative_controller_patches'};self.assertEqual(set(old),set(new));self.assertTrue(all(new[k]==old[k]for k in old if k not in mutable));self.assertEqual(new['original_budget_contract'],old['original_budget_contract']);self.assertEqual(new['approved_scope'],old['approved_scope'])
if __name__=='__main__':unittest.main()
