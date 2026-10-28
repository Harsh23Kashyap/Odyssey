"""Leakage-aware offline ridge models. Reserve records are refused by every CLI.

No coefficients are shipped: freeze fits actual qualified discovery records.
Operator-aware training is unavailable unless validated operator targets and
pre-invocation node features exist in those records.
"""
import argparse
import copy
import datetime as dt
import json
import math
import itertools
import subprocess
import time
import sys
from collections import defaultdict
from pathlib import Path
import numpy as np
from workloads import digest, QUERIES, SCALES, MEMORIES, PARTITIONS
from plan_diff import qualified_plan_parity, REQUIRED_INPUT_FEATURES
from reporting import metrics, paired_report, confirmation_population_report, resource_regret, coverage,formula_b_diagnostic

ALPHAS = (.01, .1, 1., 10., 100.)
BASE = ('input_bytes', 'input_rows', 'object_count', 'memory_mb', 'target_partitions',
        'scans', 'joins', 'sorts', 'aggregates', 'repartitions', 'projected_column_fraction')
FETCH = ('input_bytes', 'object_count', 'memory_mb')
OTHER = ('input_bytes', 'input_rows', 'object_count', 'memory_mb', 'target_partitions')
NODE_FEATURES = ('input_rows', 'input_bytes', 'partition_count', 'memory_mb', 'target_partitions')
FAMILIES = ('scan','filter','projection','aggregate','join','sort','repartition','other')
AVAILABILITY = ('PREINVOKE', 'PRE_INVOCATION', 'CATALOG')
PLAN_CANONICALIZATION = 'canonical-input-files-v2'
QUERY_SUMMARY_FEATURES = ('predicted_sum_work_ns', 'predicted_max_work_ns', 'operator_count',
                         'unsupported_operator_count', 'memory_mb', 'target_partitions',
                         *(family + '_operator_count' for family in FAMILIES))
PREINVOKE_FEATURE_ALLOWLIST = frozenset(BASE)

class Unavailable(ValueError):
    pass

def native_operator_target(node):
    """Pinned DataFusion50.3 native elapsed work. Never label this CPU/wall."""
    if node['family'] == 'scan':
        variant, name = 'Time', 'time_elapsed_scanning_total'
    elif node['family'] == 'repartition':
        variant, name = 'Time', 'repartition_time'
    else:
        variant, name = 'ElapsedCompute', 'elapsed_compute'
    selected = [m for m in node.get('metrics',[]) if m.get('variant') == variant and m.get('native_name',m.get('name')) == name]
    if not selected:
        raise Unavailable('native target absent for '+node['name'])
    partition_count = node.get('partition_count', node.get('static_features', {}).get('partition_count'))
    if (isinstance(partition_count, bool) or not isinstance(partition_count, int)
            or partition_count <= 0):
        raise Unavailable('native target lacks a valid expected partition count for '+node['name'])
    keys = set()
    partitions = set()
    total = 0
    for metric in selected:
        if metric.get('unit') != 'ns':
            raise ValueError('native operator metric units mismatch')
        partition = metric.get('partition_id')
        if isinstance(partition, bool) or not isinstance(partition, int) or not 0 <= partition < partition_count:
            raise ValueError('native operator metric has an invalid or out-of-range partition id')
        if metric.get('availability') != 'MEASURED' or metric.get('value') is None:
            raise Unavailable('native operator timer unmeasured; partial partition sums are not complete targets')
        labels = metric.get('labels', [])
        if not isinstance(labels, list):
            raise ValueError('native operator metric labels must be a list')
        key = (partition,digest(labels))
        if key in keys:
            raise ValueError('duplicate native operator metric partition/labels')
        keys.add(key)
        partitions.add(partition)
        value = metric.get('value')
        if isinstance(value,bool) or not str(value).isdigit():
            raise ValueError('native operator duration is not a nonnegative integer')
        if int(value) == 0:
            raise Unavailable('native Time/ElapsedCompute zero means unmeasured, not a zero-duration target')
        total += int(value)
    # Every observed ID was checked against [0, partition_count), so equal
    # cardinality proves coverage without allocating a potentially huge range.
    if len(partitions) != partition_count:
        raise Unavailable('native operator target is missing one or more partition metrics')
    scope = ('operator_local_elapsed_excludes_child_compute_includes_descheduling' if variant == 'ElapsedCompute'
             else 'native_scan_total_scope' if node['family'] == 'scan' else 'native_batch_repartition_scope')
    return total, {'variant':variant,'native_name':name,'unit':'ns','partitions_observed':len(partitions),
                   'metric_count':len(keys),
                   'native_scope':scope,'semantics':'elapsed_work_sum_may_overlap_other_nodes_and_partitions_not_cpu_or_wall_sum'}

def validate_operator_mapping(records, source_identities):
    """Create a build-bound mapping from actual successful calibration captures.

    This validates extraction and observed coverage, not CPU exclusivity or
    completeness of every possible DataFusion operator.
    """
    if not records:
        raise ValueError('mapping requires actual calibration observations')
    builds = {r.get('identities',{}).get('build') for r in records}
    if None in builds or len(builds) != 1:
        raise ValueError('mapping observations require one exact recorded build identity')
    if not isinstance(source_identities, list) or not source_identities:
        raise ValueError('mapping requires pinned native source identities')
    source_paths = set()
    for identity in source_identities:
        if (not isinstance(identity, dict) or not isinstance(identity.get('path'), str)
                or not isinstance(identity.get('sha256'), str)
                or len(identity['sha256']) != 64
                or any(char not in '0123456789abcdef' for char in identity['sha256'])):
            raise ValueError('mapping source identity must include a path and lowercase SHA256')
        if identity['path'] in source_paths:
            raise ValueError('mapping source identity paths must be unique')
        source_paths.add(identity['path'])
    supported, absent, examples = {}, set(), []
    for record in records:
        refuse_reserve(record.get('block'))
        if record.get('query_success') is not True or record.get('correctness_success') is not True:
            raise ValueError('mapping calibration query/correctness failed')
        for node in record.get('nodes',[]):
            try:
                value, rule = native_operator_target(node)
            except Unavailable:
                absent.add(node['name'])
                continue
            identity = {'family':node['family'],'variant':rule['variant'],'native_name':rule['native_name']}
            if node['name'] in supported and supported[node['name']] != identity:
                raise ValueError('operator mapping changed across calibration')
            supported[node['name']] = identity
            examples.append({'attempt_id':record.get('attempt_id'),'node_id':node['node_id'],
                             'name':node['name'],'value_ns':value,'metric_count':rule['metric_count']})
    if not supported:
        raise Unavailable('no supported observed native operator targets')
    result = {'schema_version':3,'status':'VALIDATED_NATIVE_EXTRACTION', 'build_sha256':next(iter(builds)),
        'mapping_version':'datafusion50.3-native-work-v1','source_identities':source_identities,
        'supported_operators':supported,'operators_without_supported_metric':sorted(absent),
        'examples':examples,'calibration_observations_sha256':digest(records),
        'semantics':'native elapsed work summed across reported partitions; scopes differ by metric; overlap prevents summation as wall or CPU',
        'unknown_nodes':'retained; not assigned zero; query wall regression learns unmodeled remainder'}
    result['mapping_sha256'] = digest(result)
    return result

def node_descriptors(node, features):
    result = {key:features[key] for key in ('input_rows','input_bytes','memory_mb','target_partitions')}
    result['partition_count'] = node.get('partition_count',node.get('static_features',{}).get('partition_count'))
    if result['partition_count'] is None:
        raise Unavailable('missing preinvoke node partition count')
    transform(result,NODE_FEATURES)
    return result

