"""Validate optional shared-budget amendments and engineering reallocation decisions.

Shared-budget amendments require exact hash-bound config references. The single-cell
readiness exception uses separately hash-pinned, frozen controller policy data.
Direct owner approvals and delegated engineering decisions remain distinct. The
original local cell controls and global ceiling remain authoritative. Recorded
provenance is procedural and cannot cryptographically authenticate its human author.
"""
from pathlib import Path
import json
import hashlib
import os
from actions import digest

TYPE = 'SHARED_READINESS_ALLOCATION_ONLY'
SCOPE = 'lambda-granular-v3-shared-campaigns'
CAMPAIGN = 'lambda-granular-v3-capture-r8'
ORIGINAL = {'readiness':80,'stress':32,'calibration':384,'overhead':2560,
            'auxiliary':992,'discovery':3840,'confirmation':3840,'reserve':3840,'faults':16}
FIXED = {'schema_version':1,'amendment_type':TYPE,'scope':SCOPE,'campaign_id':CAMPAIGN,
         'old_shared_readiness_ceiling':80,'new_shared_readiness_ceiling':121,
         'historical_readiness_dispatches':41,'local_readiness_cells':40,
         'local_readiness_cap':2,'maximum_new_campaign_readiness_dispatches':80,
         'global_attempt_ceiling':15584}
CONSENT_KEYS = {'owner_approved','approved_by','owner_approval_reference',
                'owner_approval_quote','approved_utc_ns','other_block_allocations'}


def shared_allocations(root, config, allocations, campaigns):
    """Resolve shared caps; retain all dispatch charges and strict local controls."""
    root=Path(root).resolve()
    baseline=dict(allocations)
    amendment=config.get('shared_budget_amendment')
    policy={'status':'ORIGINAL_ALLOCATIONS','global_ceiling_dominates':True,
            'local_cell_caps_unchanged':True,'dispatch_refunds':False,
            'allocation_sum':sum(x for x in baseline.values() if x is not None),
            'semantics':'Per-block ceilings are subordinate to the unchanged global ceiling; their aggregate is not an independent spending authorization.'}
    if config.get('campaign_id') == CONTINUATION_R10_CAMPAIGN:
        continuation=validate_phase_continuation_r10(root,config,campaigns)
        baseline['readiness']=181
        policy.update(status='OWNER_APPROVED_R10_READINESS_AMENDMENT',
            derivation=continuation['derivation'], historical_readiness_dispatches=101,
            maximum_new_campaign_readiness_dispatches=80, old_shared_readiness_ceiling=121,
            new_shared_readiness_ceiling=181, allocation_sum=sum(baseline.values()),
            new_owner_consent=True, approval=continuation['readiness_approval'],
            approval_semantics='Procedurally recorded direct owner consent; not cryptographic author authentication.')
        decision_ref=config.get('shared_allocation_engineering_decision')
        if decision_ref is not None:
            baseline,decision=_apply_r10_within_global_allocation_decision(
                root,config,baseline,campaigns,decision_ref)
            policy.update(status='ENGINEERING_DECISION_WITHIN_GLOBAL_REALLOCATION',
                engineering_decision=decision,
                # Preserve the separately recorded direct consent for the +60
                # readiness amendment. The reallocation itself has no explicit
                # numeric owner consent.
                reallocation_explicit_numeric_owner_consent=False,
                engineering_decision_authority='Delegated routine discretion from direct user instruction; no explicit numeric owner approval is asserted.',
                allocation_sum=sum(baseline.values()))
        from readiness_budget_epoch_admission import overlay_readiness_allocation
        baseline, policy = overlay_readiness_allocation(root, config, baseline, policy)
        from fresh_qualification_budget_policy import overlay_allocations
        baseline, policy = overlay_allocations(root, config, baseline, policy)
        return baseline,policy
    if config.get('campaign_id') == CONTINUATION_CAMPAIGN:
        continuation=validate_phase_continuation(root,config,campaigns)
        baseline['readiness']=121
        policy.update(status='ORIGINAL_PHASE_CONSENT_ENGINEERING_CONTINUATION',
            derivation=continuation['derivation'], historical_readiness_dispatches=60,
            maximum_new_campaign_readiness_dispatches=61, old_shared_readiness_ceiling=80,
            new_shared_readiness_ceiling=121, allocation_sum=sum(baseline.values()),
            new_owner_consent=False)
        return baseline,policy
    if amendment is None:
        return baseline,policy
    if not isinstance(amendment,dict) or set(amendment)!={'approval_path','approval_sha256'}:
        raise ValueError('INVALID_SHARED_BUDGET_AMENDMENT_REFERENCE')
    relative=Path(amendment['approval_path'])
    if relative.is_absolute() or relative.suffix!='.json' or '..' in relative.parts:
        raise ValueError('BUDGET_APPROVAL_PATH_OUTSIDE_APPROVAL_DIRECTORY')
    allowed=root/'evidence/receipts/approvals'
    path=root/relative
    if (not path.is_file() or path.is_symlink() or not path.resolve().is_relative_to(allowed)
            or any(p.is_symlink() for p in path.parents if p!=root and p.is_relative_to(root))):
        raise ValueError('BUDGET_APPROVAL_MISSING_OR_OUTSIDE_APPROVAL_DIRECTORY')
    sha=digest(path)
    if sha!=amendment['approval_sha256']:
        raise ValueError('BUDGET_APPROVAL_HASH_MISMATCH')
    approval=json.loads(path.read_text())
    if not isinstance(approval,dict) or set(approval)!=set(FIXED)|CONSENT_KEYS:
        raise ValueError('BUDGET_APPROVAL_FIELDS_INVALID')
    if any(type(approval[k]) is not type(v) or approval[k]!=v for k,v in FIXED.items()):
        raise ValueError('BUDGET_APPROVAL_SCOPE_OR_CEILING_INVALID')
    if (approval['owner_approved'] is not True or approval['approved_by']!='PROJECT_OWNER'
            or type(approval['approved_utc_ns']) is not int or approval['approved_utc_ns']<=0
            or any(not isinstance(approval[k],str) or not approval[k].strip()
                   for k in ('owner_approval_reference','owner_approval_quote'))):
        raise ValueError('EXPLICIT_OWNER_BUDGET_APPROVAL_REQUIRED')
    expected_other={k:v for k,v in ORIGINAL.items() if k!='readiness'}
    if approval['other_block_allocations']!=expected_other:
        raise ValueError('OTHER_BLOCK_ALLOCATION_AMENDMENT_FORBIDDEN')
    if (config.get('campaign_id')!=CAMPAIGN or config.get('attempt_ceiling')!=15584
            or type(config.get('attempt_ceiling')) is not int or baseline!=ORIGINAL
            or config['blocks']['readiness']['cells']!=40 or config['blocks']['readiness']['cap']!=2):
        raise ValueError('BUDGET_AMENDMENT_CURRENT_CONFIGURATION_MISMATCH')
    current=[item for item in campaigns if Path(item['root']).resolve()==root]
    if len(current)!=1 or current[0]['campaign_id']!=CAMPAIGN:
        raise ValueError('BUDGET_AMENDMENT_CURRENT_CAMPAIGN_MISSING_OR_DUPLICATED')
    historical=sum(item['dispatches_by_block']['readiness'] for item in campaigns
                   if Path(item['root']).resolve()!=root)
    local=current[0]['dispatches_by_block']['readiness']
    if historical!=41:
        raise ValueError('BUDGET_APPROVAL_HISTORICAL_CHARGES_CHANGED')
    if local>80:
        raise ValueError('BUDGET_AMENDMENT_LOCAL_READINESS_MAX_EXCEEDED')
    baseline['readiness']=121
    policy.update(status='OWNER_APPROVED_SHARED_READINESS_AMENDMENT',
                  approval={'path':str(relative),'sha256':sha},
                  approval_semantics='Procedurally recorded explicit owner consent, not cryptographic author authentication.',
                  historical_readiness_dispatches=historical,maximum_new_campaign_readiness_dispatches=80,
                  old_shared_readiness_ceiling=80,new_shared_readiness_ceiling=121,
                  allocation_sum=sum(baseline.values()))
    return baseline,policy


