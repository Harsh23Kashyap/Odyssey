import copy
import json
import math
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'python'))
import models
from workloads import digest
from plan_diff import compare_plan_snapshots,parity_evidence
from reporting import metrics,resource_regret,formula_b_prediction,formula_b_diagnostic,paired_report

def row(index):
    features = {name: float(index+1) for name in models.BASE}
    features.update(memory_mb=1769, target_partitions=1, object_count=1, projected_column_fraction=.5)
    target = 1e6*(index+1)
    return dict(cell_id=f'cell-{index}', query='Q1', scale_factor=1, memory_mb=1769, target_partitions=1,
                features=features, feature_sha256=digest(features), targets={'fetch_ns': target, 'query_collect_ns': target*2,
                'other_ns': target*.5, 'handler_ns': target*3.5}, outer_stage_names=None, nodes=[],
                attempt_ids=[f'a-{index}'], identities={})

def qualified_comparison(features, change=None):
    text='DataSourceExec fixture'
    original={'values':copy.deepcopy(features),'nodes':[{'node_id':0,'name':'DataSourceExec','parent_ids':[],
        'properties':'PlanProperties { partitioning: UnknownPartitioning(1) }','schema':'Schema { fields: [], metadata: {} }'}],
        'canonical_physical_plan':text,'plan_fingerprint':{'version':models.PLAN_CANONICALIZATION,'sha256':digest(text.encode())}}
    worker=copy.deepcopy(original)
    if change=='changed':worker['values']['memory_mb']=10240
    elif change=='unavailable':worker.pop('values')
    report=compare_plan_snapshots(original,worker)
    return {'status':report['status'],'parity_evidence':parity_evidence(report)}

def record(index, block='discovery'):
    r = row(index)
    return dict(schema_version=3, campaign_id='test', block=block, cell_id=r['cell_id'], attempt_id=r['attempt_ids'][0],
                cohort='RETAINED', spec={k:r[k] for k in ('query','scale_factor','memory_mb','target_partitions')},
                query_success=True, correctness_success=True, trace_complete=True, archive_complete=True,
                benchmark_eligible=True, feature_snapshots={'preinvoke': {'available_at':'PREINVOKE','values':r['features']}},
                stages_ns={k:v for k,v in r['targets'].items() if k != 'other_ns'}, nodes=[], plan_parity_status='MATCH',
                plan_comparison=qualified_comparison(r['features']))