def enrich_operator_records(records, validation):
    if validation.get('status') != 'VALIDATED_NATIVE_EXTRACTION' or validation.get('mapping_sha256') != digest({k:v for k,v in validation.items() if k != 'mapping_sha256'}):
        raise ValueError('invalid operator mapping validation')
    enriched = []
    for original in records:
        record = copy.deepcopy(original)
        refuse_reserve(record.get('block'))
        if record.get('query_success') is not True or record.get('correctness_success') is not True:
            record['operator_model_status'] = 'UNAVAILABLE_QUERY_OR_CORRECTNESS'
            enriched.append(record)
            continue
        if record.get('identities',{}).get('build') != validation['build_sha256']:
            raise ValueError('operator mapping is not validated for this exact build')
        if not qualified_plan_parity(record):
            record['operator_model_status'] = 'UNAVAILABLE_PLAN_PARITY'
            enriched.append(record)
            continue
        snapshot = record.get('feature_snapshots',{}).get('preinvoke',record.get('features'))
        features = values(snapshot)
        catalog = {str(n['node_id']):n for n in snapshot.get('nodes',[])}
        if not catalog:
            raise Unavailable('operator enrichment needs original preinvoke catalog nodes')
        output = []
        for observed in record.get('nodes',[]):
            declared = catalog.get(str(observed['node_id']))
            if declared is None or any(declared.get(k) != observed.get(k) for k in ('name','family','parent_ids','partition_count')):
                raise ValueError('preinvoke/observed operator identity mismatch')
            node = copy.deepcopy(observed)
            node.update(static_features=node_descriptors(declared,features),feature_availability='PREINVOKE',
                        mapping_sha256=validation['mapping_sha256'])
            rule = validation['supported_operators'].get(node['name'])
            node['model_supported'] = rule is not None
            if rule is None:
                node['target_status'] = 'UNSUPPORTED_NATIVE_TARGET_RETAINED'
                node['targets_ns'] = {}
            else:
                try:
                    target, semantics = native_operator_target(observed)
                except Unavailable as error:
                    node.update(model_supported=False,target_status='UNMEASURED_NATIVE_TARGET_RETAINED',
                                targets_ns={},target_unavailable_reason=str(error))
                else:
                    if any(semantics[k] != rule[k] for k in ('variant','native_name')) or node['family'] != rule['family']:
                        raise ValueError('runtime target differs from validated rule')
                    node.update(target_status='VALIDATED',targets_ns={'operator_work_ns':target},target_semantics=semantics)
            output.append(node)
        if {str(n['node_id']) for n in output} != set(catalog):
            raise ValueError('incomplete observed operator node coverage')
        record['nodes'] = output
        record['operator_model_status'] = 'ENRICHED_FROM_ORIGINAL_PREINVOKE_AND_VALIDATED_NATIVE_METRICS'
        record['operator_target_coverage'] = {'total_nodes':len(output),'supported_nodes':sum(n['model_supported'] for n in output),
            'unsupported_names':sorted({n['name'] for n in output if not n['model_supported']}),
            'unmeasured_nodes':sum(n['target_status']=='UNMEASURED_NATIVE_TARGET_RETAINED' for n in output),
            'mapping_sha256':validation['mapping_sha256']}
        enriched.append(record)
    return enriched

def refuse_reserve(block):
    if 'reserve' in str(block).lower():
        raise ValueError('RESERVE_SEALED: normal model commands cannot read reserve records')

def values(snapshot):
    if not isinstance(snapshot, dict):
        raise ValueError('missing preinvoke snapshot')
    availability = str(snapshot.get('available_at', snapshot.get('availability', ''))).upper()
    if availability not in AVAILABILITY:
        raise ValueError('features must explicitly declare PREINVOKE/CATALOG availability')
    result = snapshot.get('values', snapshot.get('features'))
    if not isinstance(result, dict) or not result:
        raise ValueError('missing preinvoke feature values')
    unknown = set(result) - PREINVOKE_FEATURE_ALLOWLIST
    if unknown:
        raise ValueError('preinvoke feature is outside the static model allowlist: ' + ', '.join(sorted(unknown)))
    for value in result.values():
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise ValueError('features must be finite numeric scalars')
    if snapshot.get('feature_sha256') not in (None, digest(result)):
        raise ValueError('feature snapshot checksum mismatch')
    return result

def read_records(path):
    refuse_reserve(str(path))
    result = []
    with Path(path).open() as handle:
        for line in handle:
            if not line.strip():
                continue
            row = json.loads(line)
            refuse_reserve(row.get('block', row.get('block_id')))
            if row.get('record_type') not in (None, 'OUTCOME', 'OBSERVATION'):
                continue
            if 'observation' in row:
                observation = dict(row['observation'])
                for key in ('campaign_id', 'block', 'cell_id', 'attempt_id', 'cohort', 'spec'):
                    if key not in observation and key in row:
                        observation[key] = row[key]
                row = observation
            refuse_reserve(row.get('block', row.get('block_id')))
            result.append(row)
    return result

def target_boundary(record):
    from application_timing import CONTRACT
    current = record.get('application_timing_contract') or record.get('model_target_boundary')
    if current is not None and current != CONTRACT:
        raise ValueError('unsupported application model target boundary')
    return CONTRACT if current else 'LEGACY_PREFIX_TIMING'

def training_stage_map(record):
    from application_timing import CONTRACT
    if target_boundary(record) == CONTRACT:
        if record.get('model_target_boundary') != CONTRACT or not isinstance(record.get('model_stages_ns'), dict):
            raise Unavailable('direct full-application targets missing; prefix is not a substitute')
        return dict(record['model_stages_ns'])
    return dict(record['stages_ns'])

def canonical_targets(record):
    stages = training_stage_map(record)
    aliases = {'handler_ns': ('application_handler_wall_ns', 'handler_total_ns'),
               'fetch_ns': ('s3_transfer_ns',), 'query_collect_ns': ('execution_ns', 'collect_ns')}
    for key, alternatives in aliases.items():
        if key not in stages:
            for alias in alternatives:
                if alias in stages:
                    stages[key] = stages[alias]
                    break
    for key in ('handler_ns', 'fetch_ns', 'query_collect_ns'):
        if key not in stages:
            raise Unavailable('missing measured target: ' + key)
    for key, value in stages.items():
        if not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(value) or value < 0:
            raise ValueError('missing/negative/nonfinite stage: ' + key)
    if stages['handler_ns'] <= 0:
        raise ValueError('nonpositive handler target')
    stages['other_ns'] = stages['handler_ns']-stages['fetch_ns']-stages['query_collect_ns']
    if stages['other_ns'] < 0:
        raise ValueError('overlapping or invalid outer boundaries')
    return stages

def cell_means(records, block='discovery', repetitions=10, operator_only=False):
    refuse_reserve(block)
    groups = defaultdict(list)
    seen = set()
    excluded = []
    campaigns = {r.get('campaign_id') for r in records}
    if len(campaigns) != 1 or None in campaigns:
        raise ValueError('records require one explicit campaign identity')
    for record in records:
        refuse_reserve(record.get('block'))
        actual_block = 'confirmation_current' if record.get('block') == 'confirmation' else record.get('block')
        expected_block = 'confirmation_current' if block == 'confirmation' else block
        if actual_block != expected_block:
            raise ValueError('mixed block input forbidden')
        attempt = record['attempt_id']
        if attempt in seen:
            raise ValueError('duplicate attempt identity')
        seen.add(attempt)
        required = ('query_success', 'correctness_success', 'trace_complete', 'archive_complete', 'benchmark_eligible')
        if str(record.get('cohort', '')).upper() != 'RETAINED' or any(record.get(k) is not True for k in required):
            excluded.append({'attempt_id': attempt, 'reason': 'NOT_QUALIFIED_RETAINED',
                             'flags': {k: record.get(k) for k in required}})
            continue
        if expected_block in ('discovery','auxiliary') and not qualified_plan_parity(record):
            excluded.append({'attempt_id':attempt,'reason':'UNQUALIFIED_PREINVOKE_PLAN_OR_FEATURE_PARITY'})
            continue
        groups[record['cell_id']].append(record)
    for key in ('build','config','data'):
        identities = {(r.get('identities') or r.get('expected_identities') or {}).get(key) for group in groups.values() for r in group}
        if len(identities)>1:
            raise ValueError('mixed qualified '+key+' identities')
    rows = []
    for cell_id, group in sorted(groups.items()):
        if len(group) != repetitions:
            excluded.append({'cell_id': cell_id, 'reason': 'INCOMPLETE_OR_EXCESS_REPETITIONS', 'count': len(group)})
            continue
        first = group[0]
        snapshot = first.get('feature_snapshots', {}).get('preinvoke', first.get('features'))
        features = values(snapshot)
        if any(values(r.get('feature_snapshots', {}).get('preinvoke', r.get('features'))) != features for r in group):
            raise ValueError('static preinvoke features changed within cell')
        spec = first.get('spec', first.get('configuration', {}))
        identity = first.get('identities', first.get('expected_identities', {}))
        if any(r.get('spec',r.get('configuration',{})) != spec or r.get('identities',r.get('expected_identities',{})) != identity for r in group):
            raise ValueError('configuration or source identity changed within cell')
        row = dict(cell_id=cell_id, query=spec.get('query', first.get('query')),
                   scale_factor=spec.get('scale_factor', first.get('scale_factor')),
                   memory_mb=spec.get('memory_mb', features.get('memory_mb')),
                   target_partitions=spec.get('target_partitions', features.get('target_partitions')),
                   features=features, feature_sha256=digest(features), attempt_ids=[r['attempt_id'] for r in group],
                   outer_stage_names=first.get('model_outer_stage_names') if target_boundary(first) != 'LEGACY_PREFIX_TIMING' else first.get('outer_stage_names'),
                   target_boundary=target_boundary(first), nodes=[],
                   identities=identity)
        if any(target_boundary(r) != row['target_boundary'] for r in group):
            raise ValueError('mixed prefix/full-application target boundaries')
        if any((r.get('model_outer_stage_names') if target_boundary(r) != 'LEGACY_PREFIX_TIMING' else r.get('outer_stage_names')) != row['outer_stage_names'] for r in group):
            raise ValueError('outer-stage catalog changed within a cell')
        targets = [training_stage_map(r) if operator_only else canonical_targets(r) for r in group]
        if operator_only and any(isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) or v < 0 for t in targets for v in t.values()):
            raise ValueError('invalid measured auxiliary timing; missing is not zero')
        if any(set(t) != set(targets[0]) for t in targets):
            raise ValueError('stage availability changed within cell')
        row['targets'] = {k: float(np.mean([t[k] for t in targets])) for k in targets[0]}
        # Preserve validated node observations only if identity and preinvoke
        # features agree across repetitions. C checks their availability later.
        by_node = defaultdict(list)
        for r in group:
            for node in r.get('nodes', []):
                by_node[str(node['node_id'])].append(node)
        for node_id, nodes in sorted(by_node.items()):
            if len(nodes) != repetitions:
                continue
            node = copy.deepcopy(nodes[0])
            if any(n.get('static_features') != node.get('static_features') or n.get('family') != node.get('family') for n in nodes):
                raise ValueError('operator static identity changed within cell')
            measured = [n for n in nodes if n.get('model_supported') is not False
                        and n.get('target_status') == 'VALIDATED'
                        and isinstance(n.get('targets_ns',{}).get('operator_work_ns'),(int,float))
                        and not isinstance(n['targets_ns']['operator_work_ns'],bool)
                        and math.isfinite(n['targets_ns']['operator_work_ns'])
                        and n['targets_ns']['operator_work_ns'] > 0]
            node['target_repetition_coverage'] = {'expected':repetitions,'measured':len(measured),
                                                'unavailable':repetitions-len(measured)}
            if len(measured) == repetitions:
                node['targets_ns']['operator_work_ns'] = float(np.mean([n['targets_ns']['operator_work_ns'] for n in measured]))
            else:
                node.update(targets_ns={},model_supported=False,
                            target_status='INCOMPLETE_NATIVE_TARGET_REPETITIONS_RETAINED')
            row['nodes'].append(node)
        if any(row[k] is None for k in ('query', 'scale_factor', 'memory_mb', 'target_partitions')):
            raise ValueError('missing workload dimensions')
        rows.append(row)
    if not rows:
        raise ValueError('no complete qualified cells')
    return rows, excluded