CONTINUATION_CAMPAIGN = 'lambda-granular-v3-capture-r9'
CONTINUATION_R10_CAMPAIGN = 'lambda-granular-v3-capture-r10'
R10_READINESS_APPROVAL = {
    'path': 'evidence/receipts/approvals/r10-readiness-plus-60-2026-10-20.json',
    'sha256': '3894fade5a70fcb57cf6c97570ab7dadcbe23da33e1711bc431476e846a677d3',
}
R10_READINESS_AMENDMENT_FIXED = {
    'schema_version': 1,
    'amendment_type': 'R10_SHARED_READINESS_CEILING_ONLY',
    'scope': 'lambda-granular-v3-capture-r10-readiness',
    'campaign_id': CONTINUATION_R10_CAMPAIGN,
    'old_shared_readiness_ceiling': 121,
    'additional_shared_readiness_attempts': 60,
    'new_shared_readiness_ceiling': 181,
    'historical_readiness_dispatches': 101,
    'maximum_new_campaign_readiness_dispatches': 80,
    'global_attempt_ceiling': 15584,
    'local_readiness_cells': 40,
    'local_readiness_cap': 2,
    'non_readiness_attempt_allocations': {k:v for k,v in ORIGINAL.items() if k!='readiness'},
}
R10_READINESS_APPROVAL_CONSENT = {
    'owner_approved': True,
    'approved_by': 'PROJECT_OWNER',
    'owner_approval_quote': 'Approve +60 readiness attempts (total 181)',
    'owner_approval_context': 'The +60 applies only to R10 readiness; the shared readiness ceiling becomes 181. The global attempt ceiling remains 15,584; all non-readiness allocations and the local 40-cell by 2-attempt controls remain unchanged. Historical dispatches are not refunded.',
    'owner_approval_reference': 'Direct human reply to request_user_input_async call_e091153e2cf74e0881d4688394b88378, received 2026-10-20 in this chat. Question 0.',
    'approval_recorded_date_utc': '2026-10-20',
}
HISTORICAL_ROOTS = ('..','../cloudwatch-only-v1','../cloudwatch-only-v2',
                    '../capture-v3','../capture-v4','../capture-v5','../capture-v6',
                    '../capture-v7','../capture-v8')
ORIGINAL_APPROVAL_SHA = {
    'shared_budget_amendment':'e04f9a66d42e6ef958ae1b74f37c6cf8f112668a328d94b6913ea141e581ec1d',
    'local_archive_cache':'de50cc79b17b3c79be64a61105975373d00163eb5d8305c31fd0406939091569'}
CONTINUATION_FIXED = {
    'schema_version':1, 'kind':'ENGINEERING_SCOPE_DERIVATION',
    'scope':SCOPE, 'source_campaign_id':CAMPAIGN,
    'target_campaign_id':CONTINUATION_CAMPAIGN, 'new_owner_consent':False,
    'historical_readiness_dispatches':60, 'predecessor_readiness_dispatches':19,
    'shared_readiness_ceiling':121, 'global_attempt_ceiling':15584,
    'maximum_remaining_readiness_dispatches':61,
    'local_readiness_cells':40, 'local_readiness_cap':2, 'dispatch_refunds':False}

