import copy
import math
import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'python'))
import models
import reporting
import historical_transfer
from historical_v2_inference import predict_model
from workloads import digest,operator_presence
from test_models import row,record

ROOT=Path(__file__).resolve().parents[1]

class ModelReportingV3Tests(unittest.TestCase):
    def test_auxiliary_presence_keeps_optimizer_absence_explicit(self):
        nodes=[{'node_id':0,'name':'DataSourceExec'}]
        absent=operator_presence('T03',nodes)
        self.assertFalse(absent['all_expected_present'])
        self.assertEqual(absent['operators'][1]['status'],'NOT_PRESENT_IN_PLAN')
        self.assertEqual(absent['operators'][1]['node_ids'],[])
        topk=nodes+[{'node_id':1,'name':'SortExec(TopK)'}]
        self.assertTrue(operator_presence('T13',topk)['all_expected_present'])
        self.assertFalse(operator_presence('T12',topk)['all_expected_present'])

    def test_medians_include_absolute_zero_target_error(self):
        value=reporting.metrics([0.,10.,10.],[2.,11.,13.])
        self.assertEqual(value['ape_median_percent'],20.)
        self.assertEqual(value['absolute_error_median_ns'],2.)
        self.assertEqual(value['zero_actual_count'],1)

    def test_actual_coefficient_example_reproduces_inference(self):
        rows=[row(i) for i in range(15)]
        bundle=models.freeze(rows)
        example=bundle['worked_discovery_prediction']
        chosen=next(x for x in rows if x['cell_id']==example['cell_id'])
        prediction=models.predict_candidate(bundle['candidates'][bundle['selected_candidate']],chosen)
        self.assertEqual(example['predicted_handler_ns'],prediction['handler_ns'])
        for name,stage in example['stages'].items():
            self.assertAlmostEqual(stage['intercept']+sum(x['weighted_term'] for x in stage['features']),stage['log_duration_score'])
            self.assertEqual(stage['predicted_ns'],prediction[name])

    def test_historical_reference_binds_exact_source_and_abstains_drift(self):
        contract=historical_transfer.load_contract(ROOT)
        raw={'input_bytes':100000.,'input_rows':100.,'object_count':1,'memory_mb':1769,'target_partitions':1}
        prediction=historical_transfer.predict(contract,raw,[],{'data':contract['input_manifest_sha256']})
        self.assertEqual(prediction['status'],'FEATURES_PARTIALLY_COMPATIBLE')
        self.assertEqual(set(prediction['predictions_ns']),{'fetch_ns'})
        stage=next(x['model'] for x in contract['stages'] if x['name']=='fetch')
        self.assertEqual(prediction['predictions_ns']['fetch_ns'],predict_model(stage,raw,2))
        self.assertEqual(prediction['stage_abstentions']['execution']['status'],'ABSTAIN_UNRECOVERED_HISTORICAL_SOURCE')
        self.assertEqual(historical_transfer.predict(contract,raw,[],{'data':'wrong'})['status'],'ABSTAIN_INPUT_MANIFEST_MISMATCH')
        bad=copy.deepcopy(contract);bad['stages'][0]['model']['intercept']+=1
        with self.assertRaisesRegex(ValueError,'checksum'):
            historical_transfer.predict(bad,raw,[],{})

    def test_real_price_contract_is_source_bound_and_scoped(self):
        contract=reporting.load_billing_contract(ROOT)
        self.assertEqual(contract['region'],'us-west-1')
        self.assertGreater(contract['lambda_gb_second_usd'],0)
        expected=2*2*contract['lambda_gb_second_usd']+2*(10240-512)/1024*contract['lambda_tmp_gb_second_usd']+contract['lambda_request_usd']
        self.assertAlmostEqual(reporting.lambda_tariff_cost(2000,2048,contract),expected)
        contract['lambda_gb_second_usd']*=2
        with self.assertRaisesRegex(ValueError,'checksum'):
            reporting.lambda_tariff_cost(2000,2048,contract)

    def test_actual_billed_cost_regret_and_missing_report_abstention(self):
        contract=reporting.load_billing_contract(ROOT)
        rows=[];predictions=[];records=[]
        for i,(memory,partitions) in enumerate((m,n) for m in (1769,3072,6144,10240) for n in (1,2)):
            item=row(i);item.update(memory_mb=memory,target_partitions=partitions)
            rows.append(item);predictions.append({'handler_ns':1e6 if i==0 else 100e6})
            records.append({'attempt_id':item['attempt_ids'][0],'block':'confirmation','request_id':f'req-{i}',
                'platform':{'request_id':f'req-{i}','join_complete':True,'memory_mb':memory,'billed_duration_ms':1000 if i==0 else 1}})
        report=reporting.billed_cost_regret(rows,predictions,records,contract)
        self.assertEqual(report['evaluated_groups'],1)
        actual=[reporting.lambda_tariff_cost(r['platform']['billed_duration_ms'],r['platform']['memory_mb'],contract) for r in records]
        self.assertAlmostEqual(report['mean_regret_percent'],(actual[0]/min(actual)-1)*100)
        self.assertIn('heuristic',report['selector'])
        records[2]['platform']['request_id']='different'
        report=reporting.billed_cost_regret(rows,predictions,records,contract)
        self.assertEqual(report['evaluated_groups'],0)
        self.assertEqual(report['excluded'][0]['reason'],'MISSING_OR_MISMATCHED_EXACT_BILLED_REPORT')

    def test_historical_original_receipt_and_reserve_refusal(self):
        contract=historical_transfer.load_contract(ROOT)
        bundle=models.freeze([row(i) for i in range(15)],historical_contract=contract)
        rec=record(1,'confirmation');rec['identities']={'data':contract['input_manifest_sha256']}
        pred=models.receipt(bundle,rec)
        rec['prediction_receipt_sha256']=pred['receipt_sha256'];rec['dispatch_started_utc_ns']=pred['issued_utc_ns']+1
        report=models.evaluate(bundle,[rec],[pred],repetitions=1)
        self.assertEqual(set(report['historical_v2_transfer']['metrics']),{'fetch'})
        late=copy.deepcopy(rec);late['dispatch_started_utc_ns']=pred['issued_utc_ns']-1
        late_report=historical_transfer.report(contract,[late],[pred],1,bundle['model_sha256'])
        self.assertEqual(late_report['status'],'NO_COMPATIBLE_COMPLETE_CELLS')
        self.assertEqual(late_report['excluded'][0]['reason'],'INVALID_OR_UNANCHORED_HISTORICAL_PREDICTION_RECEIPT')
        rec['block']='reserve'
        with self.assertRaisesRegex(ValueError,'RESERVE_SEALED'):
            historical_transfer.report(contract,[rec],[pred],1)

if __name__=='__main__':unittest.main()
