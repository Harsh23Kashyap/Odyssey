"""Error and coverage reporting with explicit feasibility/missing-data states."""
import math
from collections import Counter, defaultdict
from workloads import QUERIES

FORMULA_B = {'intercept':1.135371991472258,'read':0.946424963602012,
             'processing':0.05326364600591415,'partitions':-1.5624810404762477}

def formula_b_prediction(read_ns,processing_ns,partitions):
    if read_ns < 0 or processing_ns < 0 or partitions not in (1,2):
        raise ValueError('Formula B requires nonnegative measured ns and N1/2')
    return math.expm1(FORMULA_B['intercept']+FORMULA_B['read']*math.log1p(read_ns)+
        FORMULA_B['processing']*math.log1p(processing_ns)+FORMULA_B['partitions']*math.log1p(partitions))

def formula_b_diagnostic(records,repetitions=10):
    """Frozen historical realized-timing formula; never a preinvoke predictor."""
    groups=defaultdict(list);excluded=[]
    for record in records:
        if 'reserve' in str(record.get('block','')).lower():
            raise ValueError('RESERVE_SEALED')
        if str(record.get('cohort','')).upper()!='RETAINED' or any(record.get(k) is not True for k in
                ('query_success','correctness_success','trace_complete','archive_complete','benchmark_eligible')):
            continue
        read,processing=0,0;read_metrics,processing_metrics=0,0;unmapped=[]
        try:
            for node in record.get('nodes',[]):
                is_scan=node.get('name')=='DataSourceExec'
                variant,name=('Time','time_elapsed_scanning_total') if is_scan else ('ElapsedCompute','elapsed_compute')
                selected=[m for m in node.get('metrics',[]) if m.get('variant')==variant and m.get('native_name',m.get('name'))==name]
                if not selected:
                    unmapped.append({'node_id':node['node_id'],'name':node['name'],'reason':'NO_METRIC_IN_FROZEN_FORMULA_FEATURE'})
                seen=set()
                for metric in selected:
                    key=(metric.get('partition_id'),tuple(sorted((l['name'],str(l['value'])) for l in metric.get('labels',[]))))
                    if key in seen or metric.get('unit')!='ns' or metric.get('availability')!='MEASURED' or not str(metric.get('value')).isdigit():
                        raise ValueError('invalid or duplicate native formula metric')
                    seen.add(key)
                    if is_scan:
                        read+=int(metric['value']);read_metrics+=1
                    else:
                        processing+=int(metric['value']);processing_metrics+=1
            if not read_metrics or not processing_metrics:
                raise ValueError('whole read or processing feature is uninstrumented; no fabricated zero')
            partitions=record.get('spec',{}).get('target_partitions',record.get('target_partitions'))
            predicted=formula_b_prediction(read,processing,partitions)
            actual=record.get('stages_ns',{}).get('query_collect_ns')
            if not isinstance(actual,(int,float)) or actual<=0 or not math.isfinite(predicted) or predicted<0:
                raise ValueError('invalid query boundary or formula output')
            groups[record['cell_id']].append({'attempt_id':record['attempt_id'],'read_ns':read,'processing_ns':processing,
                'target_partitions':partitions,'actual_query_collect_ns':actual,'predicted_formula_b_ns':predicted,
                'read_metric_count':read_metrics,'processing_metric_count':processing_metrics,'nodes_without_formula_metric':unmapped})
        except ValueError as error:
            excluded.append({'attempt_id':record['attempt_id'],'reason':str(error)})
    cells=[]
    for cell,attempts in sorted(groups.items()):
        if len(attempts)!=repetitions:
            excluded.append({'cell_id':cell,'reason':'INCOMPLETE_FORMULA_REPETITIONS','count':len(attempts)})
            continue
        cells.append({'cell_id':cell,'actual_query_collect_ns':sum(r['actual_query_collect_ns'] for r in attempts)/len(attempts),
            'predicted_formula_b_ns':sum(r['predicted_formula_b_ns'] for r in attempts)/len(attempts),'attempts':attempts})
    return {'status':'EVALUATED_DIAGNOSTIC' if cells else 'NO_COMPLETE_DIAGNOSTIC_CELLS','role':'POST_EXECUTION_ONLY_NOT_RESOURCE_SELECTOR',
        'coefficients':FORMULA_B,'cells':cells,'excluded':excluded,
        'metrics':metrics([r['actual_query_collect_ns'] for r in cells],[r['predicted_formula_b_ns'] for r in cells]) if cells else {},
        'feature_boundaries':{'read':'sum DataSourceExec Time/time_elapsed_scanning_total across native partitions',
            'processing':'sum non-DataSource ElapsedCompute/elapsed_compute; preserves historical formula definition',
            'target':'query_collect_ns physical_plan::collect boundary, now fully instrumented',
            'unmapped_nodes':'retained as coverage gaps; they are not claims of zero operator work',
            'units':'integer nanoseconds; predictions averaged per attempt before cell scoring'},
        'limitation':'Realized features are available only after execution; instrumented runtime differs from historical capture; overlap is not subtracted from wall time.'}

