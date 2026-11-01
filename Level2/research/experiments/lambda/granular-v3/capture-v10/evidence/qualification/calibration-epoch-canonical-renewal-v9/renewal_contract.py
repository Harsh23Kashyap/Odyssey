"""Finite root-reviewed epoch subject and effective-delta contract, no issuer."""
import hashlib
import importlib
import json
import sys
from pathlib import Path

REQUIRED_MODULES = {'campaign', 'controller', 'archive_auditor_session', 'archive',
                    'deployment_generation', 'platform_logs', 'calibration_epoch_admission',
                    'calibration_epoch_platform','calibration_epoch_runtime','calibration_epoch_reference_map'}
REQUIRED_SUBJECTS = {'python/archive.py', 'python/campaign.py', 'python/controller.py',
    'python/platform_logs.py', 'python/archive_auditor_session.py',
    'python/calibration_epoch_admission.py', 'python/calibration_epoch_platform.py',
    'python/calibration_epoch_binding.json', 'python/calibration_epoch_auditor_contract.json',
    'python/calibration_epoch_auditor_review.json','python/calibration_epoch_runtime.py',
    'python/calibration_epoch_reference_map.py','python/calibration_epoch_runtime_binding.json'}


def need(ok, code):
    if not ok:
        raise ValueError(code)


def regular(root, relative):
    root = Path(root).resolve()
    path = Path(relative)
    need(not path.is_absolute() and '..' not in path.parts and bool(path.parts), 'EPOCH_UNSAFE_PATH')
    need(not any('reserve' in p.lower() or 'confirmation' in p.lower() for p in path.parts), 'EPOCH_PROTECTED_PATH')
    current = root
    for part in path.parts:
        current /= part
        need(not current.is_symlink(), 'EPOCH_SOURCE_SYMLINK')
    need(current.is_file(), 'EPOCH_FILE_MISSING')
    return current


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def bound(root, reference):
    path = regular(root, reference['path'])
    need(type(reference.get('bytes')) is int and path.stat().st_size == reference['bytes']
         and sha(path) == reference.get('sha256'), 'EPOCH_REFERENCE_CHANGED')
    return path


def verify_plan(root, plan, *, require_promoted):
    need(plan.get('schema_version') == 1
         and plan.get('status') == 'ROOT_REVIEWED_EPOCH_CANONICAL_RENEWAL_PLAN', 'EPOCH_PLAN_SCOPE')
    tools=plan.get('tool_refs',{})
    need(set(tools)=={'prepare_epoch_renewal.py','issue_epoch_qualification.py','renewal_contract.py'}, 'EPOCH_TOOL_SET')
    for name, reference in tools.items():
        need(Path(reference['path']).name==name, 'EPOCH_TOOL_REFERENCE_NAME')
        bound(root,reference)
    rows = plan.get('source_files')
    need(isinstance(rows, list) and rows, 'EPOCH_SOURCE_SUBJECTS_MISSING')
    paths = [row['active_path'] for row in rows]
    need(len(paths) == len(set(paths)) and set(paths) == set(plan['exact_subject_paths'])
         and REQUIRED_SUBJECTS <= set(paths), 'EPOCH_EXACT_SUBJECT_SET')
    for row in rows:
        verify_subject_namespace(root, plan, row)
        candidate = bound(root, {'path': row['candidate_path'], 'bytes': row['candidate_bytes'],
                                 'sha256': row['candidate_sha256']})
        if require_promoted:
            active = regular(root, row['active_path'])
            need(active.stat().st_size == candidate.stat().st_size and sha(active) == sha(candidate),
                 'EPOCH_PROMOTED_SUBJECT_CHANGED')
    actions = plan.get('installation_actions')
    need(isinstance(actions, list) and bool(actions), 'EPOCH_INSTALLATION_EVIDENCE_MISSING')
    for reference in actions:
        value = json.loads(bound(root, reference).read_bytes())
        verify_installation(root, reference)
        need(value.get('schema_version') == 3 and value.get('status') == 'SUCCEEDED'
             and value.get('exit_code') == 0, 'EPOCH_INSTALLATION_NOT_SUCCESSFUL')
    modules = plan.get('active_module_sha256', {})
    need(REQUIRED_MODULES <= set(modules), 'EPOCH_MODULE_SET_INCOMPLETE')
    for name, expected in modules.items():
        need(name.isidentifier() and len(expected) == 64, 'EPOCH_MODULE_IDENTITY_INVALID')
        need(sha(regular(root, 'python/' + name + '.py')) == expected, 'EPOCH_MODULE_CHANGED')
    need(isinstance(plan.get('expected_effective_delta_sha256'), str)
         and len(plan['expected_effective_delta_sha256']) == 64, 'EPOCH_DELTA_PIN_MISSING')
    need(type(plan.get('expected_effective_delta_count')) is int
         and plan['expected_effective_delta_count'] > 0, 'EPOCH_DELTA_COUNT_MISSING')
    return plan


