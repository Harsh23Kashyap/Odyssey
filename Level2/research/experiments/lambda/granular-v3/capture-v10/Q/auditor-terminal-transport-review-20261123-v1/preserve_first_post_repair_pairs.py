from pathlib import Path
import json,hashlib,uuid,collections
ROOT=Path(__file__).resolve().parents[2];base=ROOT/'Q/artifact-body-read-transport-v1'
parent=base/'closed-suffix-through-q1-recovery-b9cb1727-20261123-source-proof-v1.json'
p=json.loads(parent.read_bytes()); ledger=ROOT/p['source_ledger'];start=p['end_offset']
hash_prefix=hashlib.sha256()
with ledger.open('rb') as stream:
    remain=start
    while remain:
        chunk=stream.read(min(remain,1024*1024));assert chunk
        hash_prefix.update(chunk);remain-=len(chunk)
    assert hash_prefix.hexdigest()==p['closed_full_prefix_sha256']
    end=838993565
    assert start < end <= ledger.stat().st_size
    raw=stream.read(end-start)
    assert len(raw)==end-start
assert 0<len(raw)<=256*1024*1024 and raw.endswith(b'\n')
rows=[json.loads(line) for line in raw.splitlines()];pending=set();dispatches=outcomes=0;counts=collections.Counter();eligible=0
for row in rows:
    aid=row.get('attempt_id');kind=row['record_type']
    if kind=='DISPATCH':assert aid not in pending;pending.add(aid);dispatches+=1
    elif kind in ('OUTCOME','RESOLUTION'):
        assert aid in pending,(kind,aid);pending.remove(aid);outcomes+=1
        counts[row.get('cohort')]+=1
        eligible+=bool(row.get('qualification',{}).get('benchmark_eligible'))
    else:raise ValueError('unexpected suffix row '+kind)
assert not pending and dispatches==outcomes
name='closed-suffix-first-post-keepalive-q1-conditioning-20261123'
payload=base/(name+'.jsonl')
with payload.open('xb') as target:target.write(raw)
hash_prefix.update(raw)
proof={'status':'EXACT_CLOSED_OVERHEAD_SUFFIX_BOUND_TO_VERIFIED_PREFIX','action_id':uuid.uuid4().hex,'source_ledger':p['source_ledger'],'start_offset':start,'end_offset':start+len(raw),'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest(),'closed_full_prefix_sha256':hash_prefix.hexdigest(),'preceding_archive_action':p['action_id'],'preceding_prefix_sha256':p['closed_full_prefix_sha256'],'preceding_source_proof_path':str(parent.relative_to(ROOT)),'preceding_source_proof_sha256':hashlib.sha256(parent.read_bytes()).hexdigest(),'payload_path':str(payload.relative_to(ROOT)),'dispatches':dispatches,'outcomes':outcomes,'outcome_cohort_counts':dict(counts),'benchmark_eligible_outcomes':eligible,'all_outcomes_qualified':eligible==outcomes,'live_ledger_mutated':False,'reserve_accessed':False}
path=base/(name+'-source-proof-v1.json')
with path.open('x') as f:json.dump(proof,f,indent=2,sort_keys=True);f.write('\n')
print(json.dumps(proof))