def percentile(values, fraction):
    values = sorted(values)
    if not values:
        return None
    index = (len(values) - 1) * fraction
    lo = int(index)
    return values[lo] + (values[min(lo + 1, len(values) - 1)] - values[lo]) * (index - lo)

def metrics(actual, predicted):
    if len(actual) != len(predicted) or not actual:
        raise ValueError('metrics need nonempty paired values')
    if any(not math.isfinite(x) for x in actual + predicted) or any(x < 0 for x in actual + predicted):
        raise ValueError('nonfinite or negative timing')
    signed = [p - a for a, p in zip(actual, predicted)]
    ape = [abs(p - a) / a * 100 for a, p in zip(actual, predicted) if a > 0]
    bias = [(p - a) / a * 100 for a, p in zip(actual, predicted) if a > 0]
    n = len(actual)
    return dict(count=n, mape_denominator=len(ape), zero_actual_count=n-len(ape),
                mape_percent=sum(ape)/len(ape) if ape else None,
                signed_bias_percent=sum(bias)/len(bias) if bias else None,
                signed_bias_ns=sum(signed)/n, mae_ns=sum(abs(x) for x in signed)/n,
                rmse_ns=math.sqrt(sum(x*x for x in signed)/n),
                ape_median_percent=percentile(ape, .5), absolute_error_median_ns=percentile([abs(x) for x in signed], .5),
                ape_p90_percent=percentile(ape, .9), ape_p95_percent=percentile(ape, .95),
                below_15_count=sum(x < 15 for x in ape),
                below_15_percent=100*sum(x < 15 for x in ape)/len(ape) if ape else None,
                ape_percent=ape)

def paired_report(rows, predictions):
    if len(rows) != len(predictions):
        raise ValueError('prediction/observation count mismatch')
    groups = defaultdict(list)
    for row, prediction in zip(rows, predictions):
        groups['all'].append((row, prediction))
        for key in ('query', 'scale_factor', 'memory_mb', 'target_partitions'):
            groups[f'{key}:{row[key]}'].append((row, prediction))
    result = {}
    for group, values in groups.items():
        targets = sorted(set.intersection(*(set(r['targets']) & set(p) for r, p in values)))
        result[group] = {stage: metrics([float(r['targets'][stage]) for r, _ in values],
                                        [float(p[stage]) for _, p in values]) for stage in targets}
    handler = result.get('all', {}).get('handler_ns', {})
    query_errors = {key.removeprefix('query:'):value['handler_ns']['mape_percent']
                    for key,value in result.items() if key.startswith('query:') and 'handler_ns' in value}
    missing_queries = [query for query in QUERIES if query not in query_errors or query_errors[query] is None]
    every_query_passed = None if missing_queries else all(query_errors[query] < 15 for query in QUERIES)
    result['research_targets'] = {
        'handler_mape_below_10': handler.get('mape_percent') is not None and handler['mape_percent'] < 10,
        'every_query_mean_ape_below_15': every_query_passed,
        'every_query_mean_ape_status': 'NOT_ASSESSED' if missing_queries else 'PASS' if every_query_passed else 'FAIL',
        'query_coverage': {'expected_query_ids':list(QUERIES),'observed_query_ids':sorted(query_errors),
                           'missing_query_ids':missing_queries,'complete':not missing_queries},
        'at_least_90_percent_cells_below_15': handler.get('below_15_percent') is not None and handler['below_15_percent'] >= 90,
        'status': 'OBSERVED_TARGETS_NOT_GUARANTEES',
    }
    return result