def load_active_modules(root, plan):
    root = Path(root).resolve()
    sys.path.insert(0, str(root / 'python'))
    result = {}
    for name, expected in plan['active_module_sha256'].items():
        path = regular(root, 'python/' + name + '.py')
        need(sha(path) == expected, 'EPOCH_ACTIVE_MODULE_CHANGED')
        module = importlib.import_module(name)
        need(Path(module.__file__).resolve() == path.resolve() and sha(path) == expected,
             'EPOCH_ACTIVE_MODULE_ORIGIN_CHANGED')
        result[name] = {'path': str(path.relative_to(root)), 'sha256': expected}
    return result


def verify_effective_delta(root, plan, compatibility):
    delta = compatibility.get('effective_controller_only_changed_paths')
    need(isinstance(delta, list) and delta == sorted(set(delta)), 'EPOCH_EFFECTIVE_DELTA_INVALID')
    raw = (json.dumps(delta, sort_keys=True, separators=(',', ':')) + '\n').encode()
    need(len(delta) == plan['expected_effective_delta_count']
         and hashlib.sha256(raw).hexdigest() == plan['expected_effective_delta_sha256'],
         'EPOCH_EFFECTIVE_DELTA_CHANGED')
    # The original receipt's declared legacy delta is not relabeled as this approval.
    metadata = compatibility.get('calibration_epoch_source_contract')
    need(isinstance(metadata, dict) and metadata.get('cloud_admission') is False,
         'EPOCH_SOURCE_CONTRACT_SCOPE')
    for key in ('contract_ref', 'review_pointer_ref', 'review_ref'):
        need(metadata.get(key) == plan['source_contract_references'][key], 'EPOCH_SOURCE_CONTRACT_BINDING')
        bound(root, metadata[key])
    return delta


PIPELINE='evidence/qualification/worker-role-timing-platform-composition-candidate-v2'
PIPELINE_INVENTORY_SHA='4fa60128897074cdaf517e55bbe3f44ae4f13e642c40722434b00c99ec41359a'

def verify_four_source_plan(root,context):
    """Validate historical context's exact proof/install vectors, not stale live gates."""
    import importlib.util
    inventory_path=regular(root,PIPELINE+'/inventory.json');need(sha(inventory_path)==PIPELINE_INVENTORY_SHA,'EXACT_SEVEN_SOURCE_PIPELINE_CHANGED')
    inventory=json.loads(inventory_path.read_bytes());tool_path=regular(root,PIPELINE+'/subjects.py')
    toolref=next(r for r in inventory['files']if r['path']==PIPELINE+'/subjects.py');bound(root,toolref)
    spec=importlib.util.spec_from_file_location('canonical_exact_four_subjects',tool_path);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    plan_path=regular(root,context['bound_plan']);need(sha(plan_path)==context['bound_plan_sha256'],'HISTORICAL_INSTALL_BOUND_PLAN_CHANGED');plan=json.loads(plan_path.read_bytes());module.resolve_composition(root,plan)
    rows=[{'target':r['target'],'before_expected':r['before_ref'],'after_candidate_ref':r['after_ref'],'operation':'REPLACE'}for r in plan['changed_source_rows']]
    rows.append({'target':'python/calibration_epoch_auditor_review.json','before_expected':plan['baseline_pointer_ref'],'after_candidate_ref':plan['genuine_pointer_ref'],'operation':'REPLACE'})
    need(len(rows)==7 and context['operations']==rows,'HISTORICAL_EXACT_SEVEN_OPERATION_JOIN')
    expected={'inventory_ref':plan['bundle_inventory_ref'],'review_ref':plan['genuine_source_review_ref'],'pointer_ref':plan['genuine_pointer_ref'],'parser_ref':plan['independent_parser_ref']}
    need(context.get('source_authority')==expected,'HISTORICAL_INSTALL_SOURCE_AUTHORITY_CHANGED')
    for name in ('install_context.py','guard.py','subjects.py','run_proof.py'):
        reference=next(r for r in inventory['files']if r['path']==PIPELINE+'/'+name);bound(root,reference)
    need(context['context_tool_ref']==next(r for r in inventory['files']if r['path']==PIPELINE+'/install_context.py'),'EXACT_SEVEN_CONTEXT_TOOL_REQUIRED')
    bound(root,context['guard_protocol_ref']);need(context['guard_protocol_ref']['path']=='evidence/qualification/prequalification-controller-repair-installation-tool-v2/protocol.py'and context['guard_protocol_ref']['sha256']=='d1ce7fdb23df83d165606cf2f111f57e09a71b75ab1b4bd88593253ec98334d4','EXACT_FULL_SOURCE_GUARD_REQUIRED')
    verify_historical_projection(root,context,plan)
    return rows