R10_REALLOCATION_TYPE='ENGINEERING_DECISION_WITHIN_GLOBAL_ALLOCATION_REALLOCATION'
R10_REALLOCATION_SCOPE='lambda-granular-v3-capture-r10-within-global-allocation'
R10_REALLOCATION_CONFIG_KEY='shared_allocation_engineering_decision'
R10_REALLOCATION_HISTORICAL={
    'readiness':101,'stress':19,'calibration':250,'overhead':348,
    'auxiliary':0,'discovery':0,'confirmation':0,'reserve':0,'faults':0,
}
R10_REALLOCATION_CURRENT={k:0 for k in R10_REALLOCATION_HISTORICAL}
R10_REALLOCATION_NEW={
    'readiness':181,'stress':51,'calibration':634,'overhead':2291,
    'auxiliary':992,'discovery':3840,'confirmation':3840,'reserve':3840,'faults':16,
}
R10_REALLOCATION_TRANSFER={'calibration':250,'stress':19,'overhead':-269}
R10_REALLOCATION_CELLS_CAPS={
    'readiness':{'cells':40,'cap':2},'stress':{'cells':16,'cap':2},
    'calibration':{'cells':48,'cap':8},'overhead':{'cells':320,'cap':8},
    'auxiliary':{'cells':124,'cap':8},'discovery':{'cells':160,'cap':24},
    'confirmation':{'cells':160,'cap':24},'reserve':{'cells':160,'cap':24},
    'faults':{'cells':16,'cap':1},
}
R10_REALLOCATION_AUTHORIZATION_BASIS='DELEGATED_DISCRETION_FROM_DIRECT_USER_INSTRUCTION'
R10_REALLOCATION_AUTHORIZATION_CONTEXT=(
    'The user delegated routine decisions and asked work to continue during sleep. '
    'This is an engineering allocation decision, not explicit numeric owner consent.'
)


def _strict_same(actual, expected):
    if isinstance(expected,dict):
        return (isinstance(actual,dict) and set(actual)==set(expected)
                and all(_strict_same(actual[k],v) for k,v in expected.items()))
    if isinstance(expected,list):
        return (isinstance(actual,list) and len(actual)==len(expected)
                and all(_strict_same(a,e) for a,e in zip(actual,expected)))
    return type(actual) is type(expected) and actual==expected


def _campaign_inventory(root,campaigns):
    root=Path(root).resolve()
    rows=[];seen=set()
    for item in campaigns:
        path=Path(item['root']).resolve()
        if path in seen:
            raise ValueError('R10_REALLOCATION_DUPLICATE_CAMPAIGN_ROOT')
        seen.add(path)
        rows.append({'root_relative':Path(os.path.relpath(path,root)).as_posix(),
                     'campaign_id':item.get('campaign_id')})
    return sorted(rows,key=lambda x:(x['root_relative'],x['campaign_id'] or ''))


def _safe_engineering_decision_path(root,reference):
    if not isinstance(reference,dict) or set(reference)!={'decision_path','decision_sha256'}:
        raise ValueError('R10_REALLOCATION_REFERENCE_FIELDS_INVALID')
    if (not isinstance(reference['decision_path'],str)
            or not isinstance(reference['decision_sha256'],str)):
        raise ValueError('R10_REALLOCATION_REFERENCE_FIELDS_INVALID')
    relative=Path(reference['decision_path'])
    if (relative.is_absolute() or relative.suffix!='.json' or '..' in relative.parts
            or not relative.is_relative_to('evidence/decisions')):
        raise ValueError('R10_REALLOCATION_DECISION_PATH_INVALID')
    root=Path(root).resolve()
    allowed=root/'evidence/decisions'
    path=root/relative
    if (not path.is_file() or path.is_symlink()
            or not path.resolve().is_relative_to(allowed)
            or any(part.is_symlink() for part in path.parents if part!=root and part.is_relative_to(root))):
        raise ValueError('R10_REALLOCATION_DECISION_MISSING_OR_SYMLINK')
    actual=digest(path)
    if actual!=reference['decision_sha256']:
        raise ValueError('R10_REALLOCATION_DECISION_HASH_MISMATCH')
    return path,actual


