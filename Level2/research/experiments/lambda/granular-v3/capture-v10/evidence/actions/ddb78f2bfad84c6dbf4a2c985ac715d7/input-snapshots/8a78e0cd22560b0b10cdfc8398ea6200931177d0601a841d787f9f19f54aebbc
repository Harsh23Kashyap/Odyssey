"""Finalize executed scenario assertions after their producer receipts are terminal.

Partial reports are immutable and useful; only complete, current coverage is advertised.
No workload is executed and no AWS client is created by this module.
"""
from __future__ import annotations
import argparse
import json
import re
from pathlib import Path
import uuid
from actions import atomic_create_json, digest, run_action
from archive import contained
from qualification import SCENARIO_REQUIREMENTS, scenario_coverage

DIRECT = (
    'compressed_pages', 'uncompressed_pages', 'dictionary_decode', 'plain_decode',
    'predicate_decode', 'projected_column_decode', 'nullable_data', 'nonnullable_data',
    'early_limit_or_cancellation', 'multi_partition', 'join_build_probe',
    'aggregation_update_merge', 'native_metrics_on_stream_drop',
    'consecutive_invocation_isolation', 'corrupt_page')
SEMANTICS = {
    'missing_vs_zero': ('unset_timestamp_not_measured', 'native_unrecorded_time_zero_preserved',
                       'minimum_recorded_duration_preserved', 'measured_zero_count_preserved'),
    'unknown_native_metrics': ('future_count_preserved', 'future_custom_preserved')}


def ref(root, path):
    path = contained(root, path)
    if not path.is_file():
        raise ValueError('SCENARIO_EVIDENCE_FILE_MISSING:' + str(path))
    return {'path': str(path.relative_to(root)), 'sha256': digest(path)}


def production_sources(root):
    """Explicit production Rust/Cargo closure; dictionary locates patched vendor files."""
    root = Path(root).resolve()
    paths = {root/'Cargo.toml', root/'Cargo.lock'}
    for folder in ('src', 'crates'):
        paths.update(p for p in (root/folder).rglob('*') if p.is_file()
                     and 'target' not in p.relative_to(root).parts
                     and (p.suffix == '.rs' or p.name == 'Cargo.toml'))
    paths.update((root/'vendor').glob('*/Cargo.toml'))
    dictionary = root/'vendor/measurement-dictionary.json'
    if dictionary.exists():
        for row in json.loads(dictionary.read_text())['entries']:
            paths.add(contained(root, row['source_path']))
    return [ref(root, p) for p in sorted(paths)]


def load_receipt(root, path):
    path = contained(root, path)
    if path.name != 'terminal.json':
        raise ValueError('SCENARIO_REQUIRES_TERMINAL_RECEIPT')
    terminal = json.loads(path.read_text())
    if terminal.get('status') != 'SUCCEEDED' or terminal.get('exit_code') != 0 or terminal.get('sealed_receipt'):
        raise ValueError('SCENARIO_ACTION_NOT_SUCCESSFUL')
    started_path = path.with_name('started.json')
    started = json.loads(started_path.read_text())
    for key in ('action_id', 'started_utc_ns', 'operation', 'inputs', 'argv'):
        if terminal.get(key) != started.get(key):
            raise ValueError('SCENARIO_ACTION_STARTED_TERMINAL_MISMATCH:' + key)
    if terminal.get('completed_utc_ns', 0) < started['started_utc_ns']:
        raise ValueError('SCENARIO_ACTION_INVALID_TIME_ORDER')
    inputs = {}
    for item in started.get('inputs', []):
        candidate = Path(item['path'])
        if not candidate.is_absolute(): candidate = root/candidate
        if not candidate.resolve().is_relative_to(root): continue
        candidate = contained(root, candidate)
        relative = str(candidate.relative_to(root))
        # Evidence and immutable configuration are checked as inputs too. No receipt can
        # certify execution of changed sources; callers rerun tests under the new bytes.
        if not candidate.is_file() or digest(candidate) != item['sha256']:
            raise ValueError('SCENARIO_ACTION_SOURCE_CHANGED:' + relative)
        inputs[relative] = item['sha256']
    outputs = {}
    for item in terminal.get('outputs', []):
        actual = ref(root, item['path'])
        if actual['sha256'] != item['sha256']:
            raise ValueError('SCENARIO_ACTION_OUTPUT_CHANGED:' + actual['path'])
        outputs[actual['path']] = actual['sha256']
    verified = [name for name in outputs if Path(name).name=='verified-source-identity.json']
    if verified:
        if len(verified)!=1 or terminal.get('operation')!='verify-local' or terminal.get('result',{}).get('status')!='VERIFIED_LOCAL_ONLY':
            raise ValueError('SCENARIO_UNRECOGNIZED_VERIFICATION_MANIFEST')
        # campaign.verify_local writes this before tests and rejects any source/file-set
        # change after all tests. Its successful receipt binds the manifest bytes.
        manifest=json.loads(contained(root,verified[0]).read_text())
        for item in manifest['artifacts']:
            actual=ref(root,item['path'])
            if actual['sha256']!=item['sha256']:
                raise ValueError('SCENARIO_VERIFIED_SOURCE_CHANGED:'+actual['path'])
            inputs[actual['path']]=actual['sha256']
    return {'path': path, 'receipt': terminal, 'ref': ref(root,path),
            'inputs': inputs, 'outputs': outputs}