def verify_historical_projection(root,context,plan):
    descriptor=json.loads(bound(root,context['descriptor_ref']).read_bytes())
    need(descriptor.get('composition_inventory_ref')==plan['bundle_inventory_ref']and descriptor.get('staged_pointer_ref')==plan['genuine_pointer_ref'],'INSTALL_PROJECTION_DESCRIPTOR_SUBJECT_JOIN')
    terminal_path=bound(root,descriptor['action_terminal_ref']);terminal=json.loads(terminal_path.read_bytes());artifact_ref=descriptor['proof_artifact_ref'];artifact=json.loads(bound(root,artifact_ref).read_bytes())
    need(terminal.get('schema_version')==3 and terminal.get('status')=='SUCCEEDED'and terminal.get('exit_code')==0 and terminal.get('operation')=='worker-role-projected-native-equality'and artifact_ref in terminal.get('outputs',[]),'INSTALL_NATIVE_PROJECTION_ACTION_REQUIRED')
    need(artifact.get('status')=='DERIVED_PROJECTED_NATIVE_EQUALITY_NOT_INSTALLED_QUALIFICATION'and type(artifact.get('native_input_count'))is int and artifact['native_input_count']==24413 and artifact.get('native_inputs_equal')is True and artifact.get('two_fresh_passes')is True and artifact.get('bound_plan_sha256')==context['bound_plan_sha256']and artifact.get('composition_inventory_ref')==plan['bundle_inventory_ref']and artifact.get('staged_pointer_ref')==plan['genuine_pointer_ref']and artifact.get('source_review_ref')==plan['genuine_source_review_ref'],'INSTALL_EXACT_HISTORICAL_PROJECTION_ARTIFACT')
    for key in ('raw_result_ref','native_map_ref'):bound(root,artifact[key]);need(artifact[key]in terminal.get('outputs',[]),'INSTALL_PROJECTION_RAW_OUTPUT_JOIN')
    directory=terminal_path.parent
    def doc(name):return json.loads(regular(root,str((directory/name).relative_to(root))).read_bytes())
    started=doc('started.json');child=doc('native-proof-started.json');exited=doc('native-proof-exit.json');argv=terminal.get('argv')
    need(isinstance(argv,list)and len(argv)==7 and argv[1:]==['-B',str(Path(root)/PIPELINE/'validate.py'),'--bound-plan',context['bound_plan'],'--bound-plan-sha256',context['bound_plan_sha256']]and argv==started.get('argv')==child.get('argv')==exited.get('argv')and exited.get('exit_code')==0,'INSTALL_HISTORICAL_PROJECTION_COMMAND_JOIN')
    need(sha(regular(root,str((directory/'native-proof.stdout.log').relative_to(root))))==exited.get('stdout_sha256')and sha(regular(root,str((directory/'native-proof.stderr.log').relative_to(root))))==exited.get('stderr_sha256'),'INSTALL_PROJECTION_LOG_CHANGED')
    return artifact