def _apply_r10_within_global_allocation_decision(root,config,allocations,campaigns,reference):
    """Apply only the reviewed R10 transfer when its optional hash reference is present.

    This records delegated engineering discretion separately from the existing
    direct +60 readiness consent. It cannot change the global ceiling, any
    block's cell/cap controls, historical charges, or refund semantics.
    """
    root=Path(root).resolve()
    path,sha=_safe_engineering_decision_path(root,reference)
    if (config.get('campaign_id')!=CONTINUATION_R10_CAMPAIGN
            or type(config.get('attempt_ceiling')) is not int or config['attempt_ceiling']!=15584):
        raise ValueError('R10_REALLOCATION_CURRENT_CAMPAIGN_OR_GLOBAL_CEILING_INVALID')
    current_blocks=config.get('blocks',{})
    observed_caps={}
    for name,expected_caps in R10_REALLOCATION_CELLS_CAPS.items():
        item=current_blocks.get(name)
        if (not isinstance(item,dict) or type(item.get('cells')) is not int
                or type(item.get('cap')) is not int
                or item['cells']!=expected_caps['cells'] or item['cap']!=expected_caps['cap']):
            raise ValueError('R10_REALLOCATION_LOCAL_CELL_CAPS_CHANGED')
        observed_caps[name]={'cells':item['cells'],'cap':item['cap']}
    if set(current_blocks)!=set(R10_REALLOCATION_CELLS_CAPS):
        raise ValueError('R10_REALLOCATION_LOCAL_BLOCK_SET_CHANGED')

    current=[item for item in campaigns if Path(item['root']).resolve()==root]
    if len(current)!=1 or current[0].get('campaign_id')!=CONTINUATION_R10_CAMPAIGN:
        raise ValueError('R10_REALLOCATION_CURRENT_CAMPAIGN_IDENTITY_CHANGED')
    current_dispatches=current[0].get('dispatches_by_block',{})
    historical={key:0 for key in R10_REALLOCATION_HISTORICAL}
    for item in campaigns:
        if Path(item['root']).resolve()==root:
            continue
        counts=item.get('dispatches_by_block',{})
        if set(counts)!=set(historical):
            raise ValueError('R10_REALLOCATION_HISTORICAL_COUNTER_FIELDS_INVALID')
        for key in historical:
            value=counts[key]
            if type(value) is not int or value<0:
                raise ValueError('R10_REALLOCATION_HISTORICAL_COUNTER_INVALID')
            historical[key]+=value
    if set(current_dispatches)!=set(R10_REALLOCATION_CURRENT):
        raise ValueError('R10_REALLOCATION_CURRENT_COUNTER_FIELDS_INVALID')
    for key,adoption_count in R10_REALLOCATION_CURRENT.items():
        actual=current_dispatches[key]
        if type(actual) is not int or actual<adoption_count:
            raise ValueError('R10_REALLOCATION_CURRENT_COUNTER_REFUND_OR_INVALID')
    if not _strict_same(historical,R10_REALLOCATION_HISTORICAL):
        raise ValueError('R10_REALLOCATION_HISTORICAL_COUNTERS_CHANGED')

    expected_old=dict(allocations)
    expected_old['readiness']=181
    expected_base={
        'readiness':181,'stress':32,'calibration':384,'overhead':2560,
        'auxiliary':992,'discovery':3840,'confirmation':3840,'reserve':3840,'faults':16,
    }
    expected_new=dict(R10_REALLOCATION_NEW)
    if not _strict_same(expected_old,expected_base):
        raise ValueError('R10_REALLOCATION_OLD_ALLOCATION_BASELINE_CHANGED')
    transfers={k:expected_new[k]-expected_old[k] for k in expected_old if expected_new[k]!=expected_old[k]}
    if transfers!=R10_REALLOCATION_TRANSFER or sum(transfers.values())!=0:
        raise ValueError('R10_REALLOCATION_TRANSFER_NOT_ZERO_SUM')

    expected={
        'schema_version':1,
        'record_type':R10_REALLOCATION_TYPE,
        'scope':R10_REALLOCATION_SCOPE,
        'campaign_id':CONTINUATION_R10_CAMPAIGN,
        'authorization_basis':R10_REALLOCATION_AUTHORIZATION_BASIS,
        'authorization_context':R10_REALLOCATION_AUTHORIZATION_CONTEXT,
        'current_campaign_identity':{'root_relative':'.','campaign_id':CONTINUATION_R10_CAMPAIGN},
        'historical_campaign_inventory':[item for item in _campaign_inventory(root,campaigns)
                                         if item['root_relative']!='.'],
        'historical_dispatches_by_block':R10_REALLOCATION_HISTORICAL,
        'current_campaign_dispatches_at_adoption':R10_REALLOCATION_CURRENT,
        'old_allocations':expected_old,
        'new_allocations':expected_new,
        'transfers':R10_REALLOCATION_TRANSFER,
        'allocation_sum_before':sum(expected_old.values()),
        'allocation_sum_after':sum(expected_new.values()),
        'global_attempt_ceiling':15584,
        'global_ceiling_unchanged':True,
        'local_cell_caps_unchanged':observed_caps,
        'dispatch_refunds':False,
        'minimum_fresh_attempt_capacity':{'calibration':384,'stress':32},
        'overhead_expected_attempts':1600,
        'overhead_fresh_capacity_after_reallocation':expected_new['overhead']-R10_REALLOCATION_HISTORICAL['overhead'],
    }
    decision=json.loads(path.read_text())
    if not _strict_same(decision,expected):
        raise ValueError('R10_REALLOCATION_DECISION_FIELDS_OR_IDENTITIES_INVALID')
    if expected['allocation_sum_before']!=expected['allocation_sum_after']:
        raise ValueError('R10_REALLOCATION_ALLOCATION_SUM_CHANGED')
    if expected['overhead_fresh_capacity_after_reallocation']<expected['overhead_expected_attempts']:
        raise ValueError('R10_REALLOCATION_OVERHEAD_FORECAST_NOT_COVERED')
    return expected_new,{
        'path':str(path.relative_to(root)),'sha256':sha,'record_type':R10_REALLOCATION_TYPE,
        'old_allocations':expected_old,'new_allocations':expected_new,'transfers':transfers,
        'allocation_sum_before':sum(expected_old.values()),'allocation_sum_after':sum(expected_new.values()),
        'global_attempt_ceiling':15584,'historical_dispatches_by_block':historical,
        'current_campaign_dispatches_at_adoption':R10_REALLOCATION_CURRENT,
        'current_campaign_dispatches_by_block':current_dispatches,
    }


def _consent_file(root, reference, path_key='path', sha_key='sha256'):
    relative=reference.get(path_key)
    if (not isinstance(relative,str) or Path(relative).is_absolute() or '..' in Path(relative).parts
            or not Path(relative).is_relative_to('evidence/receipts/approvals')):
        raise ValueError('CONTINUATION_CONSENT_PATH_INVALID')
    path=root/relative
    if (not path.is_file() or path.is_symlink() or
            any(p.is_symlink() for p in path.parents if p!=root and p.is_relative_to(root))):
        raise ValueError('CONTINUATION_CONSENT_BYTES_MISSING_OR_SYMLINK')
    if digest(path)!=reference.get(sha_key) or ('bytes' in reference and path.stat().st_size!=reference['bytes']):
        raise ValueError('CONTINUATION_CONSENT_HASH_MISMATCH')
    return path


def _readiness_count(path):
    seen=set()
    with path.open('rb') as source:
        for line in source:
            if not line.endswith(b'\n'):raise ValueError('CONTINUATION_TORN_HISTORICAL_LEDGER')
            row=json.loads(line)
            if row.get('record_type')=='DISPATCH':
                identity=row.get('attempt_id')
                if not isinstance(identity,str) or not identity or identity in seen:
                    raise ValueError('CONTINUATION_DUPLICATE_HISTORICAL_DISPATCH')
                seen.add(identity)
    return len(seen)