def owned_output(root, path, receipts):
    actual = ref(root, path)
    matching = [r for r in receipts if r['outputs'].get(actual['path']) == actual['sha256']]
    if not matching:
        raise ValueError('SCENARIO_OUTPUT_NOT_BOUND_BY_COMPLETED_RECEIPT:' + actual['path'])
    return max(matching, key=lambda r:r['receipt']['completed_utc_ns'])


def load_assertions(root, directories, receipts):
    result = []
    for directory in directories:
        directory = contained(root,directory)
        # Passing a parent fixture directory discovers exact assertion files beneath it.
        paths = [directory] if directory.is_file() else sorted(directory.rglob('scenario-checks.json'))
        for path in paths:
            owner = owned_output(root,path,receipts)
            assertions = json.loads(path.read_text())
            marker = path.with_name('fixture-passed.json')
            refs = [ref(root,path)]
            if marker.exists():
                marker_owner = owned_output(root,marker,receipts)
                if marker_owner['ref'] != owner['ref'] or json.loads(marker.read_text()).get('passed') is not True:
                    raise ValueError('SCENARIO_FIXTURE_NOT_PASSED_IN_SAME_ACTION')
                refs.append(ref(root,marker))
            elif not any(key in assertions for key in SEMANTICS):
                raise ValueError('SCENARIO_FIXTURE_SUCCESS_MARKER_MISSING')
            # Preserve trace/index/fixture-shape locators without interpreting a boundary
            # name as proof. The explicit assertions are the executed evidence.
            for extra in sorted(path.parent.glob('shape-*.json')):
                refs.append(ref(root,extra))
            for extra in sorted(path.parent.rglob('trace-index.json')):
                refs.append(ref(root,extra))
            result.append({'assertions':assertions,'path':path,'refs':refs,'owner':owner})
    return result


def claim(source, checks, scope):
    return {'passed':True,'checks':checks,'evidence':source['refs'],
            'action_receipt':source['owner']['ref'],'scope':scope}


def normalized_type(value):
    # Arrow schema and Rust display use different whitespace, but precision,
    # scale and representation remain exact rather than collapsed to "decimal".
    if not isinstance(value,str):raise ValueError('SCENARIO_INVALID_TYPE_NAME')
    return re.sub(r'\s+', '', value.lower())


def input_types(root):
    manifest = root/'config/dataset-manifest.json'
    value = json.loads(manifest.read_text())
    observed = set()
    for item in value['files']:
        for line in item['arrow_schema'].splitlines():
            if ': ' in line:
                raw = line.split(': ',1)[1].strip()
                if raw.endswith(' not null'):raw=raw.removesuffix(' not null')
                observed.add(normalized_type(raw))
    return observed, ref(root,manifest)


