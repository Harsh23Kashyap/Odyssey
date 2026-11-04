"""Isolated consent-continuation fixtures; never issue new owner approvals."""
import copy
import json
from pathlib import Path
from unittest.mock import patch
import tempfile
import unittest
from actions import append_jsonl,atomic_create_json,artifact,digest
from budget_policy import (CONTINUATION_FIXED,CONTINUATION_CAMPAIGN,CONTINUATION_R10_CAMPAIGN,HISTORICAL_ROOTS,
    ORIGINAL,READINESS_CELL_AMENDMENT_PATH,validate_phase_continuation,validate_phase_continuation_r10)
from controller import shared_budget_summary,assert_dispatch_budget,ledger_path
from remote_archive import policy,CacheHoldError
from archive import source_paths

PACKAGE=Path(__file__).resolve().parents[1]

class ContinuationTests(unittest.TestCase):
 def setUp(self):
  temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
  self.family=Path(temp.name).resolve();self.root=self.family/'capture-v9';self.root.mkdir()
  self.config=json.loads((PACKAGE/'config/campaign.json').read_text())
  self.config['campaign_id']=CONTINUATION_CAMPAIGN
  self.config['related_campaign_roots']=list(HISTORICAL_ROOTS)
  self.config['blocks']={k:{'cells':v//cap,'cap':cap} for k,v in ORIGINAL.items()
   for cap in [2 if k in ('readiness','stress') else 8 if k in ('calibration','overhead','auxiliary') else 1 if k=='faults' else 24]}
  self.config['blocks']['readiness'].update(conditioning=0,retained=1)
  approval_ref=self.config.get('shared_budget_amendment',{})
  approval_path=PACKAGE/approval_ref.get('approval_path','')
  if not approval_path.is_file():
   self.skipTest('R9 continuation tests require the R9-scoped approval; it is intentionally not copied into R10')
  self.folder=self.root/'evidence/receipts/approvals/phase-continuation-r9';self.folder.mkdir(parents=True)
  def snap(path,name):
   target=self.folder/name;target.write_bytes(path.read_bytes());return artifact(target,self.root)
  rows=[]
  for i,relative in enumerate(HISTORICAL_ROOTS):
   old=(self.root/relative).resolve();cfg=copy.deepcopy(self.config)
   cfg['campaign_id']='lambda-granular-v3-capture-r8' if i==8 else f'SYNTHETIC_HISTORICAL_{i}'
   atomic_create_json(old/'config/campaign.json',cfg)
   row={'root_relative':relative,'campaign_id':cfg['campaign_id'],'configuration':snap(old/'config/campaign.json',f'{i}-config.json')}
   count=41 if i==0 else 19 if i==8 else 0
   if count:
    for n in range(count):append_jsonl(ledger_path(old,'readiness'),{'record_type':'DISPATCH','attempt_id':f'test-{i}-{n}'})
    row['readiness']={'status':'PRESENT','dispatches':count,'snapshot':snap(ledger_path(old,'readiness'),f'{i}-readiness.jsonl')}
   else:row['readiness']={'status':'ABSENT','dispatches':0}
   rows.append(row)
  original={}
  for name in ('shared_budget_amendment','local_archive_cache'):
   ref=self.config[name];p=self.root/ref['approval_path'];p.parent.mkdir(parents=True,exist_ok=True)
   p.write_bytes((PACKAGE/ref['approval_path']).read_bytes());original[name]=artifact(p,self.root)
  freeze=self.root/'../capture-v8/evidence/source/freeze.json';atomic_create_json(freeze,{'fixture':'synthetic source index, not a deployment'})
  self.proof=dict(CONTINUATION_FIXED,original_consents=original,historical_campaigns=rows,
   predecessor_source_freeze=snap(freeze,'predecessor-source-freeze.json'),
   interpretation='SYNTHETIC_TEMPORARY_TEST_ENGINEERING_DERIVATION_NOT_NEW_OWNER_CONSENT')
  self.proofpath=self.folder/'derivation.json';self.save()

 def save(self):
  self.proofpath.write_text(json.dumps(self.proof))
  for name in ('shared_budget_amendment','local_archive_cache'):
   self.config[name].update(derivation_path=str(self.proofpath.relative_to(self.root)),derivation_sha256=digest(self.proofpath))
  path=self.root/'config/campaign.json';path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(self.config))

 def test_exact_remaining_budget_and_cache_scope(self):
  summary=shared_budget_summary(self.root,self.config)
  self.assertEqual(summary['blocks']['readiness'],{'dispatches':60,'allocation':121,'remaining':61})
  self.assertEqual(summary['attempt_ceiling'],15584);self.assertFalse(summary['allocation_policy']['new_owner_consent'])
  self.assertEqual(policy(self.root,self.config)['max_bytes'],16*1024**3)
  self.assertEqual(len(summary['campaigns']),10)

 def test_original_and_derived_bytes_in_source_closure(self):
  paths=source_paths(self.root);result=validate_phase_continuation(self.root,self.config)
  self.assertTrue(set(result['source_paths'])<=set(paths))
  self.assertIn(self.proofpath,paths)
  self.assertEqual(len(result['source_paths']),15)

 def test_missing_derivation_fails_budget_and_cache(self):
  self.proofpath.unlink()
  with self.assertRaisesRegex(ValueError,'BYTES_MISSING'):shared_budget_summary(self.root,self.config)
  with self.assertRaisesRegex(CacheHoldError,'DERIVATION_INVALID'):policy(self.root,self.config)

 def test_original_approval_mutation_fails(self):
  p=self.root/self.config['shared_budget_amendment']['approval_path'];p.write_bytes(p.read_bytes()+b' ')
  with self.assertRaisesRegex(ValueError,'HASH_MISMATCH'):validate_phase_continuation(self.root,self.config)

 def test_new_owner_approval_claim_in_derivation_rejected(self):
  self.proof['owner_approved']=True;self.save()
  with self.assertRaisesRegex(ValueError,'SCOPE_OR_LIMITS'):validate_phase_continuation(self.root,self.config)

 def test_shared_limit_and_global_cannot_increase(self):
  for field in ('shared_readiness_ceiling','global_attempt_ceiling'):
   with self.subTest(field=field):
    old=self.proof[field];self.proof[field]=old+1;self.save()
    with self.assertRaisesRegex(ValueError,'SCOPE_OR_LIMITS'):validate_phase_continuation(self.root,self.config)
    self.proof[field]=old;self.save()

 def test_typed_boolean_cannot_replace_integer(self):
  self.proof['schema_version']=True;self.save()
  with self.assertRaisesRegex(ValueError,'SCOPE_OR_LIMITS'):validate_phase_continuation(self.root,self.config)

 def test_all_historical_roots_required(self):
  self.config['related_campaign_roots'].pop()
  with self.assertRaisesRegex(ValueError,'ALL_HISTORICAL_ROOTS'):validate_phase_continuation(self.root,self.config)

 def test_historical_ledger_append_never_refunded(self):
  append_jsonl(self.root/'../capture-v8/evidence/raw/readiness.jsonl',{'record_type':'DISPATCH','attempt_id':'extra'})
  with self.assertRaisesRegex(ValueError,'HISTORICAL_LEDGER_CHANGED'):shared_budget_summary(self.root,self.config)

 def test_changed_historical_bytes_even_same_count_fail(self):
  p=self.root/'../capture-v8/evidence/raw/readiness.jsonl';p.write_bytes(p.read_bytes().replace(b'test-8-0',b'edit-8-0'))
  with self.assertRaisesRegex(ValueError,'HISTORICAL_LEDGER_CHANGED'):validate_phase_continuation(self.root,self.config)

 def test_absent_historical_ledger_cannot_appear(self):
  append_jsonl(self.root/'../capture-v3/evidence/raw/readiness.jsonl',{'record_type':'DISPATCH','attempt_id':'extra'})
  with self.assertRaisesRegex(ValueError,'HISTORICAL_LEDGER_APPEARED'):validate_phase_continuation(self.root,self.config)

 def test_local61_reaches_shared121_without_reset(self):
  for n in range(61):append_jsonl(ledger_path(self.root,'readiness'),{'record_type':'DISPATCH','attempt_id':f'new-{n}'})
  with self.assertRaisesRegex(RuntimeError,'SHARED_BLOCK_ATTEMPT_CAP_REACHED'):assert_dispatch_budget(self.root,self.config,'readiness')
  self.assertEqual(shared_budget_summary(self.root,self.config)['blocks']['readiness']['dispatches'],121)

 def test_local62_is_invalid_even_after_failed_resolution(self):
  for n in range(62):append_jsonl(ledger_path(self.root,'readiness'),{'record_type':'DISPATCH','attempt_id':f'new-{n}'})
  append_jsonl(ledger_path(self.root,'readiness'),{'record_type':'RESOLUTION','attempt_id':'new-0','status':'DEFINITE_REJECTION'})
  with self.assertRaisesRegex(ValueError,'LOCAL_REMAINING_LIMIT'):shared_budget_summary(self.root,self.config)

 def test_global_cap_dominates_remaining_readiness(self):
  for n in range(15524):append_jsonl(ledger_path(self.root,'faults'),{'record_type':'DISPATCH','attempt_id':f'global-{n}'})
  with self.assertRaisesRegex(RuntimeError,'GLOBAL_ATTEMPT_CAP_REACHED'):assert_dispatch_budget(self.root,self.config,'readiness')

 def test_changed_storage_bounds_fail_budget_and_cache(self):
  self.config['local_archive_cache']['max_bytes']+=1
  with self.assertRaisesRegex(ValueError,'STORAGE_SCOPE_CHANGED'):shared_budget_summary(self.root,self.config)
  with self.assertRaisesRegex(CacheHoldError,'STORAGE_SCOPE_CHANGED'):policy(self.root,self.config)

 def test_changed_predecessor_freeze_fails(self):
  (self.root/'../capture-v8/evidence/source/freeze.json').write_text('{}')
  with self.assertRaisesRegex(ValueError,'PREDECESSOR_SOURCE_FREEZE_CHANGED'):validate_phase_continuation(self.root,self.config)

 def test_other_blocks_and_local_cell_controls_cannot_change(self):
  self.config['blocks']['readiness'].update(cells=80,cap=1)
  with self.assertRaisesRegex(ValueError,'CURRENT_ALLOCATION'):validate_phase_continuation(self.root,self.config)

 def test_derivation_symlink_rejected(self):
  backup=self.folder/'backup.json';backup.write_bytes(self.proofpath.read_bytes());self.proofpath.unlink();self.proofpath.symlink_to(backup)
  with self.assertRaisesRegex(ValueError,'SYMLINK'):validate_phase_continuation(self.root,self.config)

 def test_source_closure_requires_every_snapshot(self):
  (self.root/self.proof['historical_campaigns'][0]['configuration']['path']).unlink()
  with self.assertRaisesRegex(ValueError,'BYTES_MISSING'):source_paths(self.root)