def validate_phase_continuation(root, config, campaigns=None):
    """Bind engineering reuse to original phase consent, without inventing consent.

    Historical configurations and readiness ledgers are frozen byte snapshots.
    Every dispatch remains charged; the shared/global caps dominate local caps.
    This checks procedural provenance, not the human author's authentication.
    """
    root=Path(root).resolve()
    if config.get('campaign_id')!=CONTINUATION_CAMPAIGN:
        raise ValueError('CONTINUATION_CAMPAIGN_MISMATCH')
    references={name:config.get(name,{}) for name in ORIGINAL_APPROVAL_SHA}
    budget=references['shared_budget_amendment']
    if set(budget)!={'approval_path','approval_sha256','derivation_path','derivation_sha256'}:
        raise ValueError('CONTINUATION_DERIVATION_REFERENCE_REQUIRED')
    source_paths=[];original={}
    for name,ref in references.items():
        if (ref.get('approval_sha256')!=ORIGINAL_APPROVAL_SHA[name]
                or ref.get('derivation_path')!=budget['derivation_path']
                or ref.get('derivation_sha256')!=budget['derivation_sha256']):
            raise ValueError('CONTINUATION_ORIGINAL_CONSENT_OR_DERIVATION_MISMATCH')
        path=_consent_file(root,ref,'approval_path','approval_sha256')
        source_paths.append(path);original[name]={'path':ref['approval_path'],'sha256':digest(path),'bytes':path.stat().st_size}
    derivation_path=_consent_file(root,budget,'derivation_path','derivation_sha256')
    source_paths.append(derivation_path);proof=json.loads(derivation_path.read_text())
    expected_keys=set(CONTINUATION_FIXED)|{'original_consents','historical_campaigns','predecessor_source_freeze','interpretation'}
    if set(proof)!=expected_keys or any(type(proof.get(k)) is not type(v) or proof[k]!=v for k,v in CONTINUATION_FIXED.items()):
        raise ValueError('CONTINUATION_SCOPE_OR_LIMITS_INVALID')
    if proof['original_consents']!=original or not isinstance(proof['interpretation'],str) or not proof['interpretation'].strip():
        raise ValueError('CONTINUATION_ORIGINAL_CONSENT_BINDING_INVALID')
    allocations={k:v['cells']*v['cap'] for k,v in config.get('blocks',{}).items()}
    readiness=config.get('blocks',{}).get('readiness',{})
    if (type(config.get('attempt_ceiling')) is not int or config['attempt_ceiling']!=15584
            or allocations!=ORIGINAL or readiness.get('cells')!=40 or readiness.get('cap')!=2
            or type(readiness.get('cells')) is not int or type(readiness.get('cap')) is not int):
        raise ValueError('CONTINUATION_CURRENT_ALLOCATION_MISMATCH')
    related=config.get('related_campaign_roots')
    if not isinstance(related,list) or len(related)!=len(HISTORICAL_ROOTS) or set(related)!=set(HISTORICAL_ROOTS):
        raise ValueError('CONTINUATION_ALL_HISTORICAL_ROOTS_REQUIRED')
    rows=proof['historical_campaigns']
    if (not isinstance(rows,list) or len(rows)!=len(HISTORICAL_ROOTS)
            or [r.get('root_relative') for r in rows]!=list(HISTORICAL_ROOTS)):
        raise ValueError('CONTINUATION_HISTORICAL_INVENTORY_INVALID')
    historical={}
    for row in rows:
        if set(row)!={'root_relative','campaign_id','configuration','readiness'}:
            raise ValueError('CONTINUATION_HISTORICAL_FIELDS_INVALID')
        old=root/row['root_relative']
        if old.is_symlink():raise ValueError('CONTINUATION_HISTORICAL_ROOT_SYMLINK')
        old=old.resolve();cfg=old/'config/campaign.json';snapshot=_consent_file(root,row['configuration'])
        source_paths.append(snapshot)
        if cfg.is_symlink() or digest(cfg)!=digest(snapshot):raise ValueError('CONTINUATION_HISTORICAL_CONFIG_CHANGED')
        saved=json.loads(snapshot.read_text())
        if saved.get('campaign_id')!=row['campaign_id'] or saved.get('attempt_ceiling')!=15584:
            raise ValueError('CONTINUATION_HISTORICAL_CAMPAIGN_MISMATCH')
        ledger=old/'evidence/raw/readiness.jsonl';state=row['readiness']
        if state.get('status')=='ABSENT':
            if set(state)!={'status','dispatches'} or state['dispatches']!=0 or ledger.exists() or ledger.is_symlink():
                raise ValueError('CONTINUATION_HISTORICAL_LEDGER_APPEARED')
            count=0
        elif state.get('status')=='PRESENT':
            if set(state)!={'status','dispatches','snapshot'}:raise ValueError('CONTINUATION_HISTORICAL_LEDGER_FIELDS_INVALID')
            snap=_consent_file(root,state['snapshot']);source_paths.append(snap)
            if ledger.is_symlink() or digest(ledger)!=digest(snap):raise ValueError('CONTINUATION_HISTORICAL_LEDGER_CHANGED')
            count=_readiness_count(snap)
            if type(state['dispatches']) is not int or count!=state['dispatches']:
                raise ValueError('CONTINUATION_HISTORICAL_COUNT_MISMATCH')
        else:raise ValueError('CONTINUATION_HISTORICAL_LEDGER_STATUS_INVALID')
        historical[str(old)]={'campaign_id':row['campaign_id'],'count':count}
    if (sum(v['count'] for v in historical.values())!=60
            or historical[str((root/'../capture-v8').resolve())]['count']!=19):
        raise ValueError('CONTINUATION_HISTORICAL_CHARGES_CHANGED')
    freeze=_consent_file(root,proof['predecessor_source_freeze']);source_paths.append(freeze)
    original_freeze=root/'../capture-v8/evidence/source/freeze.json'
    if original_freeze.is_symlink() or digest(original_freeze)!=digest(freeze):
        raise ValueError('CONTINUATION_PREDECESSOR_SOURCE_FREEZE_CHANGED')
    cache=references['local_archive_cache'];approval=json.loads((root/cache['approval_path']).read_text())
    if (cache.get('max_bytes')!=approval['local_raw_payload_cache_max_bytes']
            or cache.get('min_free_bytes')!=approval['local_pre_dispatch_minimum_free_bytes']):
        raise ValueError('CONTINUATION_STORAGE_SCOPE_CHANGED')
    if campaigns is not None:
        actual={str(Path(v['root']).resolve()):v for v in campaigns}
        if len(actual)!=len(campaigns) or set(actual)!=set(historical)|{str(root)}:
            raise ValueError('CONTINUATION_COUNTED_CAMPAIGN_SET_MISMATCH')
        for path,row in historical.items():
            observed=actual[path]
            if observed['campaign_id']!=row['campaign_id'] or observed['dispatches_by_block']['readiness']!=row['count']:
                raise ValueError('CONTINUATION_COUNTED_HISTORICAL_CHARGES_MISMATCH')
        current=actual[str(root)]
        if current['campaign_id']!=CONTINUATION_CAMPAIGN or current['dispatches_by_block']['readiness']>61:
            raise ValueError('CONTINUATION_LOCAL_REMAINING_LIMIT_EXCEEDED')
    return {'proof':proof,'source_paths':sorted(set(source_paths)),
            'derivation':{'path':budget['derivation_path'],'sha256':budget['derivation_sha256']}}