def auxiliary_cells(records, mapping=None):
    """Only supported operator targets supplement C, with a separate sink scope."""
    selected, excluded = [], []
    for record in records:
        refuse_reserve(record.get('block'))
        if not str(record.get('spec',{}).get('query',record.get('query',record.get('cell_id','')))).startswith('T'):
            excluded.append({'attempt_id':record.get('attempt_id'),'reason':'OUTPUT_FIXTURE_NOT_OPERATOR_TRAINING'})
            continue
        if mapping:
            try:
                record = enrich_operator_records([record],mapping)[0]
            except Unavailable as error:
                excluded.append({'attempt_id':record.get('attempt_id'),'reason':str(error)})
                continue
        selected.append(record)
    if not selected:
        return [],excluded
    try:
        rows, rejected=cell_means(selected,block='auxiliary',repetitions=3,operator_only=True)
    except ValueError as error:
        if str(error) != 'no complete qualified cells':
            raise
        return [],excluded+[{'reason':'NO_COMPLETE_QUALIFIED_AUXILIARY_CELLS'}]
    excluded.extend(rejected)
    eligible=[]
    for row in rows:
        try:
            operator_rows([row])
        except Unavailable as error:
            excluded.append({'cell_id':row['cell_id'],'reason':str(error)})
            continue
        row['auxiliary_wall_target_semantics']='query_stream_with_sink_ns preserved separately; never a query_collect_ns target'
        eligible.append(row)
    return eligible,excluded

def folds(rows, count=5):
    ids = sorted({r['cell_id'] for r in rows}, key=lambda c: digest(c.encode()))
    if len(ids) < count:
        raise Unavailable(f'need at least {count} distinct cells for grouped fitting')
    assignments = {cell: i % count for i, cell in enumerate(ids)}
    return [([r for r in rows if assignments[r['cell_id']] != i],
             [r for r in rows if assignments[r['cell_id']] == i]) for i in range(count)]

def transform(features, names):
    result = []
    for name in names:
        if name not in features:
            raise Unavailable('missing static feature: ' + name)
        value = float(features[name])
        if not math.isfinite(value):
            raise ValueError('nonfinite static feature')
        if name.endswith(('bytes', 'rows', '_work_ns')):
            if value < 0:
                raise ValueError('negative log feature')
            value = math.log1p(value)
        result.append(value)
    return result

def ridge_fit(rows, names, target, alpha, sample_weights=None):
    """Fit ridge with optional training-row weights, including weighted scaling."""
    x = np.array([transform(r['features'], names) for r in rows], dtype=float)
    y = np.array([r['targets'][target] for r in rows], dtype=float)
    if not np.isfinite(y).all() or np.any(y < 0):
        raise ValueError('invalid target')
    if sample_weights is None:
        weights = np.ones(len(rows), dtype=float)
    else:
        weights = np.asarray(sample_weights, dtype=float)
        if weights.ndim != 1 or weights.shape != (len(rows),):
            raise ValueError('sample weights must be a one-dimensional value per training row')
        if not np.isfinite(weights).all() or np.any(weights <= 0):
            raise ValueError('sample weights must be finite and strictly positive')
    total_weight = float(weights.sum())
    if not math.isfinite(total_weight) or total_weight <= 0:
        raise ValueError('sample weights must have positive finite total weight')
    mean = np.sum(x * weights[:, None], axis=0) / total_weight
    variance = np.sum(((x - mean) ** 2) * weights[:, None], axis=0) / total_weight
    std = np.sqrt(variance)
    std[std == 0] = 1
    z, log_y = (x-mean)/std, np.log1p(y)
    intercept = float(np.dot(weights, log_y) / total_weight)
    root_weights = np.sqrt(weights)
    weighted_z = z * root_weights[:, None]
    weighted_residual = (log_y-intercept) * root_weights
    coefficients = np.linalg.solve(weighted_z.T@weighted_z+alpha*np.eye(x.shape[1]),
                                   weighted_z.T@weighted_residual)
    return dict(features=list(names), target=target, alpha=alpha, mean=mean.tolist(), std=std.tolist(),
                coefficients=coefficients.tolist(), intercept=intercept, target_transform='log1p_ns',
                feature_transform='log1p bytes/rows/predicted work; identity otherwise',
                sample_weighting='weighted_ridge' if sample_weights is not None else 'uniform_rows',
                training_cell_ids=sorted({r['cell_id'] for r in rows}))

def ridge_predict(model, features):
    z = (np.array(transform(features, model['features']))-model['mean'])/model['std']
    y = model['intercept']+float(z@np.array(model['coefficients']))
    return max(0., math.expm1(min(700., max(-20., y))))

def operator_rows(rows):
    result = []
    cell_ids = [row.get('cell_id') for row in rows]
    if (any(not isinstance(cell_id, str) or not cell_id for cell_id in cell_ids)
            or len(cell_ids) != len(set(cell_ids))):
        raise ValueError('operator fitting requires one aggregate row per uniquely identified cell')
    for row in rows:
        if not row['nodes']:
            raise Unavailable('C needs validated per-node targets and preinvoke node features')
        for node in row['nodes']:
            if node.get('model_supported') is False:
                continue
            if node.get('target_status') != 'VALIDATED' or node.get('feature_availability') not in AVAILABILITY:
                raise Unavailable('operator target/feature availability is not validated')
            if 'operator_work_ns' not in node.get('targets_ns', {}):
                raise Unavailable('missing declared operator work target')
            features = dict(node['static_features'])
            transform(features, NODE_FEATURES)
            result.append(dict(cell_id=row['cell_id'], family=node['family'], features=features,
                               targets=node['targets_ns']))
    if not result:
        raise Unavailable('no validated supported operators')
    # Preserve every observed physical node. Its individual weight is assigned
    # from the count of nodes in its cell (pooled) or cell/family (family fit).
    return result

def cell_balanced_weights(rows, family_balanced=False):
    """Give each cell total weight 1 across pooled rows or rows of one family."""
    if not rows:
        raise ValueError('cannot weight an empty training set')
    counts = defaultdict(int)
    for row in rows:
        cell_id = row.get('cell_id')
        if not isinstance(cell_id, str) or not cell_id:
            raise ValueError('cell-balanced rows require a nonempty cell_id')
        group = (cell_id, row.get('family')) if family_balanced else cell_id
        counts[group] += 1
    return np.asarray([1.0 / counts[(row['cell_id'], row.get('family')) if family_balanced else row['cell_id']]
                       for row in rows], dtype=float)

