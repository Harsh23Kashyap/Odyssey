import copy
import hashlib
import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'python'))
from plan_diff import compare_plan_snapshots, parity_evidence, qualified_plan_parity

def snapshot():
    text='ProjectionExec\n  DataSourceExec file_groups=<INPUT_ROOT>/lineitem.parquet'
    return {'canonical_physical_plan':text,'plan_fingerprint':{'version':'canonical-input-files-v2','sha256':hashlib.sha256(text.encode()).hexdigest()},
        'values':{'input_bytes':1000,'input_rows':100,'object_count':1,'memory_mb':1769,'target_partitions':1},'nodes':[{'node_id':0,'name':'ProjectionExec','parent_ids':[],'properties':'PlanProperties { partitioning: UnknownPartitioning(1) }','schema':'Schema { fields: [], metadata: {} }','static_features':{'partition_count':1}},
        {'node_id':1,'name':'DataSourceExec','parent_ids':[0],'properties':'PlanProperties { partitioning: UnknownPartitioning(1) }','schema':'Schema { fields: [], metadata: {} }','static_features':{'estimated_rows':None}}]}

class PlanDiffTests(unittest.TestCase):
    def test_identical_plan_ignores_observed_metrics_without_mutation(self):
        original=snapshot();worker=copy.deepcopy(original);worker['nodes'][1]['metrics']=[{'elapsed_compute':99}]
        report=compare_plan_snapshots(original,worker)
        self.assertEqual(report['status'],'MATCH');self.assertEqual(report['catalog_snapshot'],original)
        self.assertFalse(report['prediction_inputs_replaced']);self.assertEqual(report['worker_precollection_prediction']['status'],'NOT_ENABLED_CAPTURE_ONLY')
        report['catalog_snapshot']['values']['memory_mb']=0;self.assertEqual(original['values']['memory_mb'],1769)
    def test_structural_and_feature_changes_are_explicit(self):
        original=snapshot();worker=copy.deepcopy(original);worker['nodes'][1]['static_features']['estimated_rows']=10
        worker['nodes'].append({'node_id':2,'name':'FilterExec','parent_ids':[1],'properties':'PlanProperties {}','schema':'Schema { fields: [], metadata: {} }'});worker['values']['memory_mb']=3072
        report=compare_plan_snapshots(original,worker)
        self.assertEqual(report['status'],'MISMATCH');self.assertEqual(report['added_nodes'][0]['node_id'],2)
        self.assertEqual(report['changed_nodes'][0]['changes'][0]['field'],'static_features')
        self.assertEqual(report['edges']['added'],[[1,2]]);self.assertEqual(report['feature_comparison']['status'],'CHANGED')
    def test_invalid_hash_and_missing_nodes_never_claim_match(self):
        original=snapshot();worker=copy.deepcopy(original);worker['canonical_physical_plan']+=' changed'
        self.assertEqual(compare_plan_snapshots(original,worker)['status'],'UNAVAILABLE')
        worker.pop('nodes');self.assertEqual(compare_plan_snapshots(original,worker)['structure_comparison'],'UNAVAILABLE')
        self.assertEqual(compare_plan_snapshots(None,worker)['status'],'UNAVAILABLE')
    def test_changed_feature_with_same_physical_plan_is_reported(self):
        worker=snapshot();worker['values']['memory_mb']=3072
        report=compare_plan_snapshots(snapshot(),worker)
        self.assertEqual(report['fingerprint_comparison'],'MATCH')
        self.assertEqual(report['status'],'MISMATCH');self.assertEqual(report['feature_comparison']['status'],'CHANGED')
    def test_missing_feature_values_remain_unavailable_not_empty_match(self):
        worker=snapshot();worker.pop('values');report=compare_plan_snapshots(snapshot(),worker)
        self.assertEqual(report['feature_comparison']['status'],'UNAVAILABLE');self.assertIsNone(report['feature_comparison']['changes'])
        self.assertEqual(report['status'],'UNAVAILABLE')
    def test_matching_digest_without_canonical_text_or_supported_version_never_qualifies(self):
        for variant in ('missing_text','unknown_version','empty_features','missing_feature','nonfinite_feature'):
            worker=snapshot()
            if variant=='missing_text':worker.pop('canonical_physical_plan')
            elif variant=='unknown_version':worker['plan_fingerprint']['version']='unknown'
            elif variant=='empty_features':worker['values']={}
            elif variant=='missing_feature':worker['values'].pop('input_rows')
            else:worker['values']['input_rows']=float('nan')
            with self.subTest(variant=variant):
                if variant=='nonfinite_feature':
                    with self.assertRaisesRegex(ValueError,'JSON compliant'):
                        compare_plan_snapshots(snapshot(),worker)
                else:self.assertEqual(compare_plan_snapshots(snapshot(),worker)['status'],'UNAVAILABLE')

    def test_compact_guard_requires_each_independent_evidence_field(self):
        report=compare_plan_snapshots(snapshot(),snapshot())
        record={'plan_parity_status':'MATCH','plan_comparison':{'status':'MATCH','parity_evidence':parity_evidence(report)}}
        self.assertTrue(qualified_plan_parity(record))
        for field in ('contract','catalog_fingerprint_validation','worker_fingerprint_validation',
                      'fingerprint_comparison','structure_comparison','feature_comparison','catalog_snapshot_sha256','worker_snapshot_sha256'):
            altered=copy.deepcopy(record);altered['plan_comparison']['parity_evidence'].pop(field)
            with self.subTest(field=field):self.assertFalse(qualified_plan_parity(altered))
        self.assertFalse(qualified_plan_parity({'plan_parity_status':'MATCH'}))

if __name__=='__main__':unittest.main()
