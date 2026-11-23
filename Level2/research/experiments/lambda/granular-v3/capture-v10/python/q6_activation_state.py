"""Read-only stopped-state check for one proposed activation; grants no authority."""
import json
from pathlib import Path
from collections import Counter
from q18_crash_recovery import checked_ledger_prefix,require
CELL='Q6-sf10-m3072-n2-off'
PREFIX={'path':'evidence/raw/overhead.jsonl','bytes':862721955,'sha256':'f8da5f6ac03990265bcdf06ae3a351fb8e5a4a47ca002791288301ff1fb68295'}
def validate_stopped_q6_activation(root,records,control):
    from controller import CellState
    require(type(control.get('retained')) is int and control['retained']==3,'Q6 activation retained target changed')
    ledger=checked_ledger_prefix(Path(root).resolve(),PREFIX)
    baseline=[];current=[];offset=0
    with ledger.open('rb') as stream:
        for raw in stream:
            offset+=len(raw)
            if CELL.encode() not in raw:continue
            row=json.loads(raw)
            if row.get('cell_id')!=CELL:continue
            current.append(row)
            if offset<=PREFIX['bytes']:baseline.append(row)
    require(current==baseline and [r for r in records if r.get('cell_id')==CELL]==baseline,'Q6 activation accounting changed since preserved stopped prefix')
    dispatches=[r for r in baseline if r['record_type']=='DISPATCH'];outcomes=[r for r in baseline if r['record_type']=='OUTCOME']
    require(len(baseline)==24 and len(dispatches)==len(outcomes)==12 and Counter(r['cohort'] for r in outcomes)==Counter({'conditioning':9,'excluded':1,'retained':2}),'Q6 activation original accounting changed')
    state=CellState(control,baseline,cell_id=CELL)
    require(not state.pending and state.retained==2 and not state.complete,'Q6 activation requires exactly one missing retained observation')
    return {'status':'EXACT_STOPPED_Q6_ACCOUNTING_VERIFIED_NOT_AUTHORIZATION','charged_attempts':12,'retained':2,'retained_target':3,'prefix_sha256':PREFIX['sha256']}