def fit_operators(rows, alpha):
    nodes = operator_rows(rows)
    model = {'pooled': ridge_fit(nodes, NODE_FEATURES, 'operator_work_ns', alpha,
                                 sample_weights=cell_balanced_weights(nodes)), 'families': {},
             'supported_operator_names':sorted({n['name'] for r in rows for n in r['nodes'] if n.get('model_supported') is not False})}
    for family in sorted({n['family'] for n in nodes}):
        subset = [n for n in nodes if n['family'] == family]
        if len({n['cell_id'] for n in subset}) >= 5:
            # Normalize independently per family: each cell represented in a
            # family fit contributes total weight 1, regardless of its node count.
            model['families'][family] = ridge_fit(subset, NODE_FEATURES, 'operator_work_ns', alpha,
                                                  sample_weights=cell_balanced_weights(subset, family_balanced=True))
    return model

def filter_auxiliary(auxiliary, held, dimension=None):
    """Conservative exclusion propagates through every nested fold."""
    if not auxiliary:
        return []
    if dimension == 'query':
        held_queries = {r['query'] for r in held}
        return [r for r in auxiliary if r.get('related_query_ids') is not None and not held_queries.intersection(r['related_query_ids'])]
    if dimension:
        held_values = {r[dimension] for r in held}
        return [r for r in auxiliary if r[dimension] not in held_values]
    tuples = {(r['scale_factor'],r['memory_mb'],r['target_partitions']) for r in held}
    return [r for r in auxiliary if (r['scale_factor'],r['memory_mb'],r['target_partitions']) not in tuples]

def operator_summary(model, row):
    predictions = []
    missing = 0
    family_counts = {family:0 for family in FAMILIES}
    # Never read realized targets during prediction.
    for node in row['nodes']:
        family_counts[node['family'] if node['family'] in FAMILIES else 'other'] += 1
        if node['name'] not in model['supported_operator_names']:
            missing += 1
            continue
        fitted = model['families'].get(node['family'], model['pooled'])
        predictions.append(ridge_predict(fitted, node_descriptors(node,row['features'])))
    if not predictions:
        raise Unavailable('no preinvoke operators')
    return dict(predicted_sum_work_ns=sum(predictions), predicted_max_work_ns=max(predictions),
                operator_count=len(row['nodes']), unsupported_operator_count=missing,
                memory_mb=row['memory_mb'], target_partitions=row['target_partitions'],
                **{family+'_operator_count':count for family,count in family_counts.items()})

def fit_candidate(rows, candidate, alpha, auxiliary=()):
    if candidate == 'A':
        specs = {'fetch_ns': FETCH, 'query_collect_ns': BASE, 'other_ns': OTHER}
    else:
        names = rows[0]['outer_stage_names']
        if not names or any(r['outer_stage_names'] != names for r in rows):
            raise Unavailable('B/C need a validated disjoint outer-stage catalog')
        for r in rows:
            if any(n not in r['targets'] for n in names) or abs(sum(r['targets'][n] for n in names)-r['targets']['handler_ns']) > max(1., r['targets']['handler_ns']*1e-9):
                raise Unavailable('declared outer stages do not tile handler boundary')
        specs = {name: BASE for name in names}
        if 'query_collect_ns' not in specs:
            raise Unavailable('query collection missing from outer catalog')
    fitted = {stage: ridge_fit(rows, features, stage, alpha) for stage, features in specs.items()}
    model = {'candidate': candidate, 'alpha': alpha, 'stages': fitted,
             'training_cell_ids': sorted(r['cell_id'] for r in rows)}
    if candidate == 'C':
        crossfit = []
        audit = []
        for train, held in folds(rows):
            safe_aux = filter_auxiliary(auxiliary, held)
            operators = fit_operators(train + safe_aux, alpha)
            for row in held:
                item = copy.deepcopy(row)
                item['features'] = operator_summary(operators, row)
                crossfit.append(item)
            audit.append({'train_cells': sorted(r['cell_id'] for r in train), 'held_cells': sorted(r['cell_id'] for r in held),
                          'auxiliary_training_cells': sorted(r['cell_id'] for r in safe_aux)})
        features = QUERY_SUMMARY_FEATURES
        model['stages']['query_collect_ns'] = ridge_fit(crossfit, features, 'query_collect_ns', alpha)
        model['operators'] = fit_operators(rows + list(auxiliary), alpha)
        model['operator_crossfit'] = audit
    return model

def predict_candidate(model, row):
    output = {}
    for name, stage in model['stages'].items():
        features = operator_summary(model['operators'], row) if model['candidate'] == 'C' and name == 'query_collect_ns' else row['features']
        output[name] = ridge_predict(stage, features)
    output['handler_ns'] = sum(output.values())
    return output

def select_alpha(rows, candidate, auxiliary=(), objective='handler_ns'):
    if objective not in ('handler_ns','query_collect_ns'):
        raise ValueError('unknown frozen selection objective')
    scores = []
    for alpha in ALPHAS:
        actual, predicted = [], []
        for train, test in folds(rows):
            fitted = fit_candidate(train, candidate, alpha, filter_auxiliary(auxiliary, test))
            actual.extend(r['targets'][objective] for r in test)
            predicted.extend(predict_candidate(fitted, r)[objective] for r in test)
        scores.append({'alpha': alpha, 'mape_percent': metrics(actual, predicted)['mape_percent']})
    chosen = min(scores, key=lambda r: (r['mape_percent'], -r['alpha']))
    fitted = fit_candidate(rows, candidate, chosen['alpha'], auxiliary)
    fitted['alpha_selection'] = scores
    fitted['selection_objective'] = objective
    return fitted

def model_complexity(model):
    count = sum(len(s['coefficients'])+1 for s in model['stages'].values())
    if 'operators' in model:
        count += len(model['operators']['pooled']['coefficients'])+1
        count += sum(len(s['coefficients'])+1 for s in model['operators']['families'].values())
    return count

def select_primary_candidate(results):
    best = min(result['mape_percent'] for result in results.values())
    eligible = [candidate for candidate,result in results.items() if result['mape_percent'] <= best+1.0]
    return min(eligible, key=lambda candidate:(results[candidate]['complexity'],candidate))

def stress_diagnostics(rows, candidate, auxiliary=()):
    output = {}
    for dimension in ('query', 'scale_factor', 'memory_mb'):
        distinct = sorted({r[dimension] for r in rows})
        if len(distinct) < 2:
            output[dimension] = {'status':'UNAVAILABLE_SINGLE_GROUP'}
            continue
        reports = []
        for value in distinct:
            train = [r for r in rows if r[dimension] != value]
            test = [r for r in rows if r[dimension] == value]
            safe_aux = filter_auxiliary(auxiliary, test, dimension)
            try:
                fitted = select_alpha(train,candidate,safe_aux)
                forecasts = [predict_candidate(fitted,r) for r in test]
                reports.append({'held_out':value,'status':'EVALUATED', 'training_cell_ids':[r['cell_id'] for r in train],
                                'auxiliary_training_cell_ids':[r['cell_id'] for r in safe_aux],
                                'report':paired_report(test,forecasts)})
            except Unavailable as error:
                reports.append({'held_out':value,'status':'UNAVAILABLE','reason':str(error)})
        output[dimension] = {'status':'DISCOVERY_STRESS_DIAGNOSTIC_NOT_CONFIRMATION','folds':reports}
    return output

def explain_prediction(model, row):
    """Expose actual frozen arithmetic for one real cell, without refitting."""
    def explain(stage, features):
        raw=[float(features[name]) for name in stage['features']]
        transformed=transform(features,stage['features'])
        standardized=(transformed-np.array(stage['mean']))/np.array(stage['std'])
        weighted=standardized*np.array(stage['coefficients'])
        score=stage['intercept']+float(standardized@np.array(stage['coefficients']))
        return {'features':[{'name':name,'raw':raw[i],'transform':'log1p' if name.endswith(('bytes','rows','_work_ns')) else 'identity',
            'transformed':float(transformed[i]),'training_mean':stage['mean'][i],'training_std':stage['std'][i],
            'standardized':float(standardized[i]),'coefficient':stage['coefficients'][i],'weighted_term':float(weighted[i])}
            for i,name in enumerate(stage['features'])],
            'intercept':stage['intercept'],'log_duration_score':score,'clipped_score':float(np.clip(score,-20,700)),
            'predicted_ns':ridge_predict(stage,features),'target_transform':'log1p_ns','inverse':'max(0,expm1(clip(score,-20,700)))'}
    stages={};operators=[]
    for name,stage in model['stages'].items():
        features=operator_summary(model['operators'],row) if model['candidate']=='C' and name=='query_collect_ns' else row['features']
        stages[name]=explain(stage,features)
    if model['candidate']=='C':
        for node in row['nodes']:
            if node['name'] not in model['operators']['supported_operator_names']:
                operators.append({'node_id':node['node_id'],'name':node['name'],'status':'UNSUPPORTED_NOT_ZERO'});continue
            fitted=model['operators']['families'].get(node['family'],model['operators']['pooled'])
            operators.append({'node_id':node['node_id'],'name':node['name'],'family':node['family'],
                'status':'PREDICTED_OVERLAPPING_WORK_NOT_WALL','arithmetic':explain(fitted,node_descriptors(node,row['features']))})
    return {'cell_id':row['cell_id'],'candidate':model['candidate'],'source_attempt_ids':row.get('attempt_ids',[]),
        'feature_sha256':row.get('feature_sha256',digest(row['features'])),'stages':stages,'operator_predictions':operators,
        'predicted_handler_ns':sum(s['predicted_ns'] for s in stages.values()),
        'observed_cell_mean_targets_ns':row.get('targets',{}),'note':'Actual fitted coefficients and a real input cell; operator work is not summed as observed wall time.'}