class R10ContinuationTests(unittest.TestCase):
 """R10 accounting fixture: 60 predecessor + 41 R9 = 101 of 181."""
 save=ContinuationTests.save
 def setUp(self):
  ContinuationTests.setUp(self)
  self.r9root=self.root
  for n in range(41):append_jsonl(ledger_path(self.r9root,'readiness'),{'record_type':'DISPATCH','attempt_id':f'r9-{n}'})
  self.root=self.family/'capture-v10';self.root.mkdir()
  self.config=copy.deepcopy(self.config)
  self.config['campaign_id']=CONTINUATION_R10_CAMPAIGN
  self.config['related_campaign_roots']=list(HISTORICAL_ROOTS)+['../capture-v9']
  # Keep the R10 +60 owner-consent fixture separate from the optional
  # delegated engineering decision, which has dedicated source-closure tests.
  self.config.pop('shared_allocation_engineering_decision',None)
  approval_ref=self.config['r10_readiness_amendment']
  approval_target=self.root/approval_ref['approval_path'];approval_target.parent.mkdir(parents=True,exist_ok=True)
  approval_target.write_bytes((PACKAGE/approval_ref['approval_path']).read_bytes())
  cell_approval=self.root/READINESS_CELL_AMENDMENT_PATH
  cell_approval.parent.mkdir(parents=True,exist_ok=True)
  cell_approval.write_bytes((PACKAGE/READINESS_CELL_AMENDMENT_PATH).read_bytes())
  self.folder=self.root/'evidence/receipts/approvals/phase-continuation-r9';self.folder.mkdir(parents=True)
  # Carry only byte-identical, already-approved artifacts and the existing
  # R9 derivation. This fixture records no new human consent.
  for name in ('shared_budget_amendment','local_archive_cache'):
   source=self.r9root/self.config[name]['approval_path']
   target=self.root/self.config[name]['approval_path'];target.parent.mkdir(parents=True,exist_ok=True)
   target.write_bytes(source.read_bytes())
   self.config[name]['derivation_path']='evidence/receipts/approvals/phase-continuation-r9/derivation.json'
   self.config[name]['derivation_sha256']=digest(self.proofpath)
  self.proofpath=self.folder/'derivation.json';self.proofpath.write_bytes((self.r9root/'evidence/receipts/approvals/phase-continuation-r9/derivation.json').read_bytes())
  config_path=self.root/'config/campaign.json';config_path.parent.mkdir(parents=True);config_path.write_text(json.dumps(self.config))

 def activate_test_decision(self, content=b'{"fixture":"synthetic decision source"}\n'):
  decision=self.root/'evidence/decisions/fixture.json';decision.parent.mkdir(parents=True,exist_ok=True)
  decision.write_bytes(content)
  self.config['shared_allocation_engineering_decision']={
   'decision_path':'evidence/decisions/fixture.json','decision_sha256':digest(decision)}
  (self.root/'config/campaign.json').write_text(json.dumps(self.config))
  return decision

 def test_r10_active_engineering_decision_bytes_are_in_source_closure(self):
  decision=self.activate_test_decision()
  self.assertIn(decision.resolve(),{path.resolve() for path in source_paths(self.root)})

 def test_r10_missing_engineering_decision_bytes_fail_source_closure(self):
  decision=self.activate_test_decision();decision.unlink()
  with self.assertRaisesRegex(ValueError,'R10_REALLOCATION_DECISION_MISSING_OR_SYMLINK'):
   source_paths(self.root)

 def test_r10_changed_engineering_decision_bytes_fail_source_closure(self):
  decision=self.activate_test_decision();decision.write_bytes(decision.read_bytes()+b' ')
  with self.assertRaisesRegex(ValueError,'R10_REALLOCATION_DECISION_HASH_MISMATCH'):
   source_paths(self.root)

 def test_r10_symlinked_engineering_decision_fails_source_closure(self):
  decision=self.activate_test_decision();target=self.root/'evidence/decisions/other.json'
  target.write_bytes(decision.read_bytes());decision.unlink();decision.symlink_to(target)
  with self.assertRaisesRegex(ValueError,'R10_REALLOCATION_DECISION_MISSING_OR_SYMLINK'):
   source_paths(self.root)

 def test_r10_owner_approval_is_in_archived_source_closure(self):
  path=(self.root/self.config['r10_readiness_amendment']['approval_path']).resolve()
  self.assertIn(path,{p.resolve() for p in source_paths(self.root)})

 def test_r10_resolves_approved_plus_sixty_and_preserves_other_allocations(self):
  # Preserve the legacy 181 allocation assertion; the current 231 overlay is
  # exercised separately with its actual contract and approval artifacts.
  with patch('readiness_budget_epoch_admission.overlay_readiness_allocation',
             side_effect=lambda root, config, allocations, policy: (allocations, policy)), \
       patch('fresh_qualification_budget_policy.overlay_allocations',
             side_effect=lambda root, config, allocations, policy: (allocations, policy)):
   summary=shared_budget_summary(self.root,self.config)
  self.assertEqual(summary['blocks']['readiness'],{'dispatches':101,'allocation':181,'remaining':80})
  self.assertEqual(summary['attempt_ceiling'],15584)
  self.assertTrue(summary['allocation_policy']['new_owner_consent'])
  self.assertEqual(summary['allocation_policy']['historical_readiness_dispatches'],101)
  self.assertEqual(summary['allocation_policy']['maximum_new_campaign_readiness_dispatches'],80)
  self.assertEqual(summary['allocation_policy']['approval']['path'],self.config['r10_readiness_amendment']['approval_path'])
  self.assertEqual({k:v['allocation'] for k,v in summary['blocks'].items() if k!='readiness'},
                   {k:v['cells']*v['cap'] for k,v in self.config['blocks'].items() if k!='readiness'})
  self.assertEqual(len(summary['campaigns']),11)

 def test_r10_eighty_attempts_exhaust_shared_cap_and_eighty_one_fails_closed(self):
  for n in range(80):append_jsonl(ledger_path(self.root,'readiness'),{'record_type':'DISPATCH','attempt_id':f'r10-{n}'})
  with patch('readiness_budget_epoch_admission.overlay_readiness_allocation',
             side_effect=lambda root, config, allocations, policy: (allocations, policy)), \
       patch('fresh_qualification_budget_policy.overlay_allocations',
             side_effect=lambda root, config, allocations, policy: (allocations, policy)):
   with self.assertRaisesRegex(RuntimeError,'SHARED_BLOCK_ATTEMPT_CAP_REACHED:readiness'):
    assert_dispatch_budget(self.root,self.config,'readiness')
   self.assertEqual(shared_budget_summary(self.root,self.config)['blocks']['readiness']['dispatches'],181)

 def test_r10_historical_or_predecessor_charge_change_fails_closed(self):
  append_jsonl(ledger_path(self.r9root,'readiness'),{'record_type':'DISPATCH','attempt_id':'r9-extra'})
  with self.assertRaisesRegex(ValueError,'PREDECESSOR_READINESS_CHARGES_CHANGED'):
   shared_budget_summary(self.root,self.config)

 def test_r10_local_81_is_corruption_not_new_allowance(self):
  for n in range(81):append_jsonl(ledger_path(self.root,'readiness'),{'record_type':'DISPATCH','attempt_id':f'r10-{n}'})
  with self.assertRaisesRegex(ValueError,'LOCAL_REMAINING_LIMIT_EXCEEDED'):
   shared_budget_summary(self.root,self.config)

 def test_r10_missing_or_changed_owner_approval_fails_closed(self):
  p=self.root/self.config['r10_readiness_amendment']['approval_path']
  p.unlink()
  with self.assertRaisesRegex(ValueError,'CONSENT_BYTES_MISSING_OR_SYMLINK'):
   shared_budget_summary(self.root,self.config)
  p.write_bytes((PACKAGE/self.config['r10_readiness_amendment']['approval_path']).read_bytes()+b' ')
  with self.assertRaisesRegex(ValueError,'CONSENT_HASH_MISMATCH'):
   shared_budget_summary(self.root,self.config)

 def test_r10_rejects_symlinked_predecessor_root_and_config_paths(self):
  # All mutations are confined to this TemporaryDirectory fixture; the real
  # capture-v9 history is never renamed or modified.
  real_root=self.family/'capture-v9-real'
  self.r9root.rename(real_root)
  self.r9root.symlink_to(real_root,target_is_directory=True)
  try:
   with self.assertRaisesRegex(ValueError,'PREDECESSOR_ROOT_SYMLINK'):
    validate_phase_continuation_r10(self.root,self.config)
  finally:
   self.r9root.unlink()
   real_root.rename(self.r9root)

  config_dir=self.r9root/'config';real_config_dir=self.r9root/'config-real'
  config_dir.rename(real_config_dir)
  config_dir.symlink_to(real_config_dir,target_is_directory=True)
  try:
   with self.assertRaisesRegex(ValueError,'PREDECESSOR_CONFIG_SYMLINK'):
    validate_phase_continuation_r10(self.root,self.config)
  finally:
   config_dir.unlink()
   real_config_dir.rename(config_dir)

  config_file=config_dir/'campaign.json';real_config_file=config_dir/'campaign-real.json'
  config_file.rename(real_config_file)
  config_file.symlink_to(real_config_file)
  try:
   with self.assertRaisesRegex(ValueError,'PREDECESSOR_CONFIG_SYMLINK'):
    validate_phase_continuation_r10(self.root,self.config)
  finally:
   config_file.unlink()
   real_config_file.rename(config_file)

if __name__=='__main__':unittest.main()