def confirmation_population_report(complete_rows, eligible_rows, predictions):
    """Keep the complete-cell denominator fixed before plan-parity abstention.

    Conditional errors describe predictions whose original catalog matched the
    worker plan. They cannot turn a reduced subset into a global target PASS.
    """
    complete_ids={r['cell_id'] for r in complete_rows}
    eligible_ids={r['cell_id'] for r in eligible_rows}
    if len(complete_ids)!=len(complete_rows) or len(eligible_ids)!=len(eligible_rows) or not eligible_ids<=complete_ids:
        raise ValueError('confirmation population identities are duplicate or inconsistent')
    report=paired_report(eligible_rows,predictions)
    conditional=dict(report['research_targets'])
    report['conditional_research_targets']=conditional
    report['conditional_error_scope']='Complete qualified cells with original predictions and runtime/catalog plan parity.'
    handler=report.get('all',{}).get('handler_ns',{})
    missing_prediction_ids=[r['cell_id'] for r,p in zip(eligible_rows,predictions,strict=True)
                            if 'handler_ns' not in p]
    count=handler.get('below_15_count',0)
    denominator=len(complete_rows)
    abstained=sorted(complete_ids-eligible_ids)
    point_predictions_complete=not missing_prediction_ids and handler.get('mape_denominator',0)==len(eligible_rows)
    global_percent=100*count/denominator if denominator and point_predictions_complete else None
    report['confirmation_population']={
        'policy':'PRE_PARITY_COMPLETE_CELLS_ABSTENTIONS_NONPASSES_V1',
        'feasible_completed_cells_before_parity':denominator,
        'parity_qualified_cells':len(eligible_rows),'parity_abstained_cell_ids':abstained,
        'parity_abstained_cells':len(abstained),'missing_handler_prediction_cell_ids':missing_prediction_ids,
        'global_below_15_count':count,'global_below_15_denominator':denominator,
        'global_below_15_percent':global_percent,
        'abstention_policy':'Plan-parity abstentions remain in the global denominator and are not threshold passes.',
        'missing_prediction_policy':'Absent handler point predictions make global coverage NOT_ASSESSED; never shrink the denominator.'}
    targets=report['research_targets']
    full_means=bool(denominator) and not abstained and point_predictions_complete
    targets['handler_mape_below_10']=conditional['handler_mape_below_10'] if full_means else None
    targets['handler_mape_status']=('PASS' if targets['handler_mape_below_10'] else 'FAIL') if full_means else 'NOT_ASSESSED'
    if not full_means:
        targets['every_query_mean_ape_below_15']=None
        targets['every_query_mean_ape_status']='NOT_ASSESSED'
    targets['at_least_90_percent_cells_below_15']=global_percent>=90 if global_percent is not None else None
    targets['cell_coverage_status']=('PASS' if global_percent>=90 else 'FAIL') if global_percent is not None else 'NOT_ASSESSED'
    targets['evaluation_population']='All qualified complete cells before plan-parity filtering; conditional metrics reported separately.'
    return report

def coverage(records):
    return dict(attempts=len(records), statuses=dict(Counter(str(r.get('outcome', r.get('failure', 'UNKNOWN'))) for r in records)),
                qualified=sum(r.get('benchmark_eligible') is True for r in records),
                query_failed=sum(r.get('query_success') is False for r in records),
                trace_incomplete=sum(r.get('trace_complete') is not True for r in records),
                archive_incomplete=sum(r.get('archive_complete') is not True for r in records),
                limitation='Low timing error does not establish feasibility of an unobserved configuration.')