def freeze(rows, auxiliary=(), historical_contract=None, billing_contract=None, *, analysis_source_root, created_utc):
    candidates, results, unavailable = {}, {}, {}
    secondary_candidates,secondary_results,secondary_unavailable = {},{},{}
    for candidate in ('A', 'B', 'C'):
        try:
            actual, predicted, validation = [], [], []
            for train, test in folds(rows):
                fitted = select_alpha(train, candidate, filter_auxiliary(auxiliary, test))
                forecasts = [predict_candidate(fitted, r) for r in test]
                actual.extend(r['targets']['handler_ns'] for r in test)
                predicted.extend(p['handler_ns'] for p in forecasts)
                validation.append({'training_cells': sorted(r['cell_id'] for r in train),
                    'held_out_cells': sorted(r['cell_id'] for r in test), 'selected_alpha': fitted['alpha'],
                    'operator_crossfit': fitted.get('operator_crossfit'), 'report': paired_report(test, forecasts)})
            final = select_alpha(rows, candidate, auxiliary)
            candidates[candidate] = final
            results[candidate] = {'mape_percent': metrics(actual, predicted)['mape_percent'],
                                 'complexity': model_complexity(final), 'outer_folds': validation}
        except Unavailable as error:
            unavailable[candidate] = str(error)
        # A separate nested selection uses query error at every tuning layer;
        # it never inherits the handler-selected regularization strength.
        try:
            actual,predicted,validation=[],[],[]
            for train,test in folds(rows):
                fitted=select_alpha(train,candidate,filter_auxiliary(auxiliary,test),objective='query_collect_ns')
                forecasts=[predict_candidate(fitted,r) for r in test]
                actual.extend(r['targets']['query_collect_ns'] for r in test)
                predicted.extend(p['query_collect_ns'] for p in forecasts)
                validation.append({'training_cells':sorted(r['cell_id'] for r in train),
                    'held_out_cells':sorted(r['cell_id'] for r in test),'selected_alpha':fitted['alpha'],
                    'selection_objective':'query_collect_ns','operator_crossfit':fitted.get('operator_crossfit'),
                    'report':paired_report(test,forecasts)})
            final=select_alpha(rows,candidate,auxiliary,objective='query_collect_ns')
            secondary_candidates[candidate]=final
            secondary_results[candidate]={'query_mape_percent':metrics(actual,predicted)['mape_percent'],
                'complexity':model_complexity(final),'outer_folds':validation}
        except Unavailable as error:
            secondary_unavailable[candidate]=str(error)
    if not candidates:
        raise Unavailable('no candidate can fit available preinvoke data: ' + repr(unavailable))
    selected = select_primary_candidate(results)
    # Secondary query-stage selection is frozen separately and never replaces
    # the primary handler decision after confirmation.
    if not secondary_candidates:
        raise Unavailable('no independently query-tuned candidate available')
    secondary = min(secondary_candidates,key=lambda c:(secondary_results[c]['query_mape_percent'],secondary_results[c]['complexity'],c))
    target_boundaries = {r.get('target_boundary', 'LEGACY_PREFIX_TIMING') for r in rows}
    if len(target_boundaries) != 1:
        raise ValueError('mixed discovery target boundary contracts')
    primary_target_boundary = next(iter(target_boundaries))
    bundle = dict(schema_version=3, status='FROZEN_FROM_DISCOVERY', created_utc=created_utc,
        selected_candidate=selected, secondary_query_candidate=secondary, candidates=candidates,
        secondary_candidates=secondary_candidates,secondary_discovery_validation=secondary_results,
        secondary_unavailable_candidates=secondary_unavailable,
        discovery_validation=results, unavailable_candidates=unavailable,
        protocol={'split': 'five-fold cell-grouped outer and inner validation; C additionally crossfits operator predictions inside each training fold',
                  'alpha_grid': ALPHAS, 'selection': 'minimum complexity within 1 absolute percentage point of best MAPE, inclusive; fixed A/B/C tie order',
                  'feature_availability': 'PREINVOKE_ONLY', 'target_population': 'fully instrumented configured workload',
                  'operator_component_weighting': 'preserve all observed physical nodes; each pooled-fit node has weight 1/n_supported_nodes_in_cell and each family-fit node has weight 1/n_supported_nodes_in_cell_family; main and auxiliary cells follow the same rule',
                  'primary_objective':'handler_ns','primary_target_boundary':primary_target_boundary,
                  'raw_prefix_compatibility':'stages_ns.handler_ns is retained unchanged; model_stages_ns.handler_ns is the direct complete application future when the full contract is selected',
                  'secondary_objective':'query_collect_ns; independently nested alpha search and operator crossfit',
                  'reserve': 'REFUSED', 'historical_confirmation': 'NEVER_TRAIN'},
        discovery_cell_ids=sorted(r['cell_id'] for r in rows),
        discovery_sha256=digest(rows), auxiliary_sha256=digest(auxiliary),
        auxiliary_cell_ids=sorted(r['cell_id'] for r in auxiliary))
    bundle['historical_v2_reference']=historical_contract
    bundle['billing_contract']=billing_contract
    bundle['worked_discovery_prediction']=explain_prediction(candidates[selected],min(rows,key=lambda r:r['cell_id']))
    module_root=Path(analysis_source_root).resolve()
    bundle['implementation']={'python':sys.version,'numpy':np.__version__,
        'source_sha256':{str(p.relative_to(module_root)):digest(p.read_bytes()) for p in
            (module_root/'python/application_timing.py',module_root/'python/models.py',module_root/'python/reporting.py',module_root/'python/workloads.py',module_root/'python/historical_transfer.py',module_root/'python/historical_v2_inference.py',module_root/'config/model-protocol.json')}}
    bundle['selected_candidate_stress_diagnostics'] = stress_diagnostics(rows,selected,auxiliary)
    bundle['model_sha256'] = digest(bundle)
    return bundle

def validate_bundle(bundle):
    if not isinstance(bundle, dict) or bundle.get('schema_version') != 3:
        raise ValueError('unsupported model bundle schema')
    if bundle.get('status') != 'FROZEN_FROM_DISCOVERY':
        raise ValueError('model not frozen')
    copy_bundle = {k: v for k, v in bundle.items() if k != 'model_sha256'}
    if digest(copy_bundle) != bundle.get('model_sha256'):
        raise ValueError('model manifest checksum mismatch')
    candidates = bundle.get('candidates')
    secondary = bundle.get('secondary_candidates')
    if not isinstance(candidates, dict) or not candidates or not isinstance(secondary, dict) or not secondary:
        raise ValueError('frozen model candidates are missing')
    selected = bundle.get('selected_candidate')
    secondary_selected = bundle.get('secondary_query_candidate')
    if selected not in ('A', 'B', 'C') or selected not in candidates:
        raise ValueError('invalid selected model candidate')
    if secondary_selected not in ('A', 'B', 'C') or secondary_selected not in secondary:
        raise ValueError('invalid secondary model candidate')
    if set(candidates) - {'A', 'B', 'C'} or set(secondary) - {'A', 'B', 'C'}:
        raise ValueError('unknown model candidate')

    def check_model(candidate, model, objective):
        if not isinstance(model, dict) or model.get('candidate') != candidate:
            raise ValueError('candidate model identity mismatch')
        stages = model.get('stages')
        if not isinstance(stages, dict) or not stages:
            raise ValueError('candidate model stages are missing')
        if candidate == 'A':
            allowed_stages = {'fetch_ns': set(FETCH), 'query_collect_ns': set(BASE), 'other_ns': set(OTHER)}
            if set(stages) != set(allowed_stages):
                raise ValueError('candidate A stage contract mismatch')
        else:
            if ('query_collect_ns' not in stages or 'handler_ns' in stages
                    or 'handler_prefix_ns' in stages or not all(_valid_stage_name(n) for n in stages)):
                raise ValueError('candidate B/C outer-stage contract mismatch')
        for name, stage in stages.items():
            if not isinstance(stage, dict) or stage.get('target') not in (name, objective):
                raise ValueError('stage target contract mismatch')
            expected_features = (set(QUERY_SUMMARY_FEATURES) if candidate == 'C' and name == 'query_collect_ns'
                                 else set(BASE if candidate != 'A' else allowed_stages[name]))
            if not _valid_ridge(stage, expected_features) or set(stage['features']) != expected_features:
                raise ValueError('stage feature contract mismatch')
        if candidate == 'C':
            operators = model.get('operators')
            if not isinstance(operators, dict) or not _valid_operator_model(operators):
                raise ValueError('operator feature contract mismatch')
        elif 'operators' in model:
            raise ValueError('unexpected operator model for candidate')
        if model.get('selection_objective') != objective:
            raise ValueError('candidate selection objective mismatch')

    for name, model in candidates.items():
        check_model(name, model, 'handler_ns')
    for name, model in secondary.items():
        check_model(name, model, 'query_collect_ns')


