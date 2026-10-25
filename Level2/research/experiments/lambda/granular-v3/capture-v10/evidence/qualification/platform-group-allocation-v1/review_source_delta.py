from pathlib import Path
import json,hashlib,difflib
R=Path('.')
OLD='04fd8471cdc116e9a30d2bb4331c000ba59b4222145a129f3dcb720950897cce'
NEW='8b178c97e102f3bbe6390e0a07987d7525b4bd4d7d8beb4958ad6a54a8761eb3'
def ident(p):return {'path':str(p),'bytes':p.stat().st_size,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()}
op=R/f'evidence/source/history/freeze.json.{OLD}.json';np=R/'evidence/source/freeze.json'
assert ident(op)['sha256']==OLD and ident(np)['sha256']==NEW
old={v['path']:v for v in json.loads(op.read_text())['artifacts']};new={v['path']:v for v in json.loads(np.read_text())['artifacts']}
changes=[k for k in old.keys()|new.keys() if (old.get(k,{}).get('bytes'),old.get(k,{}).get('sha256'))!=(new.get(k,{}).get('bytes'),new.get(k,{}).get('sha256'))]
assert changes==['src/bin/telemetry_extension.rs'],changes
rows=[];sources=[]
for manifest in [old,new]:
 row=manifest[changes[0]];p=R/row['archived_path'];x=ident(p);assert x['bytes']==row['bytes'] and x['sha256']==row['sha256'];rows.append(x);sources.append(p.read_text())
diff=''.join(difflib.unified_diff(sources[0].splitlines(True),sources[1].splitlines(True),fromfile='previous-frozen-extension.rs',tofile='current-frozen-extension.rs'))
out=R/'evidence/qualification/platform-group-allocation-v1'
with (out/'source-delta-reviewed.patch').open('x') as f:f.write(diff)
report={'status':'ROOT_REVIEWED_SOURCE_DELTA','baseline_freeze':ident(op),'current_freeze':ident(np),'changed_frozen_paths':changes,'source_objects':rows,'diff':ident(out/'source-delta-reviewed.patch'),'review':{'behavior':'Reserve GroupedEvent slots for the actual bounded parsed-event count instead of eagerly reserving1000 slots.','retained_invariants':['Maximum event count1000','Parser reservation maximum unchanged','Fallible reservation and capacity guard','One group slot per parsed event; no event filtering or sampling','All allocator, launcher, queue, timing and producer-wait configuration bytes unchanged'],'new_test':'Checks 672-byte GroupedEvent layout, actual capacities for0/1/3/1000, rejection of1001.'},'limits_changed':False,'worker_ownership_change':False,'runtime_qualification_claimed':False,'local_verification_action':'390f12b3370a4c3d93f16ccddeed3701','build_action':'03ebeba75d084672aa2d8708528c9261'}
with (out/'source-delta-review.json').open('x') as f:json.dump(report,f,indent=2);f.write('\n')
print(json.dumps({'changes':changes,'review':ident(out/'source-delta-review.json')}))