def resource_regret(rows, predictions, objective='time', feasibility=None):
    if len(rows) != len(predictions):
        raise ValueError('prediction/observation count mismatch')
    groups = defaultdict(list)
    for row, pred in zip(rows, predictions):
        groups[(row['query'], row['scale_factor'])].append((row, pred))
    declared = defaultdict(dict)
    for cell_id,state in (feasibility or {}).items():
        spec = state['spec']
        declared[(spec['query'],spec['scale_factor'])][cell_id] = state
    values = []
    for key in sorted(set(groups) | set(declared)):
        group = groups[key]
        expected = {r['cell_id'] for r, _ in group}
        resource_grid = {(r['memory_mb'],r['target_partitions']) for r, _ in group}
        full_grid = {(m,n) for m in (1769,3072,6144,10240) for n in (1,2)}
        if declared:
            states = declared[key]
            declared_grid = {(s['spec']['memory_mb'],s['spec']['target_partitions']) for s in states.values()}
            complete = {cell for cell,state in states.items() if state['feasibility_status']=='FEASIBLE_COMPLETE'}
            unavailable = [cell for cell,state in states.items() if state['feasibility_status'] not in ('FEASIBLE_COMPLETE','CONFIRMED_INFEASIBLE_IN_CAPTURE')]
            valid = len(states)==8 and declared_grid==full_grid and not unavailable and complete==expected
            infeasible = len(states)-len(complete)-len(unavailable)
        else:
            valid = len(expected)==8 and resource_grid==full_grid
            unavailable,infeasible = [],0
        if not valid:
            values.append({'query': key[0], 'scale_factor': key[1], 'status': 'INCOMPLETE_FEASIBILITY_GRID'})
            continue
        if not group:
            values.append({'query':key[0],'scale_factor':key[1],'status':'NO_OBSERVED_FEASIBLE_CHOICE','confirmed_infeasible_cells':infeasible})
            continue
        def cost(r, p=None):
            duration = (p or r['targets'])['handler_ns']
            return duration * (r['memory_mb'] if objective == 'memory_time_proxy' else 1)
        chosen, prediction = min(group, key=lambda item: (cost(*item), item[0]['cell_id']))
        best = min(cost(r) for r, _ in group)
        values.append(dict(query=key[0], scale_factor=key[1], status='OBSERVED_COMPLETE_FEASIBILITY_ACCOUNTING',
                           feasible_cells=len(group),confirmed_infeasible_cells=infeasible,
                           chosen_cell=chosen['cell_id'], regret_percent=(cost(chosen)-best)/best*100 if best else None))
    completed = [r['regret_percent'] for r in values if r.get('regret_percent') is not None]
    return {'objective': objective, 'groups': values,
            'evaluated_groups':len(completed),'mean_regret_percent':sum(completed)/len(completed) if completed else None,
            'feasibility_note':'Conditional on the observed feasible set in this frozen capture; not a pre-execution feasibility predictor.',
            'cost_note': 'Memory-time proxy is not AWS billed cost; exact cost needs request-level billing evidence.'}


def load_billing_contract(root):
    """Freeze published regional marginal Lambda tariffs, not account discounts."""
    import json
    from pathlib import Path
    from actions import digest
    from workloads import digest as json_digest
    root=Path(root); path=root/'evidence/sources/pricing/regional-price-index.json'
    index=json.loads(path.read_text()); config=json.loads((root/'config/campaign.json').read_text())
    source=index['prices']['AWSLambda']
    if digest(root/source['path']) != source['sha256'] or index['region'] != config['aws']['region']:
        raise ValueError('BILLING_PRICE_SOURCE_OR_REGION_MISMATCH')
    def rate(usage):
        matched=[x for x in source['dimensions'] if x['attributes'].get('usagetype')==usage and x['begin']=='0']
        if len(matched)!=1 or not math.isfinite(float(matched[0]['usd'])) or float(matched[0]['usd'])<0:
            raise ValueError('AMBIGUOUS_BILLING_RATE:'+usage)
        return float(matched[0]['usd'])
    # This campaign is pinned to x86_64/us-west-1. A new architecture/region
    # needs a newly reviewed tariff mapping rather than falling back silently.
    if index['region']!='us-west-1':raise ValueError('UNSUPPORTED_BILLING_REGION')
    result={'schema_version':1,'status':'FROZEN_PUBLIC_MARGINAL_TARIFF','architecture':'x86_64','region':index['region'],
        'lambda_gb_second_usd':rate('USW1-Lambda-GB-Second'),'lambda_request_usd':rate('USW1-Request'),
        'lambda_tmp_gb_second_usd':rate('USW1-Lambda-Storage-GB-Second'),
        'ephemeral_storage_mb':config['controls']['tmp_mb'],'free_ephemeral_storage_mb':512,
        'price_index_sha256':digest(path),'price_source_sha256':source['sha256'],
        'price_source_url':source['url'],'price_retrieved_at':index['retrieved_at'],
        'scope':'Lambda billed compute + configured extra ephemeral-storage duration + one request; excludes free tiers, credits, negotiated discounts and ancillary S3/log/archive charges.'}
    result['contract_sha256']=json_digest(result)
    return result


