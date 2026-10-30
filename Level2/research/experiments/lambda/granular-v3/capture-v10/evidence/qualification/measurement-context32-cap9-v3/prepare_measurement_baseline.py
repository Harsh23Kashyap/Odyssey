"""Prepare fresh PENDING calibration/overhead baselines; never approves, ACKs or invokes."""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import types
import cap_policy
from cap_policy import reference,RECOVERY_REFS

HERE = Path(__file__).resolve().parent
if Path(cap_policy.__file__).resolve()!=HERE/'cap_policy.py':raise ValueError('CAP_POLICY_MODULE_ORIGIN')
PACKAGE_REL = 'evidence/qualification/measurement-context32-cap9-v3'
BLOCKS = ('calibration', 'overhead')
PACKAGE = HERE
GATES = ('prepare','references','verify-local','freeze-source','build','forecast','inputs','input-heads',
         'deploy','readiness','platform-readiness','operator-mapping','stress','platform-stress')
CONTEXT_SHA = '6225f3dd3f9066a927682b08216e500b807de5c880a4aeb44b3004e2d88b769d'
INDEX_SHA = 'efbdbc5c1556581771636be2efa5b141b51e5964ffe6e119c940007d4a7ff1bd'
BUDGET_REL = 'evidence/qualification/bounded-fault-driver-v1/budget_adapter.py'
CONTRACT_REL = 'evidence/qualification/bounded-fault-driver-v1/fault_contract.py'
BUDGET_SHA = '5b46860d7b3eae542f2c5d93b35cdc4a4cea38f81771de2d6588c704d1c2b4e1'
CONTRACT_SHA = 'df1748ed512445a432ebb27399e9f991b4d61a93047706f9a5911901d4c15706'

def need(ok, code):
    if not ok: raise RuntimeError(code)

def sha(path):
    path = Path(path)
    need(path.is_file() and not path.is_symlink(), 'BASELINE_SOURCE_MISSING_OR_SYMLINK:' + str(path))
    return hashlib.sha256(path.read_bytes()).hexdigest()

def source(root, rel):
    rel = Path(rel)
    need(not rel.is_absolute() and '..' not in rel.parts and not any('reserve' in p.lower() for p in rel.parts), 'BASELINE_PATH_SCOPE')
    path = root
    for part in rel.parts:
        path /= part
        need(not path.is_symlink(), 'BASELINE_PATH_SYMLINK')
    return path

