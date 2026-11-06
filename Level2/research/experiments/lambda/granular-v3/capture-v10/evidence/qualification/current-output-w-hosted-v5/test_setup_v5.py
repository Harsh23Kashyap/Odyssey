import importlib.util,json,unittest
from pathlib import Path
HERE=Path(__file__).resolve().parent
s=importlib.util.spec_from_file_location('W5setup',HERE/'setup_read_secrets_v5.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
class Setup(unittest.TestCase):
 def test_actual_v5_contract_six_objects_validate_without_network(self):m.validate_expected_contract(json.loads((HERE/'inputs-v5.json').read_bytes()));self.assertEqual(m.URL_SECONDS,3600);self.assertEqual(m.MIN_REMAINING_SECONDS,600);self.assertEqual(m.RECEIPT,HERE/'read-secret-setup-v5.json')
 def test_changed_source_object_refuses(self):
  c=json.loads((HERE/'inputs-v5.json').read_bytes());c['objects']['source']['sha256']='0'*64
  with self.assertRaisesRegex(SystemExit,'EXACT_SIX_CONTRACT_OBJECTS_REQUIRED'):m.validate_expected_contract(c)
 def test_only_three_versioned_substitutions_from_preserved_v4(self):
  old=(HERE.parent/'current-output-w-hosted-v4/setup_read_secrets_v4.py').read_text();self.assertEqual((HERE/'setup_read_secrets_v5.py').read_text(),old.replace('inputs-v4.json','inputs-v5.json').replace('read-secret-setup-v4.json','read-secret-setup-v5.json').replace('CURRENT_OUTPUT_W_V4_BUILD','CURRENT_OUTPUT_W_V5_BUILD'))
if __name__=='__main__':unittest.main()
