from pathlib import Path
import hashlib,json,time
r=Path.cwd();p=r/'evidence/qualification/measurement-fault-context-v2/calibration-r3.pending.json'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
assert sha(p)=='72fdb9cd5429264f2fef69d27f0b251270cc4e9892501be96cc81b971cc058b4'
v=json.loads(p.read_bytes())
assert v['status']=='PENDING_ROOT_REVIEW' and v['reviewer'] is None
assert v['scope']=='CALIBRATION_ONLY' and not v['main_campaign_admitted'] and not v['reserve_access']
assert v['max_query_attempts']==v['max_new_sessions']==8 and v['global_ceiling']==15584 and v['auditor_session_ceiling']==1536 and v['shared_block_allocation']==634
assert v['expected_counters']=={'analysis_dispatches':41,'analysis_terminals':41,'block_dispatches':16,'block_terminals':16,'global_dispatches':843,'shared_block_dispatches':266}
assert len(v['required_file_pins'])==70
for rel,h in v['required_file_pins'].items():
 q=Path(rel);assert not q.is_absolute() and '..' not in q.parts and not any('reserve' in x for x in q.parts)
 assert not (r/q).is_symlink() and sha(r/q)==h,rel
order=json.loads((r/'evidence/orders/calibration.json').read_bytes());assert len(order)==48 and len({c['cell_id'] for c in order})==48
assert v['preparation']['attempt_allowance']==8 and not v['preparation']['phase_already_terminal']
report=json.loads((r/'evidence/qualification/measurement-fault-context-v2/runs/76fb6978-83d8-4e84-88ca-2c4faa409c50/batch-01/batch-result.json').read_bytes())
assert report['status']=='MEASUREMENT_BATCH_SETTLED_REVIEW_BEFORE_NEXT_BATCH' and report['new_worker_attempts']==8 and report['new_sessions']==1
assert len(report['kinds'])==8 and set(report['kinds'].values())=={'ELIGIBLE_INSTRUMENTED'}
assert len(report['attempt_archives'])==8 and all(x['archive_complete'] for x in report['attempt_archives'].values())
assert report['proof']['status']=='AUTO_TERMINAL_SESSIONS_AUDITED'
v.update(status='ROOT_REVIEWED_MEASUREMENT_BASELINE',reviewer='root: checked frozen context, 70 file pins, settled counters, 48-cell calibration order, eight-attempt slice and unchanged global/resource limits')
v['root_review']={'pending_sha256':sha(p),'review_script_sha256':sha(Path(__file__)),'reviewed_unix_ns':time.time_ns(),'aws_calls':0,'invocations':0,'ordinary_preflight_required_before_apply':True}
out=p.with_name('calibration-r3.reviewed.json')
with out.open('x') as f:json.dump(v,f,sort_keys=True,indent=2);f.write('\n')
print(json.dumps({'status':v['status'],'path':str(out),'sha256':sha(out),'worker_invocations':0},sort_keys=True))