def load(name,path):
    spec=importlib.util.spec_from_file_location(name,path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module

def unique(rows, kind):
    selected=[r for r in rows if r.get('record_type') == kind]
    result={r.get('attempt_id') or r.get('session_id'):r for r in selected}
    need(len(result)==len(selected) and all(result), 'BASELINE_DUPLICATE_LEDGER_ID')
    return result

def reserve_absent(root,config):
    roots={root.resolve(),*((root/rel).resolve() for rel in config.get('related_campaign_roots',[]))}
    for directory in roots:
        for rel in ('evidence/sealed-reserve/reserve.jsonl','evidence/raw/reserve.jsonl'):
            path=directory/rel
            need(not path.exists() and not path.is_symlink(), 'RESERVE_LEDGER_EXISTS_NO_READ')

class ControllerView:
    """Use the reviewed private no-reserve counter without changing controller."""
    def __init__(self,original,budget): self.original,self.budget=original,budget
    def __getattr__(self,name): return getattr(self.original,name)
    def shared_budget_summary(self,root,config): return self.budget(root,config)

def verify_context(root):
    root=Path(root).resolve()
    need(sha(PACKAGE/'context-index.json')==INDEX_SHA, 'REVIEWED_PACKAGE_INDEX_CHANGED')
    index=json.loads((PACKAGE/'context-index.json').read_bytes())
    for rel,ref in index['files'].items():
        need(sha(source(root,str((PACKAGE/rel).relative_to(root))))==ref['sha256'], 'REVIEWED_PACKAGE_FILE_CHANGED:'+rel)
    need(sha(source(root,BUDGET_REL))==BUDGET_SHA and sha(source(root,CONTRACT_REL))==CONTRACT_SHA, 'REVIEWED_NO_RESERVE_COUNTER_CHANGED')
    need(sha(source(root,'evidence/qualification/telemetry-allocation-x86.json'))==CONTEXT_SHA, 'V17_CANONICAL_CHANGED')
    return root

def _prepare(root, block):
    need(block in BLOCKS, 'MEASUREMENT_BLOCK_NOT_ALLOWED')
    root=verify_context(root)
    raw=json.loads(source(root,'config/campaign.json').read_bytes());reserve_absent(root,raw)
    need(not (root/'evidence/control/stop-resumed.json').exists() and not (root/'evidence/control/stop-resumed.json').is_symlink(), 'UNOWNED_ACK_PRESENT')
    sys.path.insert(0,str(root/'python'))
    import campaign,controller
    need(Path(campaign.__file__).resolve()==root/'python/campaign.py' and Path(controller.__file__).resolve()==root/'python/controller.py', 'PRODUCTION_MODULE_ORIGIN_CHANGED')
    from cap_policy import validate as validate_cap_policy,normalized,reference
    validate_cap_policy(root);cfg=normalized(campaign.configuration(root))
    # No reserve path is opened. Existing reviewed adapter returns zero only for
    # absence, otherwise stops before the normal counter reaches that path.
    sys.path.insert(0,str((root/BUDGET_REL).parent))
    budget_module=load('baseline_reviewed_no_reserve_budget',root/BUDGET_REL)
    budget=budget_module.load(controller)
    supervisor=load('baseline_v17_measurement_supervisor',PACKAGE/'measurement_supervisor.py')
    helper=load('baseline_v17_measurement_helper',PACKAGE/'measurement_adapter.py')
    owner=object.__new__(helper.SupervisedReadinessDriver)
    owner.root=root;owner.campaign=campaign;owner.controller=controller;owner.qualification_sha=CONTEXT_SHA
    owner._verify_code_pins()
    with campaign.campaign_lock(root),controller.shared_budget_lock(root,cfg):
        reserve_absent(root,cfg)
        return collect(root, block, cfg, campaign, ControllerView(controller,budget), supervisor, owner)

def prepare(root,block):
    need(block in BLOCKS,'MEASUREMENT_BLOCK_NOT_ALLOWED')
    verify_context(root)
    old=sys.path[:]
    try:
        sys.path.insert(0,str(Path(root)/'python'));import campaign,controller
        need(Path(campaign.__file__).resolve()==Path(root).resolve()/'python/campaign.py' and Path(controller.__file__).resolve()==Path(root).resolve()/'python/controller.py','PRODUCTION_MODULE_ORIGIN_CHANGED')
        from cap_policy import installed_policy
        with installed_policy(root,campaign,controller):return _prepare(root,block)
    finally:sys.path[:]=old

def collect(root, block, cfg, campaign, controller, supervisor, owner):
    """Caller holds the original locks; run actual supervisor snapshot, never apply."""
    need(block in BLOCKS and cfg['blocks'][block] == supervisor.BLOCKS[block], 'FROZEN_MEASUREMENT_DEFINITION_CHANGED')
    gates=GATES + (('calibration','platform-calibration') if block=='overhead' else ())
    for name in gates:
        campaign.require_gate(root,name)
        need(campaign.gate_is_current(root,name), 'BASELINE_GATE_NOT_CURRENT:'+name)
    summary=controller.shared_budget_summary(root,cfg)
    rows=controller.read_records(controller.ledger_path(root,block))
    analysis=controller.read_records(root/controller.ARCHIVE_AUDITOR_SESSION_LEDGER)
    counts={'global_dispatches':summary['total_dispatches'],
            'shared_block_dispatches':summary['blocks'][block]['dispatches'],
            'block_dispatches':len(unique(rows,'DISPATCH')),
            'block_terminals':len(unique(rows,'OUTCOME'))+len(unique(rows,'RESOLUTION')),
            'analysis_dispatches':len(unique(analysis,'DISPATCH')),
            'analysis_terminals':len(unique(analysis,'OUTCOME'))}
    value=json.loads((PACKAGE/(block+'.pending.json')).read_bytes())
    need(value.get('status')=='PENDING_ROOT_REVIEW' and value.get('reviewer') is None
         and value.get('block')==block and value.get('scope')==block.upper()+'_ONLY'
         and value.get('required_readiness_cells')==40
         and value.get('max_query_attempts')==value.get('max_new_sessions')==32
         and value.get('shared_block_allocation')==supervisor.ALLOCATIONS[block]
         and value.get('global_ceiling')==15584 and value.get('auditor_session_ceiling')==1536
         and value.get('main_campaign_admitted') is False and value.get('reserve_access') is False,
         'MEASUREMENT_TEMPLATE_SCOPE_CHANGED')
    value.update(source_verification_adapter=cap_policy.source_hook.reference(),cell_cap_policy=reference(),source_freeze_sha256=sha(root/'evidence/source/freeze.json'),
                 build_manifest_sha256=sha(root/'evidence/build/manifest.json'),
                 canonical_qualification_sha256=CONTEXT_SHA,
                 stop_request_sha256=sha(root/'evidence/control/stop-request.json'),
                 expected_counters=counts,status='PENDING_ROOT_REVIEW',reviewer=None)
    paths=[*RECOVERY_REFS,reference()['path'],'config/campaign.json','python/controller.py','python/archive_auditor_session.py','python/archive_auditor_binding.json',
           'evidence/source/freeze.json','evidence/build/manifest.json','evidence/qualification/telemetry-allocation-x86.json',
           'evidence/orders/readiness.json',f'evidence/orders/{block}.json',f'evidence/orders/{block}-storage-guard.json',
           'evidence/control/stop-request.json',BUDGET_REL,CONTRACT_REL]
    paths += ['evidence/gates/'+name+'.json' for name in gates]
    paths += [str(Path(__file__).resolve().relative_to(root))]
    paths += [str(p.relative_to(root)) for p in PACKAGE.iterdir() if p.is_file() and p.suffix in ('.py','.json')]
    value['required_file_pins']={rel:sha(source(root,rel)) for rel in sorted(set(paths))}
    # Constructor refuses pending approval; directly exercise only the unchanged
    # readonly snapshot, without manufacturing ROOT_REVIEWED status or an ACK.
    view=object.__new__(supervisor.MeasurementSupervisor)
    view.root=root;view.manifest=Path(__file__);view.manifest_sha=sha(Path(__file__));view.baseline=value;view.block=block;view.campaign=campaign;view.controller=controller;view.owner=owner
    checked=view.snapshot()
    value['preparation']={'status':'PENDING_MEASUREMENT_BASELINE_PREPARED_NO_ADMISSION',
                          'builder_sha256':sha(Path(__file__)), 'package_index_sha256':INDEX_SHA,
                          'attempt_allowance':0 if checked['terminal'] else checked['limit'],
                          'phase_already_terminal':checked['terminal'],
                          'required_gates':list(gates),'reserve_access':'EXISTENCE_ONLY_NO_READ',
                          'aws_calls':0,'worker_invocations':0,'ack_created':False}
    return value

def publish(root,output,value):
    root=Path(root).resolve();output=Path(output)
    output=output if output.is_absolute() else root/output
    need(output.parent.resolve()==HERE and not output.exists() and not output.is_symlink(), 'FRESH_BASELINE_OUTPUT_INSIDE_BUILDER_REQUIRED')
    need(value.get('status')=='PENDING_ROOT_REVIEW' and value.get('reviewer') is None, 'BUILDER_CANNOT_APPROVE_BASELINE')
    data=(json.dumps(value,sort_keys=True,indent=2,allow_nan=False)+'\n').encode()
    with output.open('xb') as stream:
        stream.write(data);stream.flush();__import__('os').fsync(stream.fileno())
    return {'status':'PENDING_ROOT_REVIEW','path':str(output.relative_to(root)),'sha256':sha(output),
            'block':value['block'],'expected_counters':value['expected_counters'],
            'attempt_allowance':value['preparation']['attempt_allowance'],
            'aws_calls':0,'ack_created':False,'baseline_admitted':False}

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--root',type=Path,required=True);parser.add_argument('--block',choices=BLOCKS,required=True);parser.add_argument('--output',required=True,type=Path)
    args=parser.parse_args();value=prepare(args.root,args.block);print(json.dumps(publish(args.root,args.output,value),sort_keys=True))
if __name__=='__main__':main()
