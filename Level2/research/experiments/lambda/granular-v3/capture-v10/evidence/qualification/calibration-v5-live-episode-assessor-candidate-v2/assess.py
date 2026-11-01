"""Fixed episode read-only assessor. No imports of operational native modules."""
import argparse,ast,collections,datetime,gzip,hashlib,json,os,re
from pathlib import Path
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2]
TX='evidence/control/calibration-bounded-batch-v5/35bc6551fc38495fbd20ec366ac01bd9'
PINS={'python/controller.py': '9b75ca536d8f524139267d5e64b420710cbc41cb7ef39193a096e09a0b796c15', 'python/calibration_epoch_binding.json': 'b6c5896ebf96cb981668b3a45d14f59f3e17babbbba921a89c213d1b5ada8078', 'python/calibration_epoch_runtime_binding.json': '15315429e16621f07ee1284a37e5d9de20f8aa3c499764136fc99bd67b99210e', 'config/campaign.json': '68d26e8c6a005fe9054bf40c4bb4b0dccb923c082979c867f2401735563e43da', 'evidence/orders/calibration.json': '928ec441fc58e6fa49545aa7e1d0a3ed69bc58d1bbc0753c8c48d0c8b1baf839', 'evidence/control/calibration-bounded-batch-v5/35bc6551fc38495fbd20ec366ac01bd9/intent.json': '477d177d6a0490d386453c575635698f142ac4f63ffea2fdadd5f0c06bb7448b'}
FLAGS=('query_correct','trace_complete','archive_complete','collector_s3_capture_complete','platform_join_complete','identity_complete','cleanup_success','benchmark_eligible')
def need(v,c):
 if not v:raise ValueError(c)
def sha(b):return hashlib.sha256(b).hexdigest()
def safe(root,name):
 p=Path(name);need(not p.is_absolute()and '..'not in p.parts,'UNSAFE_PATH');need(not any('reserve'in x.lower()or'confirmation'in x.lower()for x in p.parts),'PROTECTED_PATH');q=root
 for part in p.parts:q=q/part;need(not q.is_symlink(),'SYMLINK')
 return q
def ref(root,p):b=p.read_bytes();return {'path':str(p.relative_to(root)),'bytes':len(b),'sha256':sha(b)}
def load(p):return json.loads(p.read_bytes())
def checked(root,v):p=safe(root,v['path']);need(ref(root,p)==v,'REFERENCE_CHANGED');return p
def extract(p,names,env):
 t=ast.parse(p.read_bytes());nodes=[n for n in t.body if isinstance(n,(ast.FunctionDef,ast.ClassDef))and n.name in names];need(len(nodes)==len(names),'NATIVE_AST_MISSING');exec(compile(ast.Module(body=nodes,type_ignores=[]),str(p),'exec'),env)
def carried_overlay(root,original,manifest,rows,raw,states):
 need(manifest.get('status')=='REVIEWED_CALIBRATION_EPOCH_ADMITTED','EPOCH_NOT_ADMITTED')
 prefix=original['prefix_ref'];need(sha(raw[:prefix['bytes']])==prefix['sha256'],'ORIGINAL_PROOF_PREFIX_CHANGED')
 for proof in original['proof_refs']:checked(root,proof)
 byid={x['attempt_id']:x for x in rows if x['record_type']=='OUTCOME'};dispatch={x['attempt_id']:x for x in rows if x['record_type']=='DISPATCH'};charged=set(original['charged_attempt_ids']);need(len(charged)==original['charged_dispatches'],'HISTORICAL_CHARGE_COUNT')
 scientific={k:dict(v)for k,v in states.items()};seen=set()
 for cell in original['complete_cells']:
  cid=cell['cell_id'];need(cid in scientific and cid not in seen,'CARRIED_CELL_SET');seen.add(cid);ids=cell['eligible_attempt_ids'];need(len(ids)==len(set(ids))and set(ids)<=charged and cell['retained']==3,'CARRIED_ELIGIBILITY')
  eligible=[]
  for aid in ids:
   need(aid in byid and aid in dispatch and byid[aid]['cell_id']==cid==dispatch[aid]['cell_id'],'CARRIED_ATTEMPT_JOIN');x=byid[aid];need(x['qualification']['benchmark_eligible']is True,'CARRIED_NOT_ELIGIBLE');eligible.append(x)
  need(sum(x.get('cohort')=='retained'for x in eligible)==3,'CARRIED_RETAINED_COUNT')
  scientific[cid].update(terminal_status='COMPLETE_CARRIED_ORIGINAL_PROOF',historical_eligible_attempt_ids=ids,historical_retained=3,current_projection_separate=True)
 return scientific