def fixture_claims(root, assertions):
    scenarios = {}
    for source in assertions:
        values = source['assertions']
        for name in DIRECT:
            if values.get(name) is True:
                checks={name:True}
                if name=='corrupt_page':
                    if not values.get('corrupt_page_returned_error') or values.get('trace_complete_on_query_error') is not True:continue
                    checks.update(returned_error_retained=True,trace_complete_on_query_error=True)
                scenarios[name]=claim(source,checks,'Executed local instrumented fixture; no deployed AWS or overhead claim.')
        if values.get('sort_spill_write_read') is True:
            if (values.get('correct_order_and_multiplicity') is True
                    and isinstance(values.get('native_spill_count'),int) and values['native_spill_count']>0
                    and isinstance(values.get('actual_sorted_rows'),int) and values['actual_sorted_rows']>0
                    and isinstance(values.get('bounded_pool_bytes'),int) and values['bounded_pool_bytes']>0):
                scenarios['sort_spill_write_read']=claim(source,{
                    'sort_spill_write_read':True,'positive_native_spill_count':True,
                    'correct_order_and_multiplicity':True,'bounded_real_sql_sort':True},
                    'Natural SQL sort forced to spill with a bounded engine pool; actual sorted output checked.')
        if all(values.get(k) is True for k in ('early_limit_or_cancellation','stream_instance_links','native_metrics_on_stream_drop')):
            scenarios['interrupted_execution']=claim(source,{
                'actual_polled_stream_cancelled':True,'stream_instance_links':True,'native_metrics_on_stream_drop':True},
                'Real local stream cancelled by dropping it after one batch. This establishes cancellation coverage, not a process kill or an AWS timeout.')
        for name,keys in SEMANTICS.items():
            if values.get(name) is True and all(values.get(k) is True for k in keys):
                scenarios[name]=claim(source,{k:True for k in keys},
                    'Executed current worker native metric serializer assertions. Unrecorded native time zero and measured count zero have separate availability.')
    # Match exact types from the frozen manifest, including decimal precision and scale.
    required,manifest_ref=input_types(root)
    covered=set();used=[]
    for source in assertions:
        values=source['assertions']
        if values.get('exact_typed_values') is True:
            covered.update(normalized_type(value) for value in values.get('primitive_input_types_tested',[]));used.append(source)
        if values.get('on_off_plan_and_result_parity') is True:
            for shape_path in source['path'].parent.glob('shape-*.json'):
                shape=json.loads(shape_path.read_text())
                if shape.get('rows',0)>0 and any('Int64' in field for field in shape.get('fields',[])):
                    covered.add('int64');used.append(source)
    if required and required.issubset(covered) and used:
        primary=used[0]
        record=claim(primary,{'exact_frozen_input_type_set_covered':True,'actual_values_and_on_off_results_checked':True},
            'Exact frozen manifest types across separately executed typed and Int64 codec fixtures; this is representation coverage, not arbitrary SQL proof.')
        refs={r['path']:r for source in used for r in source['refs']+[source['owner']['ref']]}
        refs[manifest_ref['path']]=manifest_ref
        record.update(evidence=list(refs.values()),required_types=sorted(required),observed_types=sorted(covered))
        scenarios['actual_input_types']=record
    return scenarios, {'required':sorted(required),'observed':sorted(covered),'missing':sorted(required-covered)}


def add_fault_claims(root, scenarios, receipts):
    """Only admit the completed bounded fault block and its current platform gate."""
    from campaign import require_gate
    from controller import cells, read_records, ledger_path, validate_fault_outcome
    config=json.loads((root/'config/campaign.json').read_text())
    gate=require_gate(root,'faults');require_gate(root,'platform-faults')
    owner=load_receipt(root,gate['receipt_path'])
    path=ledger_path(root,'faults');records=read_records(path)
    expected={cell['cell_id']:cell for cell in cells(config,'faults')}
    dispatches={r['attempt_id']:r for r in records if r.get('record_type')=='DISPATCH'}
    outcomes={}
    for row in records:
        if row.get('record_type')!='OUTCOME':continue
        cell=expected.get(row['cell_id'])
        if cell is None or row['attempt_id'] not in dispatches:raise ValueError('SCENARIO_FAULT_UNEXPECTED_ATTEMPT')
        if row['cell_id'] in outcomes:raise ValueError('SCENARIO_FAULT_DUPLICATE_OUTCOME')
        check=validate_fault_outcome(cell['fault_case'],row.get('observation',{}))
        if check.get('passed') is not True or row.get('fault_validation',{}).get('passed') is not True:
            raise ValueError('SCENARIO_FAULT_DID_NOT_MATCH_EXPECTATION')
        outcomes[row['cell_id']]=row
    if outcomes.keys()!=expected.keys():raise ValueError('SCENARIO_FAULT_BLOCK_INCOMPLETE')
    ledger_ref=ref(root,path)
    if owner['outputs'].get(ledger_ref['path'])!=ledger_ref['sha256']:
        raise ValueError('SCENARIO_FAULT_LEDGER_NOT_BOUND_BY_TERMINAL')
    mapping={'checksum_failure':('checksum_mismatch','Actual injected checksum mismatch in deployed worker.'),
             'storage_pressure':('storage_guard','Actual injected storage preflight guard. This does not claim a full filesystem or natural ENOSPC.'),
             'upload_failure':('collector_sink_failure','Actual injected recorder sink failure in deployed worker, distinct from S3 outage simulation.')}
    for name,(case,scope) in mapping.items():
        matched=[cell for cell in expected.values() if cell['fault_case']==case]
        scenarios[name]={'passed':True,'checks':{'both_partition_settings_verified':True,'bounded_fault_block_complete':True,
            'natural_typed_outcome_matches_injection':True},'evidence':[ledger_ref,ref(root,root/'evidence/gates/faults.json'),
                ref(root,root/'evidence/gates/platform-faults.json')], 'action_receipt':owner['ref'],
            'scope':scope,'cell_ids':[x['cell_id'] for x in matched]}
    receipts.append(owner)


