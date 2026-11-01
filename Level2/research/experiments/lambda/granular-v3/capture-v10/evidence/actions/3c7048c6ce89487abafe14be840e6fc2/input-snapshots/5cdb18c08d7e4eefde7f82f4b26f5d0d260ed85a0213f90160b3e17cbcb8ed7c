"""Frozen historical v2 transfer with explicit feature/target compatibility.

The reference is diagnostic and cannot alter discovery selection. Its original
inference arithmetic is archived verbatim in historical_v2_inference.py.
"""
import copy
import json
import math
from collections import defaultdict
from pathlib import Path
from actions import digest
from workloads import digest as json_digest
from historical_v2_inference import predict_model, validate_bundle

COUNT_NAMES = {'scans': {'DataSourceExec'}, 'joins': {'HashJoinExec','NestedLoopJoinExec','SortMergeJoinExec'},
               'sorts': {'SortExec','SortExec(TopK)'}, 'aggregates': {'AggregateExec'}, 'repartitions': {'RepartitionExec'}}


def load_contract(root):
    root = Path(root)
    manifest = json.loads((root/'config/historical-v2-transfer.json').read_text())
    for source in manifest['sources']:
        if digest(root/source['path']) != source['sha256']:
            raise ValueError('HISTORICAL_TRANSFER_SOURCE_CHANGED:'+source['path'])
    bundle = json.loads((root/manifest['model_path']).read_text())
    validate_bundle(bundle)
    if bundle['model_format_version'] != 2 or bundle['duration_unit'] != 'integer_nanoseconds':
        raise ValueError('unsupported historical transfer model or unit')
    candidate = bundle['selected_candidate']
    result = dict(schema_version=1, role='FROZEN_HISTORICAL_REFERENCE_NOT_SELECTION_CANDIDATE',
        model_sha256=digest(root/manifest['model_path']), selected_candidate=candidate,
        stages=copy.deepcopy(bundle['candidates'][candidate]['stages']),
        input_manifest_sha256=bundle['input_manifest_sha256'], sources=manifest['sources'],
        feature_mapping=manifest['feature_mapping'], target_mapping=manifest['target_mapping'], source_reproducibility=manifest['source_reproducibility'])
    # Only inference parameters are copied into the new bundle, not old tuning scores.
    result['stages']=[{'name':x['name'],'model':x['model']} for x in result['stages']]
    result['contract_sha256']=json_digest(result)
    return result


def validate_contract(contract):
    if contract.get('contract_sha256') != json_digest({k:v for k,v in contract.items() if k!='contract_sha256'}):
        raise ValueError('historical contract checksum mismatch')
    if contract.get('role') != 'FROZEN_HISTORICAL_REFERENCE_NOT_SELECTION_CANDIDATE':
        raise ValueError('invalid historical role')


def predict(contract, raw, nodes, identities):
    if contract is None:
        return {'status':'NOT_CONFIGURED','predictions_ns':{}}
    validate_contract(contract)
    base={'contract_sha256':contract['contract_sha256'],'model_sha256':contract['model_sha256'],
          'selected_candidate':contract['selected_candidate'],'target_mapping':contract['target_mapping']}
    if identities.get('data') != contract['input_manifest_sha256']:
        return dict(base,status='ABSTAIN_INPUT_MANIFEST_MISMATCH',predictions_ns={})
    features=copy.deepcopy(raw)
    # Historical SortExec count excludes SortPreservingMergeExec. Do not use
    # the newer broader family count just because the feature has the same name.
    if nodes and all(isinstance(n.get('name'),str) for n in nodes):
        for feature,names in COUNT_NAMES.items():
            features[feature]=sum(n['name'] in names for n in nodes)
    try:
        predictions={x['name']+'_ns':predict_model(x['model'],features,2) for x in contract['stages']
                     if contract['target_mapping'][x['name']]['status']=='COMPATIBLE'}
    except (ValueError,KeyError,TypeError) as error:
        return dict(base,status='ABSTAIN_FEATURE_COMPATIBILITY',reason=str(error),predictions_ns={})
    abstentions={name:spec for name,spec in contract['target_mapping'].items() if spec['status']!='COMPATIBLE'}
    return dict(base,status='FEATURES_PARTIALLY_COMPATIBLE' if abstentions else 'FEATURES_COMPATIBLE',stage_abstentions=abstentions,mapped_preinvoke_features=features,
                mapped_feature_sha256=json_digest(features),predictions_ns=predictions,
                target_scope='Only declared compatible stage boundaries may be scored; handler/other abstain.')