def assess(root,outerid,nativeid):
 tx=safe(root,TX);need((tx/'terminal.json').is_file(),'EPISODE_STILL_LIVE_NO_TERMINAL')
 terminal=load(tx/'terminal.json');need(terminal['status']=='COMPLETED'and terminal['error']is None and terminal['ack_removed']is True and terminal['stop_request_unchanged']is True,'NOT_SETTLED_CLEANLY')
 ackpath=safe(root,'evidence/control/stop-resumed.json');need(not ackpath.exists(),'ACK_STILL_PRESENT')
 
 for name,expected in PINS.items():need(sha(safe(root,name).read_bytes())==expected,'FIXED_EPISODE_OR_SOURCE_CHANGED')
 intent=load(tx/'intent.json');subject=intent['subject'];review=intent['actual_review'];need(subject['run_id']==Path(TX).name and sha((json.dumps(subject,sort_keys=True,indent=2)+'\n').encode())==intent['subject_sha256']==terminal['subject_sha256']==review['subject_sha256'],'SUBJECT_IDENTITY')
 need(review['status']=='ROOT_APPROVED_EXACT_BOUNDED_CALIBRATION_CLI_BATCH'and subject['max_new_attempts']==review['max_new_attempts'],'ACTUAL_REVIEW')
 for v in subject['context_refs']+[subject['runner_ref'],subject['conditions_ref'],subject['stop_request_ref'],review['independent_review_ref']]:checked(root,v)
 ack=load(tx/'ack-observed.json');need(ack['subject_sha256']==intent['subject_sha256']and ack['stop_request_sha256']==subject['stop_request_ref']['sha256'],'ACK_OBSERVED_IDENTITY')
 dirs=[];terms=[]
 for aid in (outerid,nativeid):
  need(re.fullmatch('[0-9a-f]{32}',aid),'ACTION_ID');d=safe(root,'evidence/actions/'+aid);t=load(d/'terminal.json');s=load(d/'started.json');need(t['action_id']==aid and t['status']=='SUCCEEDED'and t['exit_code']==0 and t['argv']==s['argv']and t['completed_utc_ns']>=s['started_utc_ns'],'ACTION_JOIN');dirs.append(d);terms.append(t)
 outer,native=terms;d=dirs[0];ce=load(d/'command-exit.json');cs=load(d/'command-started.json');need(ce['exit_code']==0 and ce['argv']==cs['argv']==outer['argv'],'COMMAND_JOIN')
 for name in ('stdout','stderr'):need(sha((d/('command.'+name+'.log')).read_bytes())==ce[name+'_sha256'],'LOG_CHANGED')
 stdout=[json.loads(x)for x in (d/'command.stdout.log').read_text().splitlines()if x.strip()];need(stdout[0]['action_id']==nativeid and stdout[0]['result']==native['result']and stdout[-1]==terminal,'OUTER_NATIVE_TRANSACTION_JOIN');need(native['argv'][-2:]==['--limit',str(subject['max_new_attempts'])]and 'calibration'in native['argv'],'NATIVE_COMMAND_SCOPE')
 live=safe(root,'evidence/raw/calibration.jsonl').read_bytes();lines=live.splitlines(keepends=True);h=hashlib.sha256();end=None
 for n,line in enumerate(lines):
  need(line.endswith(b'\n'),'TORN_LEDGER');h.update(line)
  if h.hexdigest()==terminal['after_ledger_sha256']:end=n+1;break
 need(end is not None,'TERMINAL_PREFIX_NOT_FOUND');raw=b''.join(lines[:end]);rows=[json.loads(x)for x in lines[:end]];ds=[x for x in rows if x['record_type']=='DISPATCH'];before=intent['before_dispatches'];need([x['attempt_id']for x in ds[:len(before)]]==before,'BEFORE_DISPATCH_SET');beforeids=set(before);first=next((i for i,x in enumerate(rows)if x['attempt_id']not in beforeids),len(rows));need(sha(b''.join(lines[:first]))==intent['before_ledger_sha256'],'BEFORE_PREFIX_CHANGED')
 new=[x['attempt_id']for x in ds[len(before):]];need(new==terminal['new_attempt_ids']and len(new)==len(set(new))<=subject['max_new_attempts'],'NEW_DISPATCH_SET');outcomes=[x for x in rows if x['record_type']in ('OUTCOME','RESOLUTION')];need(len({x['attempt_id']for x in outcomes})==len(outcomes)and {x['attempt_id']for x in outcomes}=={x['attempt_id']for x in ds},'PENDING_OR_DUPLICATE_TERMINAL');byid={x['attempt_id']:x for x in outcomes}
 for aid in new:
  x=byid[aid];need(x['record_type']=='OUTCOME'and all(x['qualification'][k]is True for k in FLAGS)and x['qualification']['qualification_errors']==[],'NEW_OUTCOME_NOT_ELIGIBLE')
 need(native['outputs']==[{'path':'evidence/raw/calibration.jsonl','bytes':len(raw),'sha256':sha(raw)}]and native['result']['new_attempts']==len(new),'NATIVE_OUTPUT_PREFIX')
 cfg=load(root/'config/campaign.json');order=load(root/'evidence/orders/calibration.json');binding=load(root/'python/calibration_epoch_binding.json');adapter=checked(root,binding['adapter_ref']);original=load(checked(root,binding['original_binding_ref']));runtime=load(root/'python/calibration_epoch_runtime_binding.json');manifest=load(checked(root,runtime['original_epoch_manifest_ref']));index=load(checked(root,manifest['deployment_index_ref']));env={'Counter':collections.Counter,'need':need};extract(root/'python/controller.py',{'CellState','cell_terminal_states'},env);extract(adapter,{'derive_current_ids'},env);current=env['derive_current_ids'](rows,index,order,set(original['charged_attempt_ids']));definition=dict(cfg['blocks']['calibration']);definition['approved_cell_caps']={'Q3-sf1-m3072-n1':9};states=env['cell_terminal_states'](definition,order,rows,current)
 for cid in states:
  state=env['CellState'](definition,[x for x in rows if x['cell_id']==cid],current,cell_id=cid);need(not state.pending and len(state.dispatches)<=state.definition['cap'],'CELL_PENDING_OR_CAP');states[cid]['charged_attempts']=len(state.dispatches);states[cid]['cap']=state.definition['cap']
 scientific=carried_overlay(root,original,manifest,rows,raw,states)
 return {'schema_version':1,'status':'VERIFIED_BOUNDED_EPISODE_ASSESSMENT_REQUIRES_INDEPENDENT_REVIEW_NOT_ADMISSION','observed_at_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'terminal_path':TX+'/terminal.json','terminal_sha256':ref(root,tx/'terminal.json')['sha256'],'counts':dict(collections.Counter(x['record_type']for x in rows)),'cell_charged_attempts':{k:v['charged_attempts']for k,v in states.items()},'new_attempt_ids':new,'outcomes':[{'attempt_id':aid,'qualification':byid[aid]['qualification']}for aid in new],'ack_removed':True,'original_stop_preserved':True,'next_batch_authorized':False,'native_result':native['result'],'current_runtime_only_cell_states':states,'scientific_cells_with_verified_bound_carry_overlay':scientific,'scientific_status_counts':dict(collections.Counter(x['terminal_status']for x in scientific.values())),'carried_original_cell_count':len(original['complete_cells']),'budget_scope':'All calibration dispatch charges/per-cell caps checked; no global/shared budget recomputation or admission claim','prefix':{'bytes':len(raw),'sha256':sha(raw),'rows':end},'evidence_refs':[ref(root,p)for p in [tx/'intent.json',tx/'terminal.json',tx/'ack-observed.json',dirs[0]/'terminal.json',dirs[0]/'command-exit.json',dirs[1]/'terminal.json']],'limits':['Native current-only CellState/derive_current_ids projection separate from proof-bound carried overlay; all original proof refs and exact historical prefix verified, not native replay or new epoch admission.','Eight saved qualification flags checked, not rederived from all local/remote bodies.','Prefix only; future ledger suffixes not frozen. No query or next-batch admission.']},raw
def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--outer-action',required=True);p.add_argument('--native-action',required=True);p.add_argument('--output',required=True);a=p.parse_args();out=safe(ROOT,a.output);need(out.is_relative_to(HERE)and not out.exists(),'NEW_ISOLATED_OUTPUT_REQUIRED');result,raw=assess(ROOT,a.outer_action,a.native_action);out.mkdir();(out/'calibration-prefix.jsonl.gz').write_bytes(gzip.compress(raw,mtime=0));(out/'episode-assessment.json').write_text(json.dumps(result,sort_keys=True,indent=2)+'\n');print(json.dumps(ref(ROOT,out/'episode-assessment.json')))
if __name__=='__main__':main()