def verify_installation(root, action_ref):
    """Join actual native recorded seven-op apply to rootreview/context/8fe terminal."""
    root=Path(root).resolve();terminal_path=bound(root,action_ref);action=json.loads(terminal_path.read_bytes());directory=terminal_path.parent
    need(action.get('schema_version')==3 and action.get('operation')=='engineering-command'and action.get('status')=='SUCCEEDED'and action.get('exit_code')==0,'EPOCH_INSTALL_ACTION_FAILED')
    def read(name):return json.loads(regular(root,str((directory/name).relative_to(root))).read_bytes())
    started=read('started.json');child=read('command-started.json');exited=read('command-exit.json');argv=action.get('argv')
    need(isinstance(argv,list)and argv==started.get('argv')==child.get('argv')==exited.get('argv')and exited.get('exit_code')==0 and started.get('schema_version')==3 and started.get('operation')==action['operation'] and started.get('action_id')==action.get('action_id')==directory.name,'EPOCH_INSTALL_COMMAND_JOIN')
    tool=PIPELINE+'/install_context.py';need(tool in argv and '--apply'in argv and '--context-ref'in argv and '--root-review-ref'in argv and '--output'not in argv,'EXACT_SEVEN_SOURCE_APPLY_REQUIRED')
    def arg(flag):need(argv.count(flag)==1 and argv.index(flag)+1<len(argv),'EPOCH_INSTALL_ARG');return argv[argv.index(flag)+1]
    cr= json.loads(regular(root,arg('--context-ref')).read_bytes());rr=json.loads(regular(root,arg('--root-review-ref')).read_bytes());context=json.loads(bound(root,cr).read_bytes());review=json.loads(bound(root,rr).read_bytes())
    need(context.get('status')=='CAPTURED_EXACT_SEVEN_SOURCE_REPAIR_CONTEXT_NOT_APPROVAL'and context.get('scientific_gates_waived')is False,'EXACT_REPAIR_CONTEXT_SCOPE')
    rows=verify_four_source_plan(root,context)
    need(review.get('status')=='ROOT_APPROVED_EXACT_SEVEN_SOURCE_REPAIR_CONTEXT'and review.get('context_ref')==cr and review.get('tool_ref')==context['context_tool_ref']and review.get('source_authority')==context['source_authority'],'EXACT_SEVEN_ROOT_REVIEW_JOIN')
    stdout=regular(root,str((directory/'command.stdout.log').relative_to(root)));stderr=regular(root,str((directory/'command.stderr.log').relative_to(root)));need(sha(stdout)==exited.get('stdout_sha256')and sha(stderr)==exited.get('stderr_sha256'),'EPOCH_INSTALL_LOG_CHANGED')
    result=json.loads(stdout.read_bytes());transaction=result.get('transaction','');path=Path(transaction);need(path.parent==Path('evidence/qualification/calibration-source-installations')and len(path.name)==32 and all(c in '0123456789abcdef'for c in path.name),'EPOCH_INSTALL_TRANSACTION_PATH')
    final=json.loads(regular(root,transaction+'/terminal.json').read_bytes());intent=json.loads(regular(root,transaction+'/intent.json').read_bytes());expected={'actual_review_ref':rr,'context_ref':cr,'source_authority':context['source_authority']}
    need(result==dict(final,transaction=transaction)and final.get('status')=='INSTALLED_SOURCE_BYTES_ONLY_NOT_GATE_ADMISSION'and final.get('operations')==7 and final.get('invariants_unchanged')is True,'EXACT_SEVEN_INSTALLED_TERMINAL')
    need(final.get('authorization')==intent.get('authorization')==expected and intent.get('operations')==rows,'EXACT_SEVEN_TRANSACTION_AUTHORITY')
    for row in rows:
        after=row['after_candidate_ref'];bound(root,after);active=regular(root,row['target']);need(sha(active)==after['sha256']and active.stat().st_size==after['bytes'],'EPOCH_INSTALL_TARGET_CHANGED')
    return {'action_ref':action_ref,'context_ref':cr,'review_ref':rr,'transaction_terminal_ref':{'path':transaction+'/terminal.json','bytes':regular(root,transaction+'/terminal.json').stat().st_size,'sha256':sha(regular(root,transaction+'/terminal.json'))}}


CATALOG_PATH='evidence/qualification/output-only-deployment-v2/source-candidates/output-digest-windowed-r1/config/output-fixture-catalog.json'
CATALOG_SHA='a80844a2f4a4978a8c16933e04c3d31cedc23f7b85e1cbb29f52539b5dcf6c62'
CONTRACT_SHA='cfe8290a23e97f2f9354affa48e0a4ec5b88e9f73283e8886771cece7b6f634c'
def verify_subject_namespace(root, plan, row):
    name=row['active_path']
    if name.startswith(('python/','tests/')):return
    need(name==CATALOG_PATH and row.get('candidate_bytes')==7577 and row.get('candidate_sha256')==CATALOG_SHA,'EPOCH_NATIVE_SUBJECT_FORBIDDEN')
    refs=plan.get('source_contract_references',{});reference=refs.get('contract_ref',{})
    need(reference.get('path')=='python/calibration_epoch_auditor_contract.json' and reference.get('sha256')==CONTRACT_SHA,'EPOCH_CATALOG_EXACT_CONTRACT_REQUIRED')
    contract=json.loads(bound(root,reference).read_bytes())
    need(contract.get('managed_source_hashes',{}).get(CATALOG_PATH)==CATALOG_SHA,'EPOCH_CATALOG_NOT_MANAGED')
    actual=regular(root,CATALOG_PATH);need(actual.stat().st_size==7577 and sha(actual)==CATALOG_SHA,'EPOCH_CATALOG_CHANGED')
