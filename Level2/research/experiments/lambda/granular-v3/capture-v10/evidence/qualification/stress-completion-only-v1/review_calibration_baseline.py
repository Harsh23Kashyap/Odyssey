from pathlib import Path
import hashlib,json,time
r=Path.cwd();p=r/'evidence/qualification/measurement-fault-context-v2/calibration-r1.pending.json'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
assert sha(p)=='e02b77f31549c9ec41727f431f2491da4ef26a12719d04e781e30cd13cffa4fc'
v=json.loads(p.read_bytes())
assert v['status']=='PENDING_ROOT_REVIEW' and v['reviewer'] is None
assert v['scope']=='CALIBRATION_ONLY' and not v['main_campaign_admitted'] and not v['reserve_access']
assert v['max_query_attempts']==v['max_new_sessions']==8 and v['global_ceiling']==15584 and v['auditor_session_ceiling']==1536 and v['shared_block_allocation']==634
assert v['expected_counters']=={'analysis_dispatches':39,'analysis_terminals':39,'block_dispatches':0,'block_terminals':0,'global_dispatches':825,'shared_block_dispatches':250}
assert len(v['required_file_pins'])==66
for rel,h in v['required_file_pins'].items():
 q=Path(rel);assert not q.is_absolute() and '..' not in q.parts and not any('reserve' in x for x in q.parts)
 assert not (r/q).is_symlink() and sha(r/q)==h,rel
order=json.loads((r/'evidence/orders/calibration.json').read_bytes());assert len(order)==48 and len({c['cell_id'] for c in order})==48
assert v['preparation']['attempt_allowance']==8 and not v['preparation']['phase_already_terminal']
v.update(status='ROOT_REVIEWED_MEASUREMENT_BASELINE',reviewer='root: checked frozen context, 66 file pins, settled counters, 48-cell calibration order, eight-attempt slice and unchanged global/resource limits')
v['root_review']={'pending_sha256':sha(p),'review_script_sha256':sha(Path(__file__)),'reviewed_unix_ns':time.time_ns(),'aws_calls':0,'invocations':0,'ordinary_preflight_required_before_apply':True}
out=p.with_name('calibration-r1.reviewed.json')
with out.open('x') as f:json.dump(v,f,sort_keys=True,indent=2);f.write('\n')
print(json.dumps({'status':v['status'],'path':str(out),'sha256':sha(out),'worker_invocations':0},sort_keys=True))
