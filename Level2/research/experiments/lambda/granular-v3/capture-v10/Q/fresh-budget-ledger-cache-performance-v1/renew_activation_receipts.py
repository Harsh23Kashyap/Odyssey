"""Renew the same exact owner decisions after successor qualification; no new attempts."""
from pathlib import Path
import json,sys
ROOT=Path(__file__).resolve().parents[2];CASE=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'python'))
import actions,campaign,controller,recovery_activation
from archive import verify_sources
from q18_crash_recovery import require
from q6_activation_state import validate_stopped_q6_activation
BASELINE_LEDGER='f8da5f6ac03990265bcdf06ae3a351fb8e5a4a47ca002791288301ff1fb68295'
def preserve(directory):
    for gate in recovery_activation.GATES:campaign.require_gate(ROOT,gate)
    verify_sources(ROOT);campaign.require_verified_sources(ROOT)
    stop=json.loads((ROOT/'evidence/control/stop-request.json').read_bytes())
    require(stop.get('operation')=='STOP_AFTER_CURRENT_ATTEMPT','supported stop required')
    require(actions.digest(ROOT/'evidence/raw/overhead.jsonl')==BASELINE_LEDGER,'ledger changed; original activation boundary must be reviewed')
    config=campaign.configuration(ROOT);records=controller.read_records(ROOT/'evidence/raw/overhead.jsonl')
    controller.require_no_unresolved_query_dispatches(ROOT,config)
    validate_stopped_q6_activation(ROOT,records,config['blocks']['overhead'])
    saved=[]
    for kind in ('q6','n1'):
        target=ROOT/'evidence/reviews'/('recovery-'+kind+'-activation.json')
        raw=target.read_bytes();old=json.loads(raw)
        require(old.get('status')=='EXACT_OWNER_DECISION_ACTIVATED_NO_QUERY' and old.get('kind')==kind and old.get('owner_approval_sha256')==recovery_activation.owner_identity(ROOT,kind),'prior exact activation identity changed')
        actions.atomic_create(directory/target.name,raw);saved.append((target,raw))
    for target,raw in saved:
        require(target.read_bytes()==raw,'prior activation changed during preservation');target.unlink()
    return {'status':'PRIOR_ACTIVATIONS_PRESERVED_PENDING_SUCCESSOR_REISSUE','artifact_paths':[directory/t.name for t,_ in saved],'ledger_sha256':BASELINE_LEDGER,'query_invoked':False,'new_approval':False,'cap':16,'all_prior_attempts_charged':True}
if __name__=='__main__':
    with actions.campaign_lock(ROOT):
        receipt=actions.run_action(ROOT,'preserve-exact-recovery-activations-for-successor',sys.argv,preserve,inputs=[Path(__file__),CASE/'installation-v1.json'],why='Renew source binding of unchanged exact owner decisions after fully qualified controller repair')
        print(json.dumps({'action_id':receipt['action_id'],'status':receipt['status'],'result':receipt['result']}),flush=True)
    for kind in ('q6','n1'):
        receipt=recovery_activation.activate(ROOT,kind)
        print(json.dumps({'kind':kind,'action_id':receipt['action_id'],'status':receipt['status'],'result':receipt['result']}),flush=True)