def _valid_stage_name(name):
    return (isinstance(name, str) and name.endswith('_ns') and name not in
            ('handler_ns', 'handler_prefix_ns')
            and name.replace('_', '').isalnum() and name[0].islower())


def _valid_ridge(model, allowed_features):
    features = model.get('features')
    if (not isinstance(features, list) or not features or not all(isinstance(name, str) for name in features)
            or len(features) != len(set(features))
            or set(features) - allowed_features):
        return False
    count = len(features)
    return (all(isinstance(model.get(key), list) and len(model[key]) == count
                for key in ('mean', 'std', 'coefficients'))
            and all(type(value) in (int, float) and math.isfinite(value)
                    for key in ('mean', 'std', 'coefficients') for value in model[key])
            and all(value > 0 for value in model['std'])
            and type(model.get('intercept')) in (int, float) and math.isfinite(model['intercept']))


def _valid_operator_model(model):
    def valid_ridge(ridge):
        return _valid_ridge(ridge, set(NODE_FEATURES)) and set(ridge['features']) == set(NODE_FEATURES)
    pooled = model.get('pooled')
    families = model.get('families')
    names = model.get('supported_operator_names')
    return (isinstance(pooled, dict) and valid_ridge(pooled)
            and isinstance(families, dict) and set(families) <= set(FAMILIES)
            and all(isinstance(value, dict) and valid_ridge(value) for value in families.values())
            and isinstance(names, list) and all(isinstance(name, str) and name for name in names)
            and len(names) == len(set(names)))

def receipt(bundle, snapshot):
    validate_bundle(bundle)
    if not isinstance(snapshot, dict):
        raise ValueError('missing original preinvoke snapshot')
    refuse_reserve(snapshot.get('block'))
    feature_snapshot = snapshot.get('feature_snapshots', {}).get('preinvoke')
    if not isinstance(feature_snapshot, dict):
        raise ValueError('prediction requires the original preinvoke feature snapshot')
    features = values(feature_snapshot)
    selected = bundle['selected_candidate']
    secondary_selected = bundle['secondary_query_candidate']
    models = (bundle['candidates'][selected], bundle['secondary_candidates'][secondary_selected])
    needs_operators = any(model['candidate'] == 'C' for model in models)
    for model in models:
        required = set()
        for stage_name, stage in model['stages'].items():
            stage_features = set(stage['features'])
            if model['candidate'] == 'C' and stage_name == 'query_collect_ns':
                stage_features -= set(QUERY_SUMMARY_FEATURES)
                # operator_summary derives these two summary fields directly from
                # the original raw workload features before fitting its ridge.
                stage_features.update(('memory_mb', 'target_partitions'))
            required.update(stage_features)
        if not required <= set(features):
            raise ValueError('preinvoke snapshot is missing frozen model features')
    nodes = feature_snapshot.get('nodes', [])
    if needs_operators:
        if not isinstance(nodes, list) or not nodes:
            raise ValueError('candidate C requires preinvoke node features')
        for node in nodes:
            static = node.get('static_features', {}) if isinstance(node, dict) else None
            static_allowlist = set(NODE_FEATURES) | {'estimated_rows', 'estimated_bytes'}
            if (not isinstance(static, dict) or set(static) - static_allowlist
                    or node.get('static_feature_availability') not in ('CATALOG', 'WORKER_PRECOLLECTION')
                    or node.get('family') not in FAMILIES or not node.get('name')):
                raise ValueError('preinvoke node feature contract mismatch')
            partition_count = node.get('partition_count', static.get('partition_count'))
            if isinstance(partition_count, bool) or not isinstance(partition_count, int) or partition_count <= 0:
                raise ValueError('preinvoke node partition count is missing')
    row = dict(features=features, nodes=nodes, memory_mb=features['memory_mb'], target_partitions=features['target_partitions'])
    result = dict(schema_version=3, record_type='PREDICTION_BEFORE_INVOKE', campaign_id=snapshot['campaign_id'],
                block=snapshot['block'], cell_id=snapshot['cell_id'], attempt_id=snapshot['attempt_id'],
                model_sha256=bundle['model_sha256'], feature_sha256=digest(features),
                predictions_ns=predict_candidate(bundle['candidates'][selected], row),
                secondary_predictions_ns=predict_candidate(bundle['secondary_candidates'][bundle['secondary_query_candidate']], row),
                primary_objective='handler_ns',secondary_objective='query_collect_ns',
                target_boundary=bundle['protocol'].get('primary_target_boundary', 'LEGACY_PREFIX_TIMING'),
                identities=snapshot.get('identities', snapshot.get('expected_identities', {})),
                issued_utc=dt.datetime.now(dt.timezone.utc).isoformat(), issued_utc_ns=time.time_ns(),
                requires_plan_parity=True)
    from historical_transfer import predict as historical_predict
    result['historical_v2_prediction']=historical_predict(bundle.get('historical_v2_reference'),features,row['nodes'],result['identities'])
    result['receipt_sha256'] = digest(result)
    return result

def evaluate(bundle, records, receipts, repetitions=10, feasibility=None):
    validate_bundle(bundle)
    try:
        rows, excluded = cell_means(records, block='confirmation_current', repetitions=repetitions)
    except ValueError as error:
        if str(error) != 'no complete qualified cells':
            raise
        return {'schema_version':3,'status':'NO_COMPLETE_QUALIFIED_CELLS','model_sha256':bundle['model_sha256'],
                'target_boundary':bundle['protocol'].get('primary_target_boundary','LEGACY_PREFIX_TIMING'),
                'coverage':coverage(records),'report':{},'resource_regret':resource_regret([],[],feasibility=feasibility),
                'formula_b_diagnostic':formula_b_diagnostic(records,repetitions),
                'historical_v2_transfer':{'status':'NOT_ASSESSED_NO_COMPLETE_QUALIFIED_CELLS'},
                'billed_lambda_cost_regret':{'status':'NOT_ASSESSED_NO_COMPLETE_QUALIFIED_CELLS'},
                'worked_confirmation_prediction':None,
                'limitation':'Failed or incomplete observations remain visible; no zero-time samples or accuracy estimate created.'}
    if any(r.get('target_boundary', 'LEGACY_PREFIX_TIMING') != bundle['protocol'].get('primary_target_boundary', 'LEGACY_PREFIX_TIMING') for r in rows):
        raise ValueError('confirmation targets differ from frozen model boundary')
    by_attempt = {}
    for item in receipts:
        refuse_reserve(item.get('block'))
        if item.get('record_type') != 'PREDICTION_BEFORE_INVOKE' or item.get('model_sha256') != bundle['model_sha256']:
            raise ValueError('receipt not from original frozen model')
        if item.get('target_boundary', 'LEGACY_PREFIX_TIMING') != bundle['protocol'].get('primary_target_boundary', 'LEGACY_PREFIX_TIMING'):
            raise ValueError('prediction receipt target boundary differs from frozen model')
        if item.get('receipt_sha256') != digest({k:v for k,v in item.items() if k != 'receipt_sha256'}):
            raise ValueError('prediction receipt checksum mismatch')
        if item['attempt_id'] in by_attempt:
            raise ValueError('duplicate prediction receipt')
        by_attempt[item['attempt_id']] = item
    predictions, secondary_predictions = [], []
    eligible = []
    for row in rows:
        attempts = [by_attempt.get(a) for a in row['attempt_ids']]
        if any(a is None or a['feature_sha256'] != row['feature_sha256'] or a['cell_id'] != row['cell_id'] for a in attempts):
            raise ValueError('missing or mismatched original prediction receipt')
        source = [r for r in records if r['attempt_id'] in row['attempt_ids']]
        for observation in source:
            original = by_attempt[observation['attempt_id']]
            if original.get('campaign_id') != observation.get('campaign_id') or original.get('block') != observation.get('block') or original.get('identities',{}) != observation.get('identities',observation.get('expected_identities',{})):
                raise ValueError('prediction campaign/block/source identity mismatch')
            if observation.get('prediction_receipt_sha256') != original['receipt_sha256'] or not isinstance(observation.get('dispatch_started_utc_ns'), int) or original['issued_utc_ns'] > observation['dispatch_started_utc_ns']:
                raise ValueError('original prediction lacks a prior-to-dispatch receipt anchor')
        if any(not qualified_plan_parity(r) for r in source):
            excluded.append({'cell_id': row['cell_id'], 'reason': 'RESOURCE_SELECTION_PLAN_PARITY_ABSTENTION'})
            continue
        if any(a['predictions_ns'] != attempts[0]['predictions_ns'] for a in attempts):
            raise ValueError('same-cell original predictions differ')
        eligible.append(row)
        predictions.append(attempts[0]['predictions_ns'])
        if any(a['secondary_predictions_ns'] != attempts[0]['secondary_predictions_ns'] for a in attempts):
            raise ValueError('same-cell secondary predictions differ')
        secondary_predictions.append(attempts[0]['secondary_predictions_ns'])
    from historical_transfer import report as historical_report
    from reporting import billed_cost_regret
    return dict(schema_version=3, status='EVALUATED_ORIGINAL_RECEIPTS' if eligible else 'NO_PARITY_QUALIFIED_CELLS',
                model_sha256=bundle['model_sha256'], target_boundary=bundle['protocol'].get('primary_target_boundary', 'LEGACY_PREFIX_TIMING'),
                report=confirmation_population_report(rows,eligible,predictions),
                secondary_query_candidate=bundle['secondary_query_candidate'],
                secondary_report=confirmation_population_report(rows,eligible,secondary_predictions),
                excluded=excluded, coverage=coverage(records),
                resource_regret=resource_regret(eligible, predictions,feasibility=feasibility),
                memory_time_proxy_regret=resource_regret(eligible,predictions,objective='memory_time_proxy',feasibility=feasibility),
                formula_b_diagnostic=formula_b_diagnostic(records,repetitions),
                historical_v2_transfer=historical_report(bundle.get('historical_v2_reference'),records,receipts,repetitions,bundle['model_sha256']),
                billed_lambda_cost_regret=billed_cost_regret(eligible,predictions,records,bundle.get('billing_contract'),feasibility),
                worked_confirmation_prediction=explain_prediction(bundle['candidates'][bundle['selected_candidate']],eligible[0]) if eligible else None,
                limitation='Confirmation repeats the measured grid; it does not prove unseen SQL or unknown feasibility.')