def continuation_source_paths(root, config):
    if config.get('campaign_id')==CONTINUATION_R10_CAMPAIGN:
        return validate_phase_continuation_r10(root,config)['source_paths']
    return validate_phase_continuation(root,config)['source_paths']


def _r10_effective_readiness_limits(root):
    """Return legacy R10 limits or the exact validated successor epoch limits.

    The frozen epoch contract adds 50 readiness attempts to R10's shared
    ceiling and authorizes up to 80 attempts beyond the 50-row current-build
    baseline.  It does not change the global ceiling, the other block
    allocations, or any per-cell cap.  A partial or altered contract pair is
    an error; only complete absence retains the earlier 80/181 limits.
    """
    root = Path(root).resolve()
    contract_path = root / 'python/readiness_budget_epoch_contract.json'
    approval_path = root / 'python/readiness_budget_epoch_approval.json'
    contract_present = contract_path.exists() or contract_path.is_symlink()
    approval_present = approval_path.exists() or approval_path.is_symlink()
    if not contract_present and not approval_present:
        return 80, 181, None
    if not contract_present or not approval_present:
        raise ValueError('R10_READINESS_EPOCH_CONTRACT_APPROVAL_PAIR_INCOMPLETE')
    if contract_path.is_symlink() or approval_path.is_symlink():
        raise ValueError('R10_READINESS_EPOCH_INPUT_SYMLINK')
    try:
        from readiness_budget_epoch_admission import load_epoch_inputs
        contract, _approval, _approval_raw = load_epoch_inputs(root)
    except Exception as exc:
        raise ValueError('R10_READINESS_EPOCH_CONTRACT_OR_APPROVAL_INVALID') from exc

    scope = contract.get('scope')
    if not isinstance(scope, dict):
        raise ValueError('R10_READINESS_EPOCH_SCOPE_INVALID')
    expected_ints = {
        'historical_readiness_dispatches': 101,
        'baseline_current_campaign_dispatch_count': 50,
        'max_new_build_dispatches': 80,
        'shared_ceiling_before': 181,
        'shared_ceiling_after': 231,
        'global_attempt_ceiling_before': 15584,
        'global_attempt_ceiling_after': 15584,
    }
    if (contract.get('schema') != 'readiness-budget-epoch-contract-v1'
            or scope.get('campaign_id') != CONTINUATION_R10_CAMPAIGN
            or any(type(scope.get(key)) is not int or scope.get(key) != value
                   for key, value in expected_ints.items())
            or scope.get('dispatch_refunds') is not False
            or scope.get('other_allocations_before') != scope.get('other_allocations_after')):
        raise ValueError('R10_READINESS_EPOCH_SCOPE_OR_CEILING_INVALID')
    local_ceiling = (scope['baseline_current_campaign_dispatch_count']
                     + scope['max_new_build_dispatches'])
    return local_ceiling, scope['shared_ceiling_after'], {
        'contract_path': str(contract_path.relative_to(root)),
        'contract_sha256': digest(contract_path),
        'approval_path': str(approval_path.relative_to(root)),
        'approval_sha256': digest(approval_path),
    }


