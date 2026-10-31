import ast,hashlib,json,unittest
from pathlib import Path
H=Path(__file__).resolve().parent;R=H.parents[2];Q=H.parent
class Minimal(unittest.TestCase):
 def test_exact78_refs64managed_and_only_four_v5_changes(self):
  plan=json.loads((H/'composition.json').read_bytes());old=json.loads((Q/'granular-complete-controller-model-successor-v5/composition.json').read_bytes());self.assertEqual(len(plan['source_files']),78);self.assertEqual(plan['managed_subject_count'],64);self.assertEqual(len(plan['changed_paths']),24);self.assertEqual(sum(x['before_ref']is None for x in plan['source_files']),3);self.assertEqual(set(plan['changed_from_v5']),{'python/campaign.py','python/model_production_adapter/cli.py','python/calibration_epoch_auditor_contract.json','python/model_production_adapter/runtime/adapter-pins.json'})
  by_name={x['active_path']:x for x in plan['source_files']};oldby={x['active_path']:x for x in old['source_files']}
  for name,row in by_name.items():
   p=R/row['candidate_ref']['path'];raw=p.read_bytes();self.assertEqual(len(raw),row['candidate_ref']['bytes']);self.assertEqual(hashlib.sha256(raw).hexdigest(),row['candidate_ref']['sha256'])
   if name not in plan['changed_from_v5']:self.assertEqual(row['candidate_ref']['sha256'],oldby[name]['candidate_ref']['sha256'])
  contract=json.loads((H/'candidate/python/calibration_epoch_auditor_contract.json').read_bytes());oldcontract=json.loads((R/oldby['python/calibration_epoch_auditor_contract.json']['candidate_ref']['path']).read_bytes());self.assertEqual(set(contract['managed_source_hashes']),set(oldcontract['managed_source_hashes']))
  for name,sha in contract['managed_source_hashes'].items():self.assertEqual(sha,by_name[name]['candidate_ref']['sha256'])
  for name in ['issuer-pins.json','runtime/adapter-pins.json']:
   pins=json.loads((H/'candidate/python/model_production_adapter'/name).read_bytes())
   for target,sha in pins.items():
    p=R/by_name[target]['candidate_ref']['path']if target in by_name else R/target;self.assertEqual(hashlib.sha256(p.read_bytes()).hexdigest(),sha)
 def test_frontdoor_exact_and_native_science_defaults_unchanged(self):
  front=Q/'schema4-runbook-frontdoor-candidate-v2/candidate/python'
  for name in ['campaign.py','model_production_adapter/cli.py']:self.assertEqual((H/'candidate/python'/name).read_bytes(),(front/name).read_bytes())
  def functions(p):return {x.name:ast.dump(x,include_attributes=False)for x in ast.parse(p.read_text()).body if isinstance(x,ast.FunctionDef)}
  a=functions(Q/'granular-complete-controller-model-successor-v5/candidate/python/campaign.py');b=functions(H/'candidate/python/campaign.py');self.assertEqual(set(a),set(b))
  for name in a:
   if name!='main':self.assertEqual(a[name],b[name],name)
  plan=json.loads((H/'composition.json').read_bytes());names={x['active_path']for x in plan['source_files']};self.assertFalse(names&{'python/epoch_static.py','python/epoch_dynamic.py','python/frozen_operation_authority.py','python/frozen_native_capsule.py','python/operation_native_lease.py','python/auditor_operation_static.py','python/source_byte_pass.py'});self.assertNotIn('--frozen-operation',(H/'candidate/python/campaign.py').read_text())