def write_new(path, value):
    from actions import atomic_create_json
    atomic_create_json(Path(path),value)

def validated_plan_canonicalization(snapshot):
    """Accept the pinned planner's scoped canonical form, without rewriting SQL."""
    canonical = snapshot.get('canonical_physical_plan')
    if not isinstance(canonical,str) or not canonical:
        raise ValueError('canonical physical plan absent')
    if snapshot.get('canonicalization_version') != PLAN_CANONICALIZATION:
        raise ValueError('unsupported plan canonicalization version')
    fingerprint = {'version':PLAN_CANONICALIZATION,'sha256':digest(canonical.encode())}
    if snapshot.get('plan_fingerprint') != fingerprint or snapshot.get('plan_sha256') != fingerprint['sha256']:
        raise ValueError('worker canonical plan checksum mismatch')
    return canonical,fingerprint

def assert_manifest_features(snapshot, expected, exact=False):
    """Check actual worker values before granting catalog availability."""
    actual=snapshot.get('values')
    if (not isinstance(actual,dict) or set(expected) != set(REQUIRED_INPUT_FEATURES)
        or any(actual.get(k) != v or isinstance(actual.get(k),bool) for k,v in expected.items())
        or exact and set(actual) != set(expected)):
        raise ValueError('worker precollection features differ from frozen manifest/cell')
    return actual


def plan_catalog(binary, manifest, data_root, output, catalog_output=None):
    """Run metadata-only preparation for 160 cells; never collect a SQL result."""
    from actions import run_action, subprocess_checked, digest as file_digest
    output, manifest, binary = Path(output).resolve(), Path(manifest).resolve(), Path(binary).resolve()
    campaign_root = Path(__file__).resolve().parents[1]
    entries = []
    cells = {}
    manifest_data=json.loads(manifest.read_text())
    for query,sf,memory,partitions in itertools.product(QUERIES,SCALES,MEMORIES,PARTITIONS):
        cell = f'{query}-sf{sf}-m{memory}-n{partitions}'
        destination = output/cell
        selected=[f for f in manifest_data['files'] if f['scale_factor']==sf and f['table'] in manifest_data['query_tables'][query]]
        expected={'input_bytes':sum(f['size_bytes'] for f in selected),'input_rows':sum(f['rows'] for f in selected),
                  'object_count':len(selected),'memory_mb':memory,'target_partitions':partitions}
        root = Path(data_root)/f'tpch-sf{sf}'
        argv = [str(binary),'--root',str(root),'--manifest',str(manifest),'--output',str(destination),
                '--query',query,'--scale',str(sf),'--memory',str(memory),'--partitions',str(partitions),'--plan-only','--trace-off']
        def execute(directory):
            subprocess_checked(argv,campaign_root,directory)
            observation = json.loads((destination/'observation.json').read_text())
            snapshot = observation.get('feature_snapshot', observation.get('snapshot', {}))
            if observation.get('plan_only') is not True or observation.get('query_executed') is not False:
                raise ValueError('plan command collected a query or lacks provenance')
            snapshot['query_executed'] = False
            snapshot['catalog_preinvoke'] = True
            if snapshot.get('query_executed') is not False or snapshot.get('catalog_preinvoke') is not True:
                raise ValueError('plan export lacks explicit no-execution provenance')
            features = assert_manifest_features(snapshot,expected)
            transform(features, BASE)
            canonical,fingerprint = validated_plan_canonicalization(snapshot)
            snapshot.update(available_at='PREINVOKE',availability='PREINVOKE',feature_sha256=digest(features),
                canonical_physical_plan=canonical,canonical_plan_sha256=fingerprint['sha256'],
                catalog_binary_sha256=file_digest(binary),
                manifest_sha256=file_digest(manifest))
            write_new(destination/'preinvoke.json',snapshot)
            return {'artifact_paths':[destination/'pre-collection.json',destination/'preinvoke.json']}
        run_action(campaign_root,'prepare-preinvoke-plan-'+cell,argv,execute,inputs=[binary,manifest],
                   why='Capture the actual static physical plan and feature snapshot without query collection.')
        entry={'cell_id':cell,'path':str((destination/'preinvoke.json').relative_to(campaign_root)),'sha256':file_digest(destination/'preinvoke.json')}
        entries.append(entry)
        saved = json.loads((destination/'preinvoke.json').read_text())
        cells[cell] = {'features':saved['values'],'nodes':saved.get('nodes',[]),
                       'plan_sha256':saved['canonical_plan_sha256'],
                       'plan_fingerprint':{'version':saved['canonicalization_version'],'sha256':saved['canonical_plan_sha256']},
                       'identities':{'sql':saved['sql_sha256'],'data':file_digest(manifest),
                                     'catalog_binary':file_digest(binary)},'snapshot':entry}
    write_new(output/'catalog.json',{'schema_version':3,'status':'PREINVOKE_PLANS_NOT_QUERY_RESULTS',
                                   'count':len(entries),'entries':entries})
    write_new(catalog_output or campaign_root/'config/preinvoke-catalog.json',
              {'schema_version':3,'canonicalization_version':PLAN_CANONICALIZATION,'cells':cells})
    return entries

