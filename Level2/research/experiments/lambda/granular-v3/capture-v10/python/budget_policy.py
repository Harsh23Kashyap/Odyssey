"""Optional, procedural owner-approved shared readiness allocation amendment.

No amendment is active unless config references an exact approved artifact. The
original local cell controls and global ceiling remain authoritative. This
validates recorded consent and provenance; it cannot authenticate its human author.
"""
from pathlib import Path
import json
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
        if local_count>80:
            raise ValueError('R10_LOCAL_REMAINING_LIMIT_EXCEEDED')
        # Re-run the R9 proof against the exact counted historical campaign set.
        r9_campaigns=[actual[p] for p in actual if p!=str(root)]
        validate_phase_continuation(r9_root,r9_config,r9_campaigns)
        if sum(v['dispatches_by_block']['readiness'] for v in campaigns)!=101+local_count:
            raise ValueError('R10_SHARED_READINESS_TOTAL_MISMATCH')
        if 101+local_count>181:
            raise ValueError('R10_SHARED_READINESS_AMENDMENT_EXCEEDED')
    else:
        # Offline archive/source closure checks bind both predecessor and R10
        # ledgers. Dispatch admission supplies the complete campaign census.
        count=_readiness_count(r9_root/'evidence/raw/readiness.jsonl')
        if count!=41:raise ValueError('R10_PREDECESSOR_READINESS_CHARGES_CHANGED')
        local_count=_readiness_count(root/'evidence/raw/readiness.jsonl')
        if local_count>80:raise ValueError('R10_LOCAL_REMAINING_LIMIT_EXCEEDED')
        if 101+local_count>181:raise ValueError('R10_SHARED_READINESS_AMENDMENT_EXCEEDED')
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
        'new_shared_readiness_ceiling':181,'readiness_approval':readiness_approval}
