import ast,collections,datetime,gzip,hashlib,json,os
from pathlib import Path
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2]
def sha(raw):return hashlib.sha256(raw).hexdigest()
def ref(path):raw=path.read_bytes();return {'path':str(path.relative_to(ROOT)),'bytes':len(raw),'sha256':sha(raw)}
def load(name):return json.loads((ROOT/name).read_bytes())
def extract(path,names,env):
 tree=ast.parse(path.read_bytes());nodes=[n for n in tree.body if isinstance(n,(ast.ClassDef,ast.FunctionDef))and n.name in names];assert len(nodes)==len(names);exec(compile(ast.Module(body=nodes,type_ignores=[]),str(path),'exec'),env)
started=datetime.datetime.now(datetime.timezone.utc).isoformat();lp=ROOT/'evidence/raw/calibration.jsonl'
with lp.open('rb')as f:observed=os.fstat(f.fileno());raw=f.read(observed.st_size)
end=raw.rfind(b'\n')+1;prefix=raw[:end];records=[json.loads(x)for x in prefix.splitlines()];config=load('config/campaign.json');order=load('evidence/orders/calibration.json');binding=load('python/calibration_epoch_binding.json');original=load(binding['original_binding_ref']['path']);runtime=load('python/calibration_epoch_runtime_binding.json');manifest=load(runtime['original_epoch_manifest_ref']['path']);index=load(manifest['deployment_index_ref']['path']);historical=set(original['charged_attempt_ids'])
env={'Counter':collections.Counter};controller=ROOT/'python/controller.py';adapter=ROOT/binding['adapter_ref']['path'];assert ref(adapter)==binding['adapter_ref'];extract(controller,{'CellState','cell_terminal_states'},env);extract(adapter,{'derive_current_ids'},env);env['need']=lambda ok,code:None if ok else (_ for _ in()).throw(ValueError(code))
# derive_current_ids refuses unresolved suffixes. Preserve any pending prefix as
# explicitly unclassified rather than dropping the row or inventing eligibility.
current=env['derive_current_ids'](records,index,order,historical)
definition=dict(config['blocks']['calibration']);definition['approved_cell_caps']={'Q3-sf1-m3072-n1':9}
states=env['cell_terminal_states'](definition,order,records,current)
carried={v['cell_id']:v for v in original['complete_cells']}
for cid,row in states.items():
 state=env['CellState'](definition,[x for x in records if x['cell_id']==cid],current,cell_id=cid);row.update({'current_conditioning_streak':state.conditioned,'current_process_uuid':state.process_id,'cap':state.definition['cap'],'pending_attempt_ids':state.pending,'current_runtime_retained':state.retained,'historical_carried_complete':cid in carried})
 if cid in carried:row['terminal_status']='COMPLETE_CARRIED_ORIGINAL_PROOF';row['historical_eligible_attempt_ids']=carried[cid]['eligible_attempt_ids']
counts=collections.Counter(x['record_type']for x in records);statuses=collections.Counter(x['terminal_status']for x in states.values());cohorts=collections.Counter(x.get('cohort','ABSENT')for x in records if x['record_type']=='OUTCOME'and x['attempt_id']in current)
compressed=gzip.compress(prefix,mtime=0)
with (HERE/'calibration-prefix.jsonl.gz').open('xb')as f:f.write(compressed);f.flush();os.fsync(f.fileno())
result={'schema_version':1,'status':'IMMUTABLE_COMPLETE_PREFIX_COVERAGE_CHECKPOINT_NOT_GATE_ADMISSION','observed_at_utc':started,'completed_at_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'live_ledger_observed_bytes':observed.st_size,'complete_prefix':{'original_path':'evidence/raw/calibration.jsonl','bytes':len(prefix),'sha256':sha(prefix),'rows':len(records),'compressed_snapshot_ref':ref(HERE/'calibration-prefix.jsonl.gz'),'trailing_incomplete_bytes_excluded':len(raw)-end},'source_refs':[ref(controller),ref(adapter),ref(ROOT/'python/calibration_epoch_admission.py'),ref(ROOT/'config/campaign.json'),ref(ROOT/'evidence/orders/calibration.json'),ref(ROOT/binding['original_binding_ref']['path']),ref(ROOT/manifest['deployment_index_ref']['path']),ref(ROOT/'python/calibration_epoch_runtime_binding.json')],'record_counts':dict(counts),'cell_status_counts':dict(statuses),'current_runtime_outcome_cohort_counts':dict(cohorts),'current_runtime_terminal_attempts':len(current),'historical_charged_attempts':len(historical),'required_cells':len(order),'required_conditioning_per_process':2,'required_retained_per_cell':3,'cells':states,'limits':['Prefix only: live ledger may append after observation.','Installed CellState/terminal-state/derive_current_ids exact AST bodies executed; existing admitted historical binding projected, full source/admission/remote proofs not rerun.','Historical carried complete cells and current runtime retained are distinct; all dispatches remain charged.','No whole calibration or platform gate marked passed; no SDK, ACK, gate or source mutation.']}
with (HERE/'checkpoint.json').open('x')as f:json.dump(result,f,sort_keys=True,indent=2);f.write('\n');f.flush();os.fsync(f.fileno())
print(json.dumps({'checkpoint_ref':ref(HERE/'checkpoint.json'),'counts':dict(counts),'cell_status_counts':dict(statuses),'current_terminal_attempts':len(current),'focus':states['Q6-sf2-m6144-n1']},sort_keys=True))
