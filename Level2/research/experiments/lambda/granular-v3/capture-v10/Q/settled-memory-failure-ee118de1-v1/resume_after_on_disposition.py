"""Acknowledge this exact durable stop after approved disposition and admission."""
import json
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[2]
CASE=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'python'))
import actions
import campaign
import controller
from q18_unavailable import approved_unavailable

def body(directory):
    config=campaign.configuration(ROOT)
    campaign.launch_preconditions(ROOT)
    for gate in ('verify-local','freeze-source','build','deploy','readiness'):
        campaign.require_gate(ROOT,gate)
    controller.require_no_unresolved_query_dispatches(ROOT,config)
    ledger=ROOT/'evidence/raw/overhead.jsonl'
    before=actions.digest(ledger)
    records=controller.read_records(ledger)
    dispositions=approved_unavailable(ROOT,config,'overhead',records)
    assert set(dispositions)=={'Q18-sf10-m1769-n2-off','Q18-sf10-m1769-n2-on'}
    ids=json.loads((CASE/'on-disposition-existing-review-continuity-audit.json').read_text())['attempt_ids']
    for aid in ids:
        outcomes=[r for r in records if r.get('attempt_id')==aid and r.get('record_type')=='OUTCOME']
        assert len(outcomes)==1 and controller.reviewed_recorder_capacity_loss(ROOT,config,'overhead',outcomes[0],records)
    stop=ROOT/'evidence/control/stop-request.json'
    assert controller.stop_requested(ROOT,config) is not None
    output=ROOT/'evidence/control/stop-resumed.json'
    assert not output.exists()
    actions.atomic_create_json(output,{'operation':'RESUME_AFTER_REVIEW','stop_request_sha256':actions.digest(stop),
        'owner_approval_path':'Q/settled-memory-failure-ee118de1-v1/owner-on-unavailable-approval-20261114.json',
        'owner_approval_sha256':actions.digest(CASE/'owner-on-unavailable-approval-20261114.json'),
        'reason':'Exact approved on-cell unavailable disposition; both Q18 treatments skipped, all charges/caps preserved; normal admission and future review rules unchanged.',
        'query_invoked':False,'automatic_future_exceptions':False})
    assert controller.stop_requested(ROOT,config) is None and actions.digest(ledger)==before
    return {'status':'EXACT_STOP_ACKNOWLEDGED_AFTER_APPROVED_ON_DISPOSITION','artifact_paths':[output],
            'query_invoked':False,'ledger_sha256_unchanged':before,'caps_changed':False}

if __name__=='__main__':
    with actions.campaign_lock(ROOT):
        receipt=actions.run_action(ROOT,'resume-after-exact-on-disposition',sys.argv,body,
            inputs=[Path(__file__),CASE/'owner-on-unavailable-approval-20261114.json',ROOT/'evidence/control/stop-request.json'],
            why='Resume only after exact owner-approved unavailable disposition and ordinary admission checks.')
        print(json.dumps({'action_id':receipt['action_id'],'status':receipt['status'],'result':receipt['result']},default=str))
