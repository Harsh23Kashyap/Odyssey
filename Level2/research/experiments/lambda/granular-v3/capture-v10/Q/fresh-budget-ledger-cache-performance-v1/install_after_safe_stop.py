"""Install the reviewed repair only after the exact live action acknowledges stop."""
from pathlib import Path
import hashlib,json,sys,os
ROOT=Path(__file__).resolve().parents[2]
CASE=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'python'))
import actions
ACTION='9bf9636df17c4545bf47db0e96e49045'
def require(ok,message):
    if not ok:raise ValueError(message)
def digest(raw):return hashlib.sha256(raw).hexdigest()
def execute(directory):
    terminal=ROOT/'evidence/actions'/ACTION/'terminal.json'
    require(terminal.is_file(),'WAIT_FOR_SUPPORTED_STOP_TERMINAL')
    value=json.loads(terminal.read_bytes())
    require(value.get('status')=='SUCCEEDED' and value.get('result',{}).get('state')=='STOP_REQUESTED','EXACT_STOP_NOT_ACKNOWLEDGED')
    baseline=json.loads((CASE/'design-v1.json').read_bytes())['baseline_sha256']
    require(digest((ROOT/'python/fresh_qualification_budget_policy.py').read_bytes())==baseline,'PRODUCTION_BASELINE_CHANGED')
    prepared=(CASE/'test_fresh_budget_incremental_scan.prepared.py').read_bytes()
    regression=(CASE/'test_integration_scanner_candidate.py').read_text().replace("P=Path(__file__).resolve().parent/'candidate/fresh_qualification_budget_policy.py'", "P=Path(__file__).resolve().parents[1]/'python/fresh_qualification_budget_policy.py'").encode()
    replacements={'python/fresh_qualification_budget_policy.py':(CASE/'candidate/fresh_qualification_budget_policy.py').read_bytes(),'tests/test_fresh_budget_incremental_scan.py':prepared,'tests/test_approved_recovery_integration_scanner.py':regression}
    snapshot=directory/'prior-state';snapshot.mkdir()
    for rel in ['evidence/source/freeze.json','evidence/build/manifest.json','evidence/reviews/recovery-q6-activation.json','evidence/reviews/recovery-n1-activation.json',*replacements]:
        source=ROOT/rel
        if source.exists():
            target=snapshot/rel;target.parent.mkdir(parents=True,exist_ok=True);actions.atomic_create(target,source.read_bytes())
    binding={'status':'INSTALLED_PENDING_FULL_QUALIFICATION','prior_policy_sha256':baseline,'changed_sources':{rel:digest(raw) for rel,raw in replacements.items()},'prior_state_path':str(snapshot.relative_to(ROOT)),'stopped_action':ACTION,'query_invoked':False,'reserve_accessed':False,'attempt_limits_changed':False}
    actions.atomic_create_json(directory/'installation-binding.json',binding)
    for rel,raw in replacements.items():
        target=ROOT/rel;temporary=target.with_name(target.name+'.reviewed-install.tmp')
        actions.atomic_create(temporary,raw);os.replace(temporary,target)
    for rel,raw in replacements.items():require((ROOT/rel).read_bytes()==raw,'INSTALL_READBACK_MISMATCH:'+rel)
    actions.atomic_create_json(CASE/'installation-v1.json',binding)
    return binding
if __name__=='__main__':
    with actions.campaign_lock(ROOT):
        receipt=actions.run_action(ROOT,'install-reviewed-budget-cache-repair',sys.argv,execute,inputs=[CASE/'candidate/fresh_qualification_budget_policy.py',CASE/'review-v2.json',CASE/'review-reconciliation-v2.json'],why='Correct approved Q6 cap propagation and repeated ledger parsing after supported stop; qualification required before dispatch')
        print(json.dumps({'status':receipt['status'],'action_id':receipt['action_id'],'result':receipt.get('result')}))