class ModelsTests(unittest.TestCase):
    def test_plan_canonicalization_consumes_worker_form_without_rewriting_literals(self):
        canonical="FilterExec: x = 'Users/example/data'\n DataSourceExec: file_groups={1 group: [[<INPUT_ROOT>/lineitem.parquet]]}"
        fingerprint={'version':models.PLAN_CANONICALIZATION,'sha256':digest(canonical.encode())}
        snapshot={'canonical_physical_plan':canonical,'canonicalization_version':models.PLAN_CANONICALIZATION,
                  'plan_sha256':fingerprint['sha256'],'plan_fingerprint':fingerprint,
                  'physical_plan':'This raw display is not normalized by Python.'}
        self.assertEqual(models.validated_plan_canonicalization(snapshot),(canonical,fingerprint))
        bad=copy.deepcopy(snapshot);bad['canonical_physical_plan']+=' changed'
        with self.assertRaisesRegex(ValueError,'checksum'):
            models.validated_plan_canonicalization(bad)
        bad=copy.deepcopy(snapshot);bad['canonicalization_version']='canonical-input-root-v1'
        with self.assertRaisesRegex(ValueError,'version'):
            models.validated_plan_canonicalization(bad)

    def test_catalog_labels_require_actual_manifest_and_cell_features(self):
        expected={'input_bytes':10,'input_rows':2,'object_count':1,'memory_mb':1769,'target_partitions':1}
        snapshot={'values':dict(expected)}
        before=copy.deepcopy(snapshot)
        self.assertIs(models.assert_manifest_features(snapshot,expected,exact=True),snapshot['values'])
        self.assertEqual(snapshot,before)
        for changed in ({},dict(expected,memory_mb=10240),dict(expected,input_rows=None),dict(expected,input_rows=True)):
            with self.assertRaisesRegex(ValueError,'manifest/cell'):
                models.assert_manifest_features({'values':changed},expected,exact=True)
        extended={'values':dict(expected,scans=1)}
        self.assertEqual(models.assert_manifest_features(extended,expected)['scans'],1)
        with self.assertRaises(ValueError):models.assert_manifest_features(extended,expected,exact=True)

    def test_discovery_and_auxiliary_reject_fingerprint_only_or_changed_feature_matches(self):
        for block in ('discovery','auxiliary'):
            for change in ('changed','unavailable','bare_match'):
                good=record(0,block);bad=record(1,block)
                bad['plan_comparison']=qualified_comparison(bad['feature_snapshots']['preinvoke']['values'],change)
                if change=='bare_match':bad.pop('plan_comparison')
                # Deliberately retain the old misleading top-level MATCH.
                with self.subTest(block=block,change=change):
                    rows,excluded=models.cell_means([good,bad],block=block,repetitions=1,operator_only=block=='auxiliary')
                    self.assertEqual([r['cell_id'] for r in rows],['cell-0'])
                    self.assertEqual(excluded[0]['reason'],'UNQUALIFIED_PREINVOKE_PLAN_OR_FEATURE_PARITY')

    def test_primary_parsimony_includes_exact_one_percentage_point_boundary(self):
        results = {'A':{'mape_percent':8.,'complexity':3},
                   'B':{'mape_percent':7.,'complexity':10},
                   'C':{'mape_percent':7.5,'complexity':20}}
        self.assertEqual(models.select_primary_candidate(results),'A')
        results['A']['mape_percent'] = 8.000001
        self.assertEqual(models.select_primary_candidate(results),'B')

    def test_every_query_target_requires_all_five_planned_queries(self):
        partial = paired_report([row(0)],[row(0)['targets']])['research_targets']
        self.assertIsNone(partial['every_query_mean_ape_below_15'])
        self.assertEqual(partial['every_query_mean_ape_status'],'NOT_ASSESSED')
        self.assertEqual(partial['query_coverage']['missing_query_ids'],['Q3','Q6','Q9','Q18'])
        complete=[]
        for i,query in enumerate(models.QUERIES):
            item=row(i);item['query']=query;complete.append(item)
        predictions=[copy.deepcopy(item['targets']) for item in complete]
        target=paired_report(complete,predictions)['research_targets']
        self.assertTrue(target['every_query_mean_ape_below_15'])
        self.assertEqual(target['every_query_mean_ape_status'],'PASS')
        predictions[0]['handler_ns']*=2
        target=paired_report(complete,predictions)['research_targets']
        self.assertFalse(target['every_query_mean_ape_below_15'])
        self.assertEqual(target['every_query_mean_ape_status'],'FAIL')

    def test_confirmation_parity_abstentions_keep_global_denominator(self):
        from reporting import confirmation_population_report
        complete=[row(i) for i in range(6)]
        for item,query in zip(complete,models.QUERIES):item['query']=query
        eligible=complete[:5]
        result=confirmation_population_report(complete,eligible,[r['targets'] for r in eligible])
        self.assertEqual(result['all']['handler_ns']['mape_percent'],0)
        self.assertTrue(result['conditional_research_targets']['handler_mape_below_10'])
        self.assertEqual(result['confirmation_population']['global_below_15_denominator'],6)
        self.assertAlmostEqual(result['confirmation_population']['global_below_15_percent'],100*5/6)
        self.assertIsNone(result['research_targets']['handler_mape_below_10'])
        self.assertEqual(result['research_targets']['every_query_mean_ape_status'],'NOT_ASSESSED')
        self.assertFalse(result['research_targets']['at_least_90_percent_cells_below_15'])
        full=confirmation_population_report(eligible,eligible,[r['targets'] for r in eligible])
        self.assertEqual(full['research_targets']['handler_mape_status'],'PASS')
        self.assertEqual(full['research_targets']['every_query_mean_ape_status'],'PASS')
        self.assertEqual(full['research_targets']['cell_coverage_status'],'PASS')
        absent=confirmation_population_report(complete,[],[])
        self.assertEqual(absent['confirmation_population']['global_below_15_percent'],0)
        self.assertEqual(absent['research_targets']['handler_mape_status'],'NOT_ASSESSED')
        missing=confirmation_population_report(eligible,eligible,[{} for r in eligible])
        self.assertEqual(missing['research_targets']['cell_coverage_status'],'NOT_ASSESSED')
        self.assertEqual(missing['confirmation_population']['global_below_15_denominator'],5)

    def test_unmeasured_native_timers_never_create_zero_or_partial_targets(self):
        rec=record(0);rec['identities']={'build':'fixture'}
        node={'node_id':0,'name':'DataSourceExec','family':'scan','parent_ids':[],'partition_count':2,
              'metrics':[{'variant':'Time','name':'time_elapsed_scanning_total','unit':'ns',
                          'availability':'MEASURED','value':'1','partition_id':0,'labels':[]},
                         {'variant':'Time','name':'time_elapsed_scanning_total','unit':'ns',
                          'availability':'MEASURED','value':'2','partition_id':1,'labels':[]}]}
        rec['nodes']=[node]
        rec['feature_snapshots']['preinvoke']['nodes']=[{k:v for k,v in node.items() if k!='metrics'}]
        validation=models.validate_operator_mapping([rec],[{'path':'fixture','sha256':'source'}])
        measured=models.enrich_operator_records([rec],validation)[0]
        self.assertEqual(measured['nodes'][0]['targets_ns']['operator_work_ns'],3)

        omitted=copy.deepcopy(rec);omitted['attempt_id']='a-omitted'
        omitted['nodes'][0]['metrics'].pop(1)
        with self.assertRaisesRegex(models.Unavailable,'missing one or more partition'):
            models.native_operator_target(omitted['nodes'][0])
        omitted_enriched=models.enrich_operator_records([omitted],validation)[0]
        self.assertEqual(omitted_enriched['nodes'][0]['targets_ns'],{})
        self.assertFalse(omitted_enriched['nodes'][0]['model_supported'])

        missing=copy.deepcopy(rec);missing['attempt_id']='a-missing'
        missing['nodes'][0]['metrics'][1].update(availability='NOT_MEASURED',value=None,native_value='0')
        with self.assertRaises(models.Unavailable):models.native_operator_target(missing['nodes'][0])
        enriched=models.enrich_operator_records([missing],validation)[0]
        self.assertEqual(enriched['nodes'][0]['targets_ns'],{})
        self.assertFalse(enriched['nodes'][0]['model_supported'])
        self.assertEqual(enriched['operator_target_coverage']['unmeasured_nodes'],1)
        means,_=models.cell_means([measured,enriched],repetitions=2)
        self.assertFalse(means[0]['nodes'][0]['model_supported'])
        self.assertEqual(means[0]['nodes'][0]['targets_ns'],{})
        self.assertEqual(means[0]['nodes'][0]['target_repetition_coverage'],{'expected':2,'measured':1,'unavailable':1})
        raw_zero=copy.deepcopy(node);raw_zero['metrics'][0]['value']='0'
        with self.assertRaises(models.Unavailable):models.native_operator_target(raw_zero)
        self.assertEqual(models.native_operator_target(node)[0],3)

        invalid=copy.deepcopy(node);invalid['metrics'][1]['partition_id']=2
        with self.assertRaisesRegex(ValueError,'out-of-range'):
            models.native_operator_target(invalid)
        invalid=copy.deepcopy(node);invalid['metrics'][1]['partition_id']=True
        with self.assertRaisesRegex(ValueError,'out-of-range'):
            models.native_operator_target(invalid)

    def test_training_only_standardization(self):
        train = [row(i) for i in range(5)]
        fit = models.ridge_fit(train, models.FETCH, 'fetch_ns', 1.)
        before = copy.deepcopy(fit)
        models.ridge_predict(fit, row(10000)['features'])
        self.assertEqual(fit, before)
        self.assertLess(fit['mean'][0], 10)

    def test_grouped_folds_never_split_cells(self):
        rows = [row(i//2) for i in range(20)]
        for train, test in models.folds(rows):
            self.assertFalse({r['cell_id'] for r in train} & {r['cell_id'] for r in test})

    def test_reserve_refused_before_filter(self):
        with self.assertRaisesRegex(ValueError, 'RESERVE_SEALED'):
            models.cell_means([record(0, 'reserve_future_01')])
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)/'input.jsonl'
            p.write_text(json.dumps(record(0, 'reserve'))+'\n')
            with self.assertRaisesRegex(ValueError, 'RESERVE_SEALED'):
                models.read_records(p)

    def test_missing_not_zero_and_duplicate_attempt_rejected(self):
        bad = record(0)
        bad['stages_ns']['fetch_ns'] = None
        with self.assertRaises(ValueError):
            models.cell_means([bad], repetitions=1)
        with self.assertRaisesRegex(ValueError, 'duplicate'):
            models.cell_means([record(0),record(0)], repetitions=1)

    def test_snapshot_availability_enforced(self):
        bad = record(0)
        bad['feature_snapshots']['preinvoke']['available_at'] = 'POSTEXECUTE'
        with self.assertRaisesRegex(ValueError, 'PREINVOKE'):
            models.cell_means([bad], repetitions=1)

    def test_static_feature_allowlist_rejects_postexecution_values(self):
        snapshot = {'available_at':'PREINVOKE', 'values':dict(row(0)['features'])}
        self.assertEqual(models.values(snapshot), snapshot['values'])
        late = copy.deepcopy(snapshot)
        late['values']['observed_output_bytes'] = 123
        late['feature_sha256'] = digest(late['values'])
        with self.assertRaisesRegex(ValueError, 'static model allowlist'):
            models.values(late)

    def test_loader_enforces_stage_allowlist_even_with_recomputed_checksum(self):
        bundle = models.freeze([row(i) for i in range(15)])
        bundle['candidates']['A']['stages']['fetch_ns']['features'].append('observed_output_bytes')
        bundle['model_sha256'] = digest({k:v for k,v in bundle.items() if k != 'model_sha256'})
        with self.assertRaisesRegex(ValueError, 'stage feature contract'):
            models.validate_bundle(bundle)

    def test_loader_accepts_generated_full_application_outer_stage_contract(self):
        rows = [row(i) for i in range(15)]
        names = ['fetch_ns', 'query_collect_ns', 'setup_ns', 'finalization_suffix_ns']
        for item in rows:
            fetch = item['targets']['fetch_ns']
            query = item['targets']['query_collect_ns']
            setup = item['targets']['other_ns']
            suffix = float(int(item['cell_id'].split('-')[-1]) + 1)
            item['targets'].update(setup_ns=setup, finalization_suffix_ns=suffix,
                                   handler_ns=fetch + query + setup + suffix)
            item['outer_stage_names'] = names
            item['target_boundary'] = 'application-future-wall-v1'
        models.validate_bundle(models.freeze(rows))

    def test_c_receipts_derive_query_summary_from_preinvoke_nodes_for_both_models(self):
        rows = [row(i) for i in range(15)]
        for item in rows:
            item['outer_stage_names'] = ['fetch_ns', 'query_collect_ns', 'other_ns']
            item['nodes'] = [{'node_id':0, 'name':'DataSourceExec', 'family':'scan',
                'feature_availability':'PREINVOKE', 'target_status':'VALIDATED',
                'partition_count':1, 'static_features':{
                    'input_rows':item['features']['input_rows'], 'input_bytes':item['features']['input_bytes'],
                    'partition_count':1, 'memory_mb':item['features']['memory_mb'],
                    'target_partitions':item['features']['target_partitions']},
                'targets_ns':{'operator_work_ns':item['targets']['query_collect_ns']}}]
        bundle = models.freeze(rows)
        self.assertIn('C', bundle['candidates'])
        self.assertIn('C', bundle['secondary_candidates'])
        rec = record(0, 'confirmation')
        rec['feature_snapshots']['preinvoke']['nodes'] = [{
            'node_id':0, 'name':'DataSourceExec', 'family':'scan',
            'static_feature_availability':'WORKER_PRECOLLECTION', 'partition_count':1,
            'static_features':{'partition_count':1, 'estimated_rows':None, 'estimated_bytes':None}}]

        # Exercise C in the primary prediction.
        bundle['selected_candidate'] = 'C'
        bundle['model_sha256'] = digest({k:v for k,v in bundle.items() if k != 'model_sha256'})
        prediction = models.receipt(bundle, rec)
        self.assertIn('query_collect_ns', prediction['predictions_ns'])

        # Exercise secondary C with primary A, including the node-feature guard.
        bundle['selected_candidate'] = 'A'
        bundle['secondary_query_candidate'] = 'C'
        bundle['model_sha256'] = digest({k:v for k,v in bundle.items() if k != 'model_sha256'})
        prediction = models.receipt(bundle, rec)
        self.assertIn('query_collect_ns', prediction['secondary_predictions_ns'])
        contaminated = copy.deepcopy(rec)
        contaminated['feature_snapshots']['preinvoke']['nodes'][0]['static_features']['actual_rows'] = 1
        with self.assertRaisesRegex(ValueError, 'node feature contract'):
            models.receipt(bundle, contaminated)

    def test_loader_rejects_boolean_ridge_parameters(self):
        bundle = models.freeze([row(i) for i in range(15)])
        bundle['candidates']['A']['stages']['fetch_ns']['mean'][0] = True
        bundle['model_sha256'] = digest({k:v for k,v in bundle.items() if k != 'model_sha256'})
        with self.assertRaisesRegex(ValueError, 'stage feature contract'):
            models.validate_bundle(bundle)

    def test_receipt_is_bound_to_original_preinvoke_snapshot(self):
        bundle = models.freeze([row(i) for i in range(15)])
        missing = record(0, 'confirmation')
        missing['features'] = missing['feature_snapshots'].pop('preinvoke')['values']
        with self.assertRaisesRegex(ValueError, 'original preinvoke'):
            models.receipt(bundle, missing)
        contaminated = record(0, 'confirmation')
        contaminated['feature_snapshots']['preinvoke']['values']['actual_query_collect_ns'] = 12
        contaminated['feature_snapshots']['preinvoke']['feature_sha256'] = digest(
            contaminated['feature_snapshots']['preinvoke']['values'])
        with self.assertRaisesRegex(ValueError, 'static model allowlist'):
            models.receipt(bundle, contaminated)

    def test_qualification_exclusions_remain_visible(self):
        failed = record(1)
        failed['trace_complete'] = False
        rows, excluded = models.cell_means([record(0), failed], repetitions=1)
        self.assertEqual(len(rows), 1)
        self.assertEqual(excluded[0]['attempt_id'], 'a-1')

    def test_unavailable_operator_candidate_is_not_fabricated(self):
        with self.assertRaises(models.Unavailable):
            models.fit_candidate([row(i) for i in range(10)], 'C', 1.)

    def test_operator_crossfit_and_prediction_never_reads_targets(self):
        rows = [row(i) for i in range(15)]
        for r in rows:
            r['outer_stage_names'] = ['fetch_ns','query_collect_ns','other_ns']
            r['nodes'] = [{'node_id':0, 'name':'DataSourceExec','family':'scan','feature_availability':'PREINVOKE','target_status':'VALIDATED',
                'static_features':{'input_rows':r['features']['input_rows'],'input_bytes':r['features']['input_bytes'],
                                   'partition_count':1,'memory_mb':1769,'target_partitions':1},
                'targets_ns':{'operator_work_ns':r['targets']['query_collect_ns']}}]
        model = models.fit_candidate(rows, 'C', 1.)
        for fold in model['operator_crossfit']:
            self.assertFalse(set(fold['train_cells']) & set(fold['held_cells']))
        expected = models.predict_candidate(model, rows[0])
        altered = copy.deepcopy(rows[0])
        altered['targets'] = {'handler_ns':999999999999}
        altered['nodes'][0]['targets_ns']['operator_work_ns'] = 999999999999
        self.assertEqual(expected, models.predict_candidate(model, altered))

    def test_native_operator_mapping_build_and_parity(self):
        rec = record(0)
        rec['identities'] = {'build':'test-build'}
        node = {'node_id':0,'name':'DataSourceExec','family':'scan','parent_ids':[],'partition_count':1,
                'metrics':[{'variant':'Time','name':'time_elapsed_scanning_total','unit':'ns','availability':'MEASURED',
                            'value':'123','partition_id':0,'labels':[]}]}
        rec['nodes'] = [node]
        rec['feature_snapshots']['preinvoke']['nodes'] = [{k:v for k,v in node.items() if k != 'metrics'}]
        validation=models.validate_operator_mapping([rec],[{'path':'fixture','sha256':'test-source'}])
        enriched=models.enrich_operator_records([rec],validation)[0]
        self.assertEqual(enriched['nodes'][0]['targets_ns']['operator_work_ns'],123)
        self.assertEqual(enriched['nodes'][0]['static_features']['input_rows'],rec['feature_snapshots']['preinvoke']['values']['input_rows'])
        self.assertIn('overlap',enriched['nodes'][0]['target_semantics']['semantics'])
        for block in ('discovery','auxiliary'):
            for change in ('changed','unavailable'):
                bad=copy.deepcopy(rec);bad['block']=block
                bad['plan_comparison']=qualified_comparison(bad['feature_snapshots']['preinvoke']['values'],change)
                self.assertEqual(models.enrich_operator_records([bad],validation)[0]['operator_model_status'],'UNAVAILABLE_PLAN_PARITY')
        bad=copy.deepcopy(rec);bad['identities']['build']='other'
        with self.assertRaisesRegex(ValueError,'exact build'):
            models.enrich_operator_records([bad],validation)
        bad=copy.deepcopy(rec);bad['nodes'][0]['metrics'][0]['unit']='ms'
        with self.assertRaisesRegex(ValueError,'units'):
            models.native_operator_target(bad['nodes'][0])
        bad=copy.deepcopy(rec);bad['nodes'][0]['metrics']*=2
        with self.assertRaisesRegex(ValueError,'duplicate'):
            models.native_operator_target(bad['nodes'][0])

    def test_freeze_and_original_receipt_evaluation(self):
        rows = [row(i) for i in range(15)]
        bundle = models.freeze(rows)
        models.validate_bundle(bundle)
        self.assertEqual(bundle['selected_candidate'], 'A')
        self.assertIn('C', bundle['unavailable_candidates'])
        self.assertEqual(bundle['candidates']['A']['selection_objective'],'handler_ns')
        self.assertEqual(bundle['secondary_candidates']['A']['selection_objective'],'query_collect_ns')
        self.assertTrue(all(f['selection_objective']=='query_collect_ns' for f in bundle['secondary_discovery_validation']['A']['outer_folds']))
        rec = record(2, 'confirmation_current')
        prediction = models.receipt(bundle, rec)
        self.assertEqual(prediction['secondary_objective'],'query_collect_ns')
        rec['prediction_receipt_sha256'] = prediction['receipt_sha256']
        rec['dispatch_started_utc_ns'] = prediction['issued_utc_ns']+1
        report = models.evaluate(bundle, [rec], [prediction], repetitions=1)
        self.assertEqual(report['status'], 'EVALUATED_ORIGINAL_RECEIPTS')
        for change in ('changed','unavailable','bare_match'):
            altered=copy.deepcopy(rec)
            altered['plan_comparison']=qualified_comparison(altered['feature_snapshots']['preinvoke']['values'],change)
            if change=='bare_match':altered.pop('plan_comparison')
            excluded=models.evaluate(bundle,[altered],[prediction],repetitions=1)
            self.assertEqual(excluded['status'],'NO_PARITY_QUALIFIED_CELLS')
            self.assertEqual(excluded['report']['confirmation_population']['feasible_completed_cells_before_parity'],1)
            self.assertEqual(altered['prediction_receipt_sha256'],prediction['receipt_sha256'])
        rec['plan_parity_status'] = 'MISMATCH'
        report = models.evaluate(bundle, [rec], [prediction], repetitions=1)
        self.assertEqual(report['status'], 'NO_PARITY_QUALIFIED_CELLS')
        self.assertEqual(report['report']['confirmation_population']['feasible_completed_cells_before_parity'],1)
        self.assertEqual(report['report']['confirmation_population']['global_below_15_percent'],0)
        self.assertEqual(report['report']['research_targets']['handler_mape_status'],'NOT_ASSESSED')
        with self.assertRaisesRegex(ValueError, 'receipt'):
            models.evaluate(bundle, [rec], [], repetitions=1)

    def test_auxiliary_exclusion_propagates_held_resources(self):
        held = [row(0)]
        aux = [row(1),row(2)]
        aux[1]['memory_mb'] = 10240
        self.assertEqual([r['cell_id'] for r in models.filter_auxiliary(aux,held)],['cell-2'])
        self.assertEqual(models.filter_auxiliary(aux,held,'query'),[])

    def test_auxiliary_stream_wall_is_not_main_query_target(self):
        rec=record(0,'auxiliary');rec['spec']['query']='T01';rec['stages_ns']={'query_stream_with_sink_ns':123}
        rows=[]
        for i in range(3):
            item=copy.deepcopy(rec);item['attempt_id']=f'aux-{i}';rows.append(item)
        means,_=models.cell_means(rows,block='auxiliary',repetitions=3,operator_only=True)
        self.assertEqual(means[0]['targets'],{'query_stream_with_sink_ns':123.})
        eligible,excluded=models.auxiliary_cells(rows)
        self.assertEqual(eligible,[])
        self.assertTrue(excluded)
        rec['spec']['query']='W1000'
        self.assertEqual(models.auxiliary_cells([rec])[1][0]['reason'],'OUTPUT_FIXTURE_NOT_OPERATOR_TRAINING')

    def test_receipt_anchor_rejects_after_dispatch(self):
        bundle = models.freeze([row(i) for i in range(15)])
        rec = record(0,'confirmation')
        prediction = models.receipt(bundle,rec)
        rec['prediction_receipt_sha256'] = prediction['receipt_sha256']
        rec['dispatch_started_utc_ns'] = prediction['issued_utc_ns']-1
        with self.assertRaisesRegex(ValueError,'prior-to-dispatch'):
            models.evaluate(bundle,[rec],[prediction],repetitions=1)

    def test_zero_stage_reports_absolute_error_without_infinite_mape(self):
        result = metrics([0.,10.], [1.,11.])
        self.assertEqual(result['zero_actual_count'], 1)
        self.assertEqual(result['mape_denominator'], 1)
        self.assertEqual(result['mae_ns'], 1.)

    def test_regret_requires_complete_feasibility_accounting(self):
        rows=[]; predictions=[]; states={}
        for i,(memory,partitions) in enumerate((m,n) for m in (1769,3072,6144,10240) for n in (1,2)):
            r=row(i);r.update(memory_mb=memory,target_partitions=partitions)
            states[r['cell_id']]={'spec':{k:r[k] for k in ('query','scale_factor','memory_mb','target_partitions')},
                                  'feasibility_status':'FEASIBLE_COMPLETE' if i else 'CONFIRMED_INFEASIBLE_IN_CAPTURE'}
            if i:
                rows.append(r);predictions.append(r['targets'])
        report=resource_regret(rows,predictions,feasibility=states)
        self.assertEqual(report['mean_regret_percent'],0)
        self.assertEqual(report['groups'][0]['confirmed_infeasible_cells'],1)
        states['cell-0']['feasibility_status']='UNKNOWN'
        self.assertEqual(resource_regret(rows,predictions,feasibility=states)['evaluated_groups'],0)

    def test_formula_b_is_frozen_post_execution_only(self):
        expected=math.expm1(1.135371991472258+.946424963602012*math.log1p(10)+
                           .05326364600591415*math.log1p(20)-1.5624810404762477*math.log1p(2))
        self.assertEqual(formula_b_prediction(10,20,2),expected)
        rec=record(0,'confirmation')
        rec['nodes']=[{'node_id':0,'name':'DataSourceExec','metrics':[{'variant':'Time','name':'time_elapsed_scanning_total','unit':'ns','availability':'MEASURED','value':'10','partition_id':0,'labels':[]}]},
                      {'node_id':1,'name':'FilterExec','metrics':[{'variant':'ElapsedCompute','name':'elapsed_compute','unit':'ns','availability':'MEASURED','value':'20','partition_id':0,'labels':[]}]}]
        report=formula_b_diagnostic([rec],repetitions=1)
        self.assertEqual(report['status'],'EVALUATED_DIAGNOSTIC')
        self.assertEqual(report['role'],'POST_EXECUTION_ONLY_NOT_RESOURCE_SELECTOR')
        rec['nodes'][0]['metrics']=[]
        self.assertEqual(formula_b_diagnostic([rec],repetitions=1)['status'],'NO_COMPLETE_DIAGNOSTIC_CELLS')

if __name__ == '__main__':
    unittest.main()