def lambda_tariff_cost(duration_ms,memory_mb,contract):
    from workloads import digest as json_digest
    if contract.get('contract_sha256') != json_digest({k:v for k,v in contract.items() if k!='contract_sha256'}):
        raise ValueError('billing contract checksum mismatch')
    if not math.isfinite(duration_ms) or duration_ms<0 or memory_mb<=0:
        raise ValueError('invalid Lambda cost duration/resource')
    seconds=duration_ms/1000
    return (seconds*memory_mb/1024*contract['lambda_gb_second_usd']+
            seconds*max(0,contract['ephemeral_storage_mb']-contract['free_ephemeral_storage_mb'])/1024*contract['lambda_tmp_gb_second_usd']+
            contract['lambda_request_usd'])


def billed_cost_regret(rows,predictions,records,contract=None,feasibility=None):
    """Score a frozen handler-based choice against actually billed Lambda cost."""
    if contract is None:return {'status':'NOT_CONFIGURED','objective':'observed_lambda_billed_tariff_cost'}
    by_attempt={r['attempt_id']:r for r in records};qualified=[];forecasts=[];excluded=[]
    for row,prediction in zip(rows,predictions,strict=True):
        costs=[];billing=[];reason=None
        for attempt_id in row['attempt_ids']:
            record=by_attempt.get(attempt_id,{})
            if 'reserve' in str(record.get('block','')).lower():raise ValueError('RESERVE_SEALED')
            platform=record.get('platform') or {}
            billed=platform.get('billed_duration_ms');memory=platform.get('memory_mb')
            if (not record.get('request_id') or platform.get('request_id')!=record.get('request_id') or
                platform.get('join_complete') is not True or memory!=row['memory_mb'] or
                isinstance(billed,bool) or not isinstance(billed,(int,float)) or not math.isfinite(billed) or billed<0):
                reason='MISSING_OR_MISMATCHED_EXACT_BILLED_REPORT';break
            cost=lambda_tariff_cost(billed,memory,contract);costs.append(cost)
            billing.append({'attempt_id':attempt_id,'request_id':record['request_id'],'billed_duration_ms':billed,'memory_mb':memory,'cost_usd':cost})
        if reason or not costs:
            excluded.append({'cell_id':row['cell_id'],'reason':reason or 'NO_BILLED_ATTEMPTS'});continue
        # This selection remains explicitly a handler-duration heuristic; it
        # does not pretend the application prefix is an AWS billed-duration model.
        heuristic_ms=math.ceil(prediction['handler_ns']/1e6)
        item=dict(row,targets={'handler_ns':sum(costs)/len(costs)},billing=billing)
        qualified.append(item);forecasts.append({'handler_ns':lambda_tariff_cost(heuristic_ms,row['memory_mb'],contract)})
    result=resource_regret(qualified,forecasts,objective='observed_lambda_billed_tariff_cost',feasibility=feasibility)
    result.update(status='EVALUATED' if result['evaluated_groups'] else 'NO_COMPLETE_BILLING_GRIDS',
        cost_note=contract['scope'],price_contract=contract,excluded=excluded,
        selector='Original frozen handler prediction rounded up to milliseconds, then marginal Lambda tariff; a declared cost-selection heuristic, not a fitted AWS-billing predictor.',
        oracle='Mean actual request-ID-joined Billed Duration × configured memory/storage tariff + request charge, on observed feasible complete cells.',
        measured_cells=[{'cell_id':r['cell_id'],'mean_billed_cost_usd':r['targets']['handler_ns'],'attempts':r['billing']} for r in qualified])
    return result