def auxiliary_plan_catalog(binary, manifest, data_root, output, catalog_output=None):
    """Prepare the frozen auxiliary plans without executing their SQL.

    The separate catalog keeps auxiliary observations usable as operator
    targets while preserving the original main-workload catalog unchanged.
    Output fixture plans are archived too, but are never operator training rows.
    """
    from actions import run_action, subprocess_checked, digest as file_digest
    campaign_root = Path(__file__).resolve().parents[1]
    output, manifest, binary = Path(output).resolve(), Path(manifest).resolve(), Path(binary).resolve()
    workload_path = campaign_root/'config/workloads.json'
    workloads = json.loads(workload_path.read_text())
    inputs = json.loads(manifest.read_text())['files']
    templates = {item['template_id']:item for item in workloads['operator_templates']}
    definitions = workloads['operator_cells'] + workloads['output_cells']
    if len(workloads['operator_cells']) != 112 or len(workloads['output_cells']) != 12:
        raise ValueError('auxiliary catalog differs from frozen approved scope')
    entries, cells = [], {}
    for definition in definitions:
        cell = definition['cell_id']
        sf = definition['scale_factor']
        root = Path(data_root)/f'tpch-sf{sf}'
        destination = output/cell
        template = templates.get(definition.get('template_id'))
        tables = template['tables'] if template else ['lineitem']
        sql_sha = template['sql_sha256'] if template else digest(definition['fixture_sql'].encode())
        selected_inputs = [item for item in inputs if item['scale_factor'] == sf and item['table'] in tables]
        if len(selected_inputs) != len(tables):
            raise ValueError('auxiliary frozen input table coverage mismatch')
        features = {'input_bytes':sum(item['size_bytes'] for item in selected_inputs),
                    'input_rows':sum(item['rows'] for item in selected_inputs),
                    'object_count':len(selected_inputs), 'memory_mb':definition['memory_mb'],
                    'target_partitions':definition['target_partitions']}
        argv = [str(binary),'--root',str(root),'--manifest',str(manifest),'--output',str(destination),
                '--auxiliary-cell-id',cell,'--scale',str(sf),'--memory',str(definition['memory_mb']),
                '--partitions',str(definition['target_partitions']),'--plan-only','--trace-off']
        def execute(directory):
            subprocess_checked(argv,campaign_root,directory)
            observation = json.loads((destination/'observation.json').read_text())
            if observation.get('query_executed') is not False or observation.get('execution_status') != 'NOT_STARTED':
                raise ValueError('auxiliary planner lacks explicit no-execution provenance')
            snapshot = observation.get('feature_snapshot') or observation.get('feature_snapshots',{}).get('postplan')
            if not snapshot or not snapshot.get('nodes'):
                raise ValueError('auxiliary plan snapshot or native nodes absent')
            if snapshot.get('sql_sha256') != sql_sha:
                raise ValueError('auxiliary planner SQL differs from frozen workload')
            if template:
                from workloads import operator_presence
                expected_presence=operator_presence(template['template_id'],snapshot['nodes'])
                if snapshot.get('operator_probe_status') != expected_presence:
                    raise ValueError('auxiliary actual operator presence report mismatch')
            assert_manifest_features(snapshot,features,exact=True)
            canonical,fingerprint = validated_plan_canonicalization(snapshot)
            # Whole-query input metadata is known before invocation. It is not
            # an invented cardinality estimate for individual operators.
            snapshot.update(original_availability=snapshot.get('availability'),
                availability='PREINVOKE',available_at='PREINVOKE',
                feature_sha256=digest(features),query_executed=False,catalog_preinvoke=True,
                canonical_physical_plan=canonical,canonical_plan_sha256=fingerprint['sha256'],
                catalog_binary_sha256=file_digest(binary),manifest_sha256=file_digest(manifest),
                workload_catalog_sha256=file_digest(workload_path))
            write_new(destination/'preinvoke.json',snapshot)
            return {'artifact_paths':[destination/'observation.json',destination/'preinvoke.json'],
                    'cell_id':cell,'query_executed':False,'nodes':len(snapshot['nodes'])}
        receipt = run_action(campaign_root,'prepare-auxiliary-preinvoke-plan-'+cell,argv,execute,
            inputs=[binary,manifest,workload_path,Path(__file__)],
            why='Prepare the identical frozen auxiliary physical plan before invocation; do not execute SQL or collect batches.')
        entry = {'cell_id':cell,'path':str((destination/'preinvoke.json').relative_to(campaign_root)),
                 'sha256':file_digest(destination/'preinvoke.json'),'action_id':receipt['action_id']}
        entries.append(entry)
        saved = json.loads((destination/'preinvoke.json').read_text())
        cells[cell] = {'features':saved['values'],'nodes':saved['nodes'],
                       'plan_sha256':saved['canonical_plan_sha256'],'plan_fingerprint':saved['plan_fingerprint'],
                       'identities':{'sql':sql_sha,'data':file_digest(manifest),
                                     'catalog_binary':file_digest(binary),'workloads':file_digest(workload_path)},
                       'snapshot':entry}
        print(json.dumps({'status':'AUXILIARY_PREINVOKE_PLAN_PREPARED','cell_id':cell,'query_executed':False}),flush=True)
    write_new(output/'catalog.json',{'schema_version':3,'status':'AUXILIARY_PREINVOKE_PLANS_NOT_QUERY_RESULTS',
                                   'count':len(entries),'entries':entries})
    write_new(catalog_output or campaign_root/'config/auxiliary-preinvoke-catalog.json',
              {'schema_version':3,'canonicalization_version':PLAN_CANONICALIZATION,'cells':cells})
    return entries

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['freeze', 'predict', 'evaluate', 'plan-catalog','auxiliary-plan-catalog','validate-operator-mapping','enrich'])
    parser.add_argument('--input', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--model', type=Path)
    parser.add_argument('--receipts', type=Path)
    parser.add_argument('--repetitions', type=int, default=10)
    parser.add_argument('--aux-input', type=Path)
    parser.add_argument('--binary', type=Path)
    parser.add_argument('--manifest', type=Path)
    parser.add_argument('--data-root', type=Path, default=Path('/Users/harshkashyap/data'))
    parser.add_argument('--catalog-output', type=Path)
    parser.add_argument('--mapping', type=Path)
    parser.add_argument('--source-file',type=Path,nargs='+')
    parser.add_argument('--cells',type=Path)
    args = parser.parse_args()
    if args.command in ('plan-catalog','auxiliary-plan-catalog'):
        if not args.binary or not args.manifest:
            parser.error('plan-catalog requires binary and manifest')
        prepare_catalog = auxiliary_plan_catalog if args.command == 'auxiliary-plan-catalog' else plan_catalog
        prepare_catalog(args.binary,args.manifest,args.data_root,args.output,args.catalog_output)
        return
    if not args.input:
        parser.error('input required')
    records = read_records(args.input)
    if args.command == 'validate-operator-mapping':
        from actions import digest as file_digest
        if not args.source_file:
            parser.error('mapping validation requires pinned native source-file paths')
        result = validate_operator_mapping(records,[{'path':str(p.resolve()),'sha256':file_digest(p)} for p in args.source_file])
        write_new(args.output,result)
        print(json.dumps({'status':result['status'],'mapping_sha256':result['mapping_sha256']}))
        return
    if args.mapping:
        records = enrich_operator_records(records,json.loads(args.mapping.read_text()))
    if args.command == 'enrich':
        if not args.mapping:
            parser.error('enrich requires mapping validation')
        args.output.parent.mkdir(parents=True,exist_ok=True)
        with args.output.open('x') as handle:
            for record in records:
                handle.write(json.dumps(record,sort_keys=True,allow_nan=False)+'\n')
        return
    if args.command == 'freeze':
        rows, excluded = cell_means(records, repetitions=args.repetitions)
        auxiliary_records = read_records(args.aux_input) if args.aux_input else []
        auxiliary,excluded_auxiliary = auxiliary_cells(auxiliary_records,json.loads(args.mapping.read_text()) if args.mapping else None)
        from historical_transfer import load_contract
        from reporting import load_billing_contract
        root=Path(__file__).resolve().parents[1]
        expected_boundary = json.loads((root/'config/campaign.json').read_text()).get('application_timing_contract')
        if expected_boundary and any(r.get('target_boundary') != expected_boundary for r in rows):
            raise ValueError('current campaign requires measured complete application-future targets')
        result = freeze(rows, auxiliary, load_contract(root),load_billing_contract(root))
        result['excluded_auxiliary_records'] = excluded_auxiliary
        result['excluded_input_records'] = excluded
        result['model_sha256'] = digest({k: v for k, v in result.items() if k != 'model_sha256'})
        write_new(args.output, result)
    else:
        if not args.model:
            parser.error('model required')
        bundle = json.loads(args.model.read_text())
        if args.command == 'predict':
            from actions import atomic_create
            result = [receipt(bundle, r) for r in records]
            atomic_create(args.output,b''.join((json.dumps(item,sort_keys=True,allow_nan=False)+'\n').encode() for item in result))
        else:
            if not args.receipts:
                parser.error('receipts required')
            receipt_rows = [json.loads(line) for line in args.receipts.read_text().splitlines() if line.strip()]
            sidecar = args.cells or args.input.with_suffix('.cells.json')
            feasibility = None
            if sidecar.exists():
                refuse_reserve(sidecar)
                cell_states=json.loads(sidecar.read_text())
                refuse_reserve(cell_states.get('block'))
                if cell_states.get('block') not in ('confirmation','confirmation_current') or any(r.get('source_sha256') != cell_states.get('source_sha256') for r in records):
                    raise ValueError('feasibility sidecar/source ledger mismatch')
                feasibility=cell_states['cells']
            result = evaluate(bundle, records, receipt_rows, args.repetitions,feasibility)
            write_new(args.output, result)
    print(json.dumps({'status': 'WRITTEN', 'command': args.command, 'path': str(args.output)}))

if __name__ == '__main__':
    main()