def validate_phase_continuation_r10(root, config, campaigns=None):
    """Validate R10 continuation provenance and its separate +60 approval.

    R9's proof preserves the 60 pre-R9 and 41 R9 dispatches. A distinct,
    hash-bound R10 owner approval adds 60 shared readiness attempts (121 to
    181), allowing at most 80 new R10 dispatches without changing the global
    ceiling, local cell controls, or other allocations.
    """
    root=Path(root).resolve()
    if config.get('campaign_id')!=CONTINUATION_R10_CAMPAIGN:
        raise ValueError('R10_CONTINUATION_CAMPAIGN_MISMATCH')
    amendment=config.get('r10_readiness_amendment')
    if (not isinstance(amendment,dict) or set(amendment)!={'approval_path','approval_sha256'}
            or amendment.get('approval_path')!=R10_READINESS_APPROVAL['path']
            or amendment.get('approval_sha256')!=R10_READINESS_APPROVAL['sha256']):
        raise ValueError('R10_READINESS_APPROVAL_REFERENCE_INVALID')
    approval_path=_consent_file(root,amendment,'approval_path','approval_sha256')
    approval=json.loads(approval_path.read_text())
    expected_approval=dict(R10_READINESS_AMENDMENT_FIXED,**R10_READINESS_APPROVAL_CONSENT)
    if set(approval)!=set(expected_approval) or approval!=expected_approval:
        raise ValueError('R10_READINESS_APPROVAL_SCOPE_OR_CONSENT_INVALID')
    readiness_approval={'path':str(approval_path.relative_to(root)),'sha256':digest(approval_path)}
    references={name:config.get(name,{}) for name in ORIGINAL_APPROVAL_SHA}
    budget=references['shared_budget_amendment'];cache=references['local_archive_cache']
    if (set(budget)!={'approval_path','approval_sha256','derivation_path','derivation_sha256'}
            or set(cache)!={'mode','max_bytes','min_free_bytes','approval_path','approval_sha256',
                'raw_evidence_authority','offline_contract','partial_trace_policy','derivation_path','derivation_sha256'}):
        raise ValueError('R10_CONTINUATION_REFERENCES_INVALID')
    if (budget.get('approval_sha256')!=ORIGINAL_APPROVAL_SHA['shared_budget_amendment']
            or cache.get('approval_sha256')!=ORIGINAL_APPROVAL_SHA['local_archive_cache']
            or budget.get('derivation_path')!=cache.get('derivation_path')
            or budget.get('derivation_sha256')!=cache.get('derivation_sha256')):
        raise ValueError('R10_ORIGINAL_CONSENT_OR_DERIVATION_MISMATCH')
    local_sources=[approval_path]
    for ref in (budget,cache):
        path=_consent_file(root,ref,'approval_path','approval_sha256')
        local_sources.append(path)
    derivation=_consent_file(root,budget,'derivation_path','derivation_sha256')
    local_sources.append(derivation)
    local_readiness_ceiling, shared_readiness_ceiling, epoch_refs = _r10_effective_readiness_limits(root)
    if epoch_refs is not None:
        local_sources.extend((root / epoch_refs['contract_path'], root / epoch_refs['approval_path']))

    allocations={k:v['cells']*v['cap'] for k,v in config.get('blocks',{}).items()}
    expected_roots=(*HISTORICAL_ROOTS,'../capture-v9')
    related=config.get('related_campaign_roots')
    readiness=config.get('blocks',{}).get('readiness',{})
    if (type(config.get('attempt_ceiling')) is not int or config['attempt_ceiling']!=15584
            or allocations!=ORIGINAL or type(readiness.get('cells')) is not int
            or type(readiness.get('cap')) is not int or readiness.get('cells')!=40
            or readiness.get('cap')!=2 or not isinstance(related,list)
            or len(related)!=len(expected_roots) or set(related)!=set(expected_roots)):
        raise ValueError('R10_CONTINUATION_CURRENT_ALLOCATION_OR_HISTORY_MISMATCH')

    r9_lexical_root=root/'../capture-v9'
    if r9_lexical_root.is_symlink():raise ValueError('R10_PREDECESSOR_ROOT_SYMLINK')
    r9_root=r9_lexical_root.resolve()
    if r9_root.parent!=root.parent or r9_root.name!='capture-v9':
        raise ValueError('R10_PREDECESSOR_ROOT_OUTSIDE_PHASE')
    r9_root_config=r9_root/'config/campaign.json'
    if (r9_root/'config').is_symlink() or r9_root_config.is_symlink():
        raise ValueError('R10_PREDECESSOR_CONFIG_SYMLINK')
    r9_config=json.loads(r9_root_config.read_text())
    if r9_config.get('campaign_id')!=CONTINUATION_CAMPAIGN:
        raise ValueError('R10_PREDECESSOR_CAMPAIGN_MISMATCH')
    r9_proof_path=r9_root/r9_config.get('shared_budget_amendment',{}).get('derivation_path','')
    if r9_proof_path.is_symlink() or not r9_proof_path.is_file() or digest(r9_proof_path)!=digest(derivation):
        raise ValueError('R10_PREDECESSOR_PROOF_MISMATCH')

    actual={}
    if campaigns is not None:
        actual={str(Path(v['root']).resolve()):v for v in campaigns}
        expected_campaign_set={str((root/rel).resolve()) for rel in expected_roots}|{str(root)}
        if len(actual)!=len(campaigns) or set(actual)!=expected_campaign_set:
            raise ValueError('R10_COUNTED_CAMPAIGN_SET_MISMATCH')
        r9_entry=actual[str(r9_root)]
        if r9_entry['campaign_id']!=CONTINUATION_CAMPAIGN:
            raise ValueError('R10_PREDECESSOR_CAMPAIGN_MISMATCH')
        if r9_entry['dispatches_by_block']['readiness']!=41:
            raise ValueError('R10_PREDECESSOR_READINESS_CHARGES_CHANGED')
        if actual[str(root)]['campaign_id']!=CONTINUATION_R10_CAMPAIGN:
            raise ValueError('R10_CURRENT_CAMPAIGN_MISMATCH')
        local_count=actual[str(root)]['dispatches_by_block']['readiness']
        if local_count>local_readiness_ceiling:
            raise ValueError('R10_LOCAL_REMAINING_LIMIT_EXCEEDED')
        # Re-run the R9 proof against the exact counted historical campaign set.
        r9_campaigns=[actual[p] for p in actual if p!=str(root)]
        validate_phase_continuation(r9_root,r9_config,r9_campaigns)
        if sum(v['dispatches_by_block']['readiness'] for v in campaigns)!=101+local_count:
            raise ValueError('R10_SHARED_READINESS_TOTAL_MISMATCH')
        if 101+local_count>shared_readiness_ceiling:
            raise ValueError('R10_SHARED_READINESS_AMENDMENT_EXCEEDED')
    else:
        # Offline archive/source closure checks bind both predecessor and R10
        # ledgers. Dispatch admission supplies the complete campaign census.
        count=_readiness_count(r9_root/'evidence/raw/readiness.jsonl')
        if count!=41:raise ValueError('R10_PREDECESSOR_READINESS_CHARGES_CHANGED')
        local_count=_readiness_count(root/'evidence/raw/readiness.jsonl')
        if local_count>local_readiness_ceiling:raise ValueError('R10_LOCAL_REMAINING_LIMIT_EXCEEDED')
        if 101+local_count>shared_readiness_ceiling:raise ValueError('R10_SHARED_READINESS_AMENDMENT_EXCEEDED')
        validate_phase_continuation(r9_root,r9_config)

    # The R10 copies must be byte-identical to the already-approved R9 inputs.
    for name,ref in references.items():
        r9_ref=r9_config.get(name,{})
        r9_path=r9_root/r9_ref.get('approval_path','')
        if (r9_ref.get('approval_sha256')!=ref.get('approval_sha256')
                or not r9_path.is_file() or digest(r9_path)!=digest(root/ref['approval_path'])):
            raise ValueError('R10_APPROVAL_COPY_DIFFERS_FROM_PREDECESSOR')
    if (cache.get('mode')!='s3_durable_bounded'
            or cache.get('raw_evidence_authority')!='S3_FULL_SHA256_VERIFIED'
            or cache.get('max_bytes')!=17179869184
            or cache.get('min_free_bytes')!=51539607552):
        raise ValueError('R10_STORAGE_SCOPE_CHANGED')
    return {'source_paths':sorted(set(local_sources+[r9_root_config,r9_proof_path])),
        'derivation':{'path':str(derivation.relative_to(root)),'sha256':digest(derivation)},
        'historical_readiness_dispatches':101,'maximum_new_campaign_readiness_dispatches':80,
        'new_shared_readiness_ceiling':shared_readiness_ceiling,
        'effective_current_campaign_local_ceiling':local_readiness_ceiling,
        'readiness_epoch_inputs':epoch_refs,
        'readiness_approval':readiness_approval}


