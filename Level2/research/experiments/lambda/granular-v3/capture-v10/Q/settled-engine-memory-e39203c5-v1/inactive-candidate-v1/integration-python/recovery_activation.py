"""Source-bound activation through existing campaign actions; never dispatches queries."""
from pathlib import Path
import json,sys
from q18_crash_recovery import require
BASE='Q/settled-engine-memory-e39203c5-v1/'
TARGETS={'q6':'owner-q6-cap16-approval.json','n1':'owner-unavailable-approval.json'}
IDENTITIES={'freeze':'evidence/source/freeze.json','build':'evidence/build/manifest.json','deployment':'evidence/gates/deploy.json'}
GATES=('verify-local','freeze-source','build','platform-readiness','platform-calibration','platform-faults','readiness','faults','stress','calibration','forecast','input-heads','inputs','operator-mapping','deploy')
def identities(root):
    from actions import digest
    return {key:digest(Path(root)/path) for key,path in IDENTITIES.items()}
def owner_identity(root,kind):
    from q18_crash_recovery import checked_path
    if kind=='q6':from q6_cap16_extension import APPROVAL_SHA
    elif kind=='n1':from q18_n1_unavailable import APPROVAL_SHA
    else:raise ValueError('unknown recovery activation')
    checked_path(Path(root),{'path':BASE+TARGETS[kind],'sha256':APPROVAL_SHA})
    return APPROVAL_SHA
def require_activation(root,config,block):
    if block!='overhead' or config.get('campaign_id')!='lambda-granular-v3-capture-r10':return
    root=Path(root).resolve()
    for kind,name in TARGETS.items():
        owner=root/BASE/name
        if not owner.exists() and not owner.is_symlink():continue
        expected=owner_identity(root,kind)
        receipt=root/'evidence/reviews'/('recovery-'+kind+'-activation.json')
        require(not receipt.is_symlink() and receipt.resolve()==receipt and receipt.is_file(),'RECOVERY_ACTIVATION_REQUIRED:'+kind)
        value=json.loads(receipt.read_bytes())
        require(value.get('status')=='EXACT_OWNER_DECISION_ACTIVATED_NO_QUERY' and value.get('kind')==kind and value.get('campaign_id')==config['campaign_id'] and value.get('owner_approval_sha256')==expected and value.get('active_identities')==identities(root) and value.get('query_invoked') is False,'RECOVERY_ACTIVATION_IDENTITY_CHANGED:'+kind)
def activate(root,kind):
    """Must be explicitly invoked after actual owner approval and full qualification."""
    import actions,campaign,controller
    from archive import verify_sources
    root=Path(root).resolve();require(kind in TARGETS,'unknown recovery activation')
    require(not sys.flags.optimize,'OPTIMIZED_ACTIVATION_FORBIDDEN')
    def body(directory):
        for gate in GATES:campaign.require_gate(root,gate)
        verify_sources(root);campaign.require_verified_sources(root)
        config=campaign.configuration(root)
        require(config.get('campaign_id')=='lambda-granular-v3-capture-r10' and config.get('attempt_ceiling')==15584,'activation campaign changed')
        approval_sha=owner_identity(root,kind)
        ledger=root/'evidence/raw/overhead.jsonl';before=actions.digest(ledger);records=controller.read_records(ledger)
        controller.require_no_unresolved_query_dispatches(root,config)
        if kind=='q6':
            from q6_activation_state import validate_stopped_q6_activation
            from q6_cap16_extension import CELL,apply_q6_cap16
            from fresh_qualification_budget_policy import _approved_overhead_caps,recovery_effective_allocations
            effective=recovery_effective_allocations(root,config)
            caps=apply_q6_cap16(root,config,_approved_overhead_caps(root),effective_allocations=effective)
            require(caps[CELL]==16,'Q6 exact cap amendment missing')
            evidence=validate_stopped_q6_activation(root,records,config['blocks']['overhead'])
        else:
            from q18_unavailable import approved_unavailable
            from q18_n1_unavailable import CELL
            evidence=approved_unavailable(root,config,'overhead',records).get(CELL)
            require(evidence is not None,'exact N1 unavailable validation missing')
        require(actions.digest(ledger)==before,'activation ledger changed')
        value={'status':'EXACT_OWNER_DECISION_ACTIVATED_NO_QUERY','kind':kind,'campaign_id':config['campaign_id'],'owner_approval_sha256':approval_sha,'active_identities':identities(root),'stopped_ledger_sha256':before,'evidence':evidence,'query_invoked':False}
        target=root/'evidence/reviews'/('recovery-'+kind+'-activation.json');require(not target.exists() and not target.is_symlink(),'activation already exists; explicit requalification required')
        actions.atomic_create_json(target,value)
        require(json.loads(target.read_bytes())==value,'activation receipt readback changed')
        return {'status':value['status'],'artifact_paths':[target],'query_invoked':False}
    with actions.campaign_lock(root):
        return actions.run_action(root,'activate-reviewed-recovery-'+kind,[],body,inputs=[Path(__file__),root/(BASE+TARGETS[kind])],why='Activate only an exact owner decision after existing qualification gates; no query dispatch')
