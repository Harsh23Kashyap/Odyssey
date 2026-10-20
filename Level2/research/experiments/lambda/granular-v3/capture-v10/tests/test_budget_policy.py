"""Budget consent fixtures are synthetic and exist only in TemporaryDirectory."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from actions import append_jsonl,atomic_create_json,digest
from budget_policy import FIXED,ORIGINAL,shared_allocations
from controller import CellState,shared_budget_summary,assert_dispatch_budget,ledger_path

class BudgetPolicyTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        self.family=Path(temp.name).resolve();self.root=self.family/'current';self.root.mkdir()
        self.config={'campaign_id':FIXED['campaign_id'],'attempt_ceiling':15584,'related_campaign_roots':['..','..','.'],
            'blocks':{k:{'cells':v//cap,'cap':cap} for k,v in ORIGINAL.items()
                      for cap in [2 if k in ('readiness','stress') else 8 if k in ('calibration','overhead','auxiliary') else 1 if k=='faults' else 24]}}
        self.config['blocks']['readiness'].update(conditioning=0,retained=1)
        self.old=copy.deepcopy(self.config);self.old['campaign_id']='prior';self.old['related_campaign_roots']=[]
        atomic_create_json(self.family/'config/campaign.json',self.old)
        self.dispatch(self.family,41)
        self.approval=dict(FIXED,owner_approved=True,approved_by='PROJECT_OWNER',
            owner_approval_reference='SYNTHETIC_UNIT_TEST_ONLY',owner_approval_quote='SYNTHETIC_TEST_NOT_REAL_AUTHORIZATION',
            approved_utc_ns=1,other_block_allocations={k:v for k,v in ORIGINAL.items() if k!='readiness'})
        self.approval_path=self.root/'evidence/receipts/approvals/synthetic-test.json'

    def dispatch(self,root,count):
        for n in range(count):append_jsonl(ledger_path(root,'readiness'),{'record_type':'DISPATCH','attempt_id':f'{root.name}-{n}'})

    def activate_fixture(self,changes=None):
        data=copy.deepcopy(self.approval);data.update(changes or {})
        atomic_create_json(self.approval_path,data)
        self.config['shared_budget_amendment']={'approval_path':str(self.approval_path.relative_to(self.root)),
                                              'approval_sha256':digest(self.approval_path)}

    def test_default_original_limits_and_no_amendment_artifact(self):
        original=copy.deepcopy(self.config);value=shared_budget_summary(self.root,self.config)
        self.assertEqual(value['blocks']['readiness'],{'dispatches':41,'allocation':80,'remaining':39})
        self.assertEqual(value['attempt_ceiling'],15584);self.assertEqual(self.config,original)
        self.assertEqual(value['allocation_policy']['status'],'ORIGINAL_ALLOCATIONS')
        self.assertFalse(self.approval_path.exists())

    def test_explicit_temporary_fixture_121_preserves_other_allocations(self):
        self.activate_fixture();value=shared_budget_summary(self.root,self.config)
        self.assertEqual(value['blocks']['readiness'],{'dispatches':41,'allocation':121,'remaining':80})
        self.assertEqual({k:v['allocation'] for k,v in value['blocks'].items() if k!='readiness'},self.approval['other_block_allocations'])
        self.assertEqual(value['attempt_ceiling'],15584)
        self.assertEqual(value['allocation_policy']['allocation_sum'],15625)
        self.assertTrue(value['allocation_policy']['global_ceiling_dominates'])

    def test_missing_approval_fails_closed(self):
        self.config['shared_budget_amendment']={'approval_path':'evidence/receipts/approvals/missing.json','approval_sha256':'0'*64}
        with self.assertRaisesRegex(ValueError,'APPROVAL_MISSING'):shared_budget_summary(self.root,self.config)

    def test_tampered_approval_fails_closed(self):
        self.activate_fixture();self.approval_path.write_bytes(self.approval_path.read_bytes()+b'\n')
        with self.assertRaisesRegex(ValueError,'APPROVAL_HASH_MISMATCH'):shared_budget_summary(self.root,self.config)

    def test_unapproved_record_is_not_authorization(self):
        self.activate_fixture({'owner_approved':False})
        with self.assertRaisesRegex(ValueError,'EXPLICIT_OWNER'):shared_budget_summary(self.root,self.config)

    def test_missing_owner_evidence_is_rejected(self):
        self.activate_fixture({'owner_approval_reference':''})
        with self.assertRaisesRegex(ValueError,'EXPLICIT_OWNER'):shared_budget_summary(self.root,self.config)

    def test_scope_and_campaign_are_exact(self):
        self.activate_fixture({'scope':'other-campaign-family'})
        with self.assertRaisesRegex(ValueError,'SCOPE_OR_CEILING'):shared_budget_summary(self.root,self.config)

    def test_wrong_campaign_is_rejected(self):
        self.activate_fixture({'campaign_id':'lambda-granular-v3-capture-r7'})
        with self.assertRaisesRegex(ValueError,'SCOPE_OR_CEILING'):shared_budget_summary(self.root,self.config)

    def test_changed_global_ceiling_in_approval_is_rejected(self):
        self.activate_fixture({'global_attempt_ceiling':15625})
        with self.assertRaisesRegex(ValueError,'SCOPE_OR_CEILING'):shared_budget_summary(self.root,self.config)

    def test_other_block_change_is_rejected(self):
        value=copy.deepcopy(self.approval['other_block_allocations']);value['faults']=17
        self.activate_fixture({'other_block_allocations':value})
        with self.assertRaisesRegex(ValueError,'OTHER_BLOCK'):shared_budget_summary(self.root,self.config)

    def test_unexpected_approval_field_rejected(self):
        self.activate_fixture({'refund_failures':True})
        with self.assertRaisesRegex(ValueError,'FIELDS_INVALID'):shared_budget_summary(self.root,self.config)

    def test_alternate_local_controls_even_same_product_rejected(self):
        self.activate_fixture();self.config['blocks']['readiness'].update(cells=80,cap=1)
        with self.assertRaisesRegex(ValueError,'CURRENT_CONFIGURATION'):shared_budget_summary(self.root,self.config)

    def test_changed_historical_charges_invalidates_approval(self):
        self.activate_fixture();append_jsonl(ledger_path(self.family,'readiness'),{'record_type':'DISPATCH','attempt_id':'extra'})
        with self.assertRaisesRegex(ValueError,'HISTORICAL_CHARGES_CHANGED'):shared_budget_summary(self.root,self.config)

    def test_failure_resolution_and_pending_attempts_never_refund(self):
        self.activate_fixture();self.dispatch(self.root,2)
        append_jsonl(ledger_path(self.root,'readiness'),{'record_type':'RESOLUTION','attempt_id':'current-0','status':'DEFINITE_REJECTION'})
        value=shared_budget_summary(self.root,self.config)
        self.assertEqual(value['blocks']['readiness']['dispatches'],43)
        self.assertEqual(len(value['campaigns']),2)

    def test_local80_reaches_shared121_without_reset(self):
        self.activate_fixture();self.dispatch(self.root,80)
        with self.assertRaisesRegex(RuntimeError,'SHARED_BLOCK_ATTEMPT_CAP_REACHED:readiness'):assert_dispatch_budget(self.root,self.config,'readiness')
        self.assertEqual(shared_budget_summary(self.root,self.config)['blocks']['readiness']['dispatches'],121)

    def test_local_attempt81_is_corruption_not_another_allowance(self):
        self.activate_fixture();self.dispatch(self.root,81)
        with self.assertRaisesRegex(ValueError,'LOCAL_READINESS_MAX_EXCEEDED'):shared_budget_summary(self.root,self.config)

    def test_global_ceiling_dominates_remaining_readiness(self):
        self.activate_fixture()
        def count(path):
            path=Path(path)
            if path==ledger_path(self.family,'readiness'):return 41
            if path==ledger_path(self.root,'faults'):return 15543
            return 0
        with patch('controller._dispatch_count',side_effect=count):
            self.assertEqual(shared_budget_summary(self.root,self.config)['blocks']['readiness']['remaining'],80)
            with self.assertRaisesRegex(RuntimeError,'GLOBAL_ATTEMPT_CAP_REACHED'):assert_dispatch_budget(self.root,self.config,'readiness')

    def test_local_cell_cap2_still_stops_after_two_failed_outcomes(self):
        self.activate_fixture();state=CellState(self.config['blocks']['readiness'])
        for n in range(2):
            state.consume({'record_type':'DISPATCH','attempt_id':str(n)})
            state.consume({'record_type':'OUTCOME','attempt_id':str(n),'qualification':{'benchmark_eligible':False}})
        self.assertFalse(state.can_dispatch())
        self.assertEqual(self.config['blocks']['readiness']['cap'],2)

    def test_outside_approval_directory_and_symlink_rejected(self):
        self.activate_fixture();outside=self.root/'evidence/other.json';outside.write_bytes(self.approval_path.read_bytes())
        self.config['shared_budget_amendment']['approval_path']='evidence/other.json'
        with self.assertRaisesRegex(ValueError,'OUTSIDE_APPROVAL_DIRECTORY'):shared_budget_summary(self.root,self.config)
        self.config['shared_budget_amendment']['approval_path']=str(self.approval_path.relative_to(self.root))
        self.approval_path.unlink();self.approval_path.symlink_to(outside)
        with self.assertRaisesRegex(ValueError,'OUTSIDE_APPROVAL_DIRECTORY'):shared_budget_summary(self.root,self.config)

    def test_boolean_cannot_replace_numeric_approval_field(self):
        self.activate_fixture({'schema_version':True})
        with self.assertRaisesRegex(ValueError,'SCOPE_OR_CEILING'):shared_budget_summary(self.root,self.config)

if __name__=='__main__':unittest.main()