def report(contract, records, receipts, repetitions=10, expected_model_sha256=None):
    from reporting import metrics
    if contract is None:
        return {'status':'NOT_CONFIGURED','role':'HISTORICAL_REFERENCE_ONLY'}
    validate_contract(contract)
    by_attempt={x['attempt_id']:x for x in receipts};groups=defaultdict(list);excluded=[]
    for row in records:
        if 'reserve' in str(row.get('block','')).lower():
            raise ValueError('RESERVE_SEALED')
        if str(row.get('cohort','')).upper()!='RETAINED' or any(row.get(k) is not True for k in
            ('query_success','correctness_success','trace_complete','archive_complete','benchmark_eligible')):
            continue
        original=by_attempt.get(row['attempt_id'],{})
        anchor_valid=(original.get('record_type')=='PREDICTION_BEFORE_INVOKE' and
            original.get('receipt_sha256')==json_digest({k:v for k,v in original.items() if k!='receipt_sha256'}) and
            row.get('prediction_receipt_sha256')==original.get('receipt_sha256') and
            isinstance(original.get('issued_utc_ns'),int) and isinstance(row.get('dispatch_started_utc_ns'),int) and
            original['issued_utc_ns']<=row['dispatch_started_utc_ns'] and
            all(original.get(k)==row.get(k) for k in ('campaign_id','block','cell_id','attempt_id')) and
            original.get('identities',{})==row.get('identities',row.get('expected_identities',{})) and
            (expected_model_sha256 is None or original.get('model_sha256')==expected_model_sha256))
        if not anchor_valid:
            excluded.append({'attempt_id':row['attempt_id'],'reason':'INVALID_OR_UNANCHORED_HISTORICAL_PREDICTION_RECEIPT'});continue
        pred=original.get('historical_v2_prediction',{})
        if row.get('plan_parity_status')!='MATCH' or pred.get('status') not in ('FEATURES_COMPATIBLE','FEATURES_PARTIALLY_COMPATIBLE') or pred.get('contract_sha256')!=contract['contract_sha256']:
            excluded.append({'attempt_id':row['attempt_id'],'reason':pred.get('status','MISSING_ORIGINAL_HISTORICAL_RECEIPT')});continue
        try:
            values={name:float(row['stages_ns'][target['current_field']]) for name,target in contract['target_mapping'].items() if target['status']=='COMPATIBLE'}
            if any(not math.isfinite(v) or v<0 for v in values.values()):raise ValueError('invalid target')
            forecasts={name:pred['predictions_ns'][name+'_ns'] for name in values}
        except (ValueError,KeyError,TypeError) as error:
            excluded.append({'attempt_id':row['attempt_id'],'reason':'MISSING_COMPATIBLE_TARGET:'+str(error)});continue
        groups[row['cell_id']].append({'actual':values,'predicted':forecasts,'attempt_id':row['attempt_id']})
    cells=[]
    for cell,items in sorted(groups.items()):
        if len(items)!=repetitions:
            excluded.append({'cell_id':cell,'reason':'INCOMPLETE_HISTORICAL_TRANSFER_REPETITIONS','count':len(items)});continue
        cells.append({'cell_id':cell,'attempt_ids':[x['attempt_id'] for x in items],
            'actual_ns':{k:sum(x['actual'][k] for x in items)/len(items) for k in items[0]['actual']},
            'predicted_ns':{k:sum(x['predicted'][k] for x in items)/len(items) for k in items[0]['predicted']}})
    return {'status':'EVALUATED_COMPATIBLE_STAGES' if cells else 'NO_COMPATIBLE_COMPLETE_CELLS',
        'role':'HISTORICAL_REFERENCE_ONLY_NEVER_REFIT_OR_SELECT','model_sha256':contract['model_sha256'],
        'contract_sha256':contract['contract_sha256'],'cells':cells,'excluded':excluded,
        'metrics':{k:metrics([c['actual_ns'][k] for c in cells],[c['predicted_ns'][k] for c in cells]) for k in cells[0]['actual_ns']} if cells else {},
        'target_mapping':contract['target_mapping'],
        'limitation':'Measured transfer to instrumented capture, not reproduction of old uninstrumented performance; original frozen coefficients are unchanged.'}