CELL_CAP_APPROVAL_SHA256 = "af648fe9bdc5b2efc5c3bc44e4e1ce072ada26c8521232168788d5f67ba56342"
CELL_CAP_APPROVAL_PATH = 'python/readiness_cell_approval.json'
READINESS_CELL_AMENDMENT_PATH = 'python/readiness_cell_cap_amendment.json'
READINESS_CELL_AMENDMENT_SHA256 = '6c79d5c811f3c0e4350b773f67e23cdb3a2b42e14f66ee81e923f91a8f7a88bf'
READINESS_CELL_AMENDMENT_QUOTE = 'Approve up to 2 extra attempts for each of these 3 cells'
READINESS_CELL_AMENDMENT_CALL = 'call_6cef5bff896c4a8f89feb1b2b313510d'


def approved_cell_caps(root, config):
    """Resolve exact, hash-pinned lifetime cap approvals for named readiness cells."""
    root = Path(root).resolve()
    path = root / CELL_CAP_APPROVAL_PATH
    amendment_path = root / READINESS_CELL_AMENDMENT_PATH
    if not path.exists():
        if amendment_path.exists():
            raise ValueError('READINESS_CELL_BASE_APPROVAL_MISSING')
        return {}
    if path.is_symlink() or not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != CELL_CAP_APPROVAL_SHA256:
        raise ValueError('READINESS_CELL_APPROVAL_BYTES_CHANGED')
    approval = json.loads(path.read_text())
    expected = {'schema_version':1, 'status':'OWNER_APPROVED',
        'campaign_id':'lambda-granular-v3-capture-r10', 'block':'readiness',
        'cell_id':'Q3-sf2-m10240-n1', 'old_cell_cap':2, 'new_cell_cap':4,
        'additional_attempts':2, 'shared_readiness_ceiling':181,
        'global_attempt_ceiling':15584, 'dispatch_refunds':False,
        'other_cell_caps_unchanged':True, 'approval_answer':'Approve two additional attempts'}
    if any(approval.get(k) != v or type(approval.get(k)) is not type(v) for k,v in expected.items()):
        raise ValueError('READINESS_CELL_APPROVAL_SCOPE_CHANGED')
    control = config.get('blocks', {}).get('readiness', {})
    if (config.get('campaign_id') != approval['campaign_id'] or type(config.get('attempt_ceiling')) is not int
            or config.get('attempt_ceiling') != 15584 or control.get('cells') != 40 or control.get('cap') != 2):
        raise ValueError('READINESS_CELL_APPROVAL_CONFIGURATION_CHANGED')
    caps = {approval['cell_id']: approval['new_cell_cap']}
    if not amendment_path.exists():
        return caps
    if (amendment_path.is_symlink() or not amendment_path.is_file()
            or hashlib.sha256(amendment_path.read_bytes()).hexdigest() != READINESS_CELL_AMENDMENT_SHA256
            or any(parent.is_symlink() for parent in amendment_path.parents if parent != root and parent.is_relative_to(root))):
        raise ValueError('READINESS_CELL_CAP_AMENDMENT_BYTES_CHANGED')
    amended = json.loads(amendment_path.read_text())
    amended_expected = {
        'schema_version': 1,
        'status': 'OWNER_APPROVED',
        'approval_type': 'READINESS_CELL_CAP_AMENDMENT_ONLY',
        'campaign_id': 'lambda-granular-v3-capture-r10',
        'block': 'readiness',
        'approval_quote': READINESS_CELL_AMENDMENT_QUOTE,
        'approval_source': {'call_id': READINESS_CELL_AMENDMENT_CALL, 'response_index': 0,
                            'approved_date': '2026-10-26'},
        'cells': [
            {'cell_id': 'Q3-sf2-m10240-n1', 'old_cell_cap': 4, 'additional_attempts': 2,
             'new_cell_cap': 6, 'dispatches_at_approval': 4},
            {'cell_id': 'Q6-sf2-m10240-n1', 'old_cell_cap': 2, 'additional_attempts': 2,
             'new_cell_cap': 4, 'dispatches_at_approval': 2},
            {'cell_id': 'Q1-sf5-m10240-n1', 'old_cell_cap': 2, 'additional_attempts': 2,
             'new_cell_cap': 4, 'dispatches_at_approval': 2},
        ],
        'global_attempt_ceiling': 15584,
        'shared_readiness_ceiling': 181,
        'dispatch_refunds': False,
        'all_previous_dispatches_remain_charged': True,
        'other_cells_unchanged': True,
    }
    if json.dumps(amended, sort_keys=True, separators=(',', ':')) != json.dumps(amended_expected, sort_keys=True, separators=(',', ':')):
        raise ValueError('READINESS_CELL_CAP_AMENDMENT_SCOPE_CHANGED')
    if (config.get('campaign_id') != amended_expected['campaign_id']
            or type(config.get('attempt_ceiling')) is not int or config.get('attempt_ceiling') != amended_expected['global_attempt_ceiling']
            or control.get('cells') != 40 or control.get('cap') != 2
            or R10_READINESS_AMENDMENT_FIXED.get('new_shared_readiness_ceiling') != amended_expected['shared_readiness_ceiling']):
        raise ValueError('READINESS_CELL_CAP_AMENDMENT_CONFIGURATION_CHANGED')
    caps.update({item['cell_id']: item['new_cell_cap'] for item in amended_expected['cells']})
    return caps