def finalize(root, receipt_paths, fixture_dirs, source_identities=None, include_faults=False, publish=True):
    root=Path(root).resolve()
    receipts=[load_receipt(root,path) for path in receipt_paths]
    if not receipts:raise ValueError('SCENARIO_RECEIPTS_REQUIRED')
    assertions=load_assertions(root,fixture_dirs,receipts)
    scenarios,types=fixture_claims(root,assertions)
    if include_faults:add_fault_claims(root,scenarios,receipts)
    identities=production_sources(root) if source_identities is None else source_identities
    if not identities:raise ValueError('SCENARIO_PRODUCTION_IDENTITIES_REQUIRED')
    current={};errors=[]
    required_paths={item['path'] for item in production_sources(root)}
    supplied_paths={str(contained(root,item['path']).relative_to(root)) for item in identities}
    errors.extend('MISSING_REQUIRED_SOURCE_IDENTITY:'+path for path in sorted(required_paths-supplied_paths))
    bound={path:sha for receipt in receipts for path,sha in receipt['inputs'].items()}
    for source in identities:
        actual=ref(root,source['path']);current[actual['path']]=actual
        if actual['sha256']!=source['sha256']:errors.append('CURRENT_SOURCE_HASH_MISMATCH:'+actual['path'])
        if bound.get(actual['path'])!=actual['sha256']:errors.append('SOURCE_NOT_BOUND_BY_SUCCESSFUL_EXECUTION:'+actual['path'])
    folder=root/'evidence/validation/scenario-runs'/uuid.uuid4().hex
    record={'schema_version':3,'source_identities':list(current.values()),'scenarios':scenarios,
            'producer_receipts':[receipt['ref'] for receipt in receipts],
            'source_binding_errors':errors,'input_type_coverage':types,
            'scope':'Local executed scenario assertions and optional completed deployed fault block. This is not full-campaign or instrumentation-overhead admission.',
            'pending':[name for name in SCENARIO_REQUIREMENTS if name not in scenarios]}
    output=folder/'scenario-evidence.json';atomic_create_json(output,record)
    coverage=scenario_coverage(root,output)
    complete=coverage['complete'] and not errors
    report={'schema_version':3,'complete':complete,'status':'COMPLETE' if complete else 'PARTIAL_PENDING_EVIDENCE',
            'coverage':coverage,'source_binding_errors':errors,'scenario_evidence':ref(root,output),
            'advertised':False}
    canonical=root/'evidence/validation/scenario-evidence.json'
    if complete and publish:
        # Never overwrite an old advertised contract. A source revision must archive
        # and retire it explicitly before publishing a replacement.
        atomic_create_json(canonical,record);report['advertised']=True
    report_path=folder/'finalization.json';atomic_create_json(report_path,report)
    return {'state':report['status'],'complete':complete,'advertised':report['advertised'],
            'pending':record['pending'],'source_binding_errors':errors,
            'scenario_evidence_path':str(output.relative_to(root)),
            'artifact_paths':[output,report_path]+([canonical] if report['advertised'] else [])}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',type=Path,default=Path(__file__).resolve().parents[1])
    parser.add_argument('--receipt',action='append',required=True)
    parser.add_argument('--fixture-dir',action='append',required=True)
    parser.add_argument('--source-identities',type=Path)
    parser.add_argument('--include-faults',action='store_true')
    parser.add_argument('--no-publish',action='store_true')
    args=parser.parse_args();root=args.root.resolve()
    source=None
    if args.source_identities:
        value=json.loads(contained(root,args.source_identities).read_text())
        source=value.get('source_identities',value.get('files',value.get('artifacts'))) if isinstance(value,dict) else value
    def operation(directory):
        return finalize(root,args.receipt,args.fixture_dir,source,args.include_faults,not args.no_publish)
    inputs=[Path(__file__),root/'python/qualification.py']+[contained(root,p) for p in args.receipt]
    if args.source_identities:inputs.append(contained(root,args.source_identities))
    result=run_action(root,'finalize-scenario-evidence',[__import__('sys').executable,*__import__('sys').argv],operation,
        inputs=inputs,why='Bind completed current-source test assertions and deployed fault outcomes to explicit scenario coverage without rerunning queries')
    print(json.dumps({'action_id':result['action_id'],**result['result']},sort_keys=True))
    return 0 if result['result']['complete'] else 2

if __name__=='__main__':raise SystemExit(main())
