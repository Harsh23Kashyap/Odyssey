"""Fixed standby compiler union: minimum estimated deficit subset, no query admission."""
import argparse,hashlib,importlib.util,json,os,re,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2]
LIB='evidence/qualification/compiler-cache-gzip-continuation-candidate-v4/continue_cache.py';LIB_SHA='cc736c847db24c2abec551d4beb84768587f182c0f22feaa289c40e36a3c9b80'
METADATA=[('evidence/qualification/standby-historical-target-metadata-scan-v1/candidates.json','4cac0aaa49d96294e5190074f7c1ccbd0e04c425b40dfd4ab4b4fbc5a43321a6'),('evidence/qualification/standby-project-target-metadata-v1/candidates.json','05ede589854c5a508874cd577dc1daeed0d20c3632d08695e983fa16ce9d211e')]
MAX_FILES=3440;MAX_ALLOCATED=717291520;MAX_LOGICAL=16*1024**3;FLOOR=48*1024**3;TX='evidence/qualification/standby-compiler-gzip-transactions'
def need(v,c):
 if not v:raise ValueError(c)
def enc(v):return(json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()
def digest(p):
 h=hashlib.sha256()
 with p.open('rb')as f:
  while b:=f.read(1024**2):h.update(b)
 return h.hexdigest()
def deps(root):
 p=root/LIB
 for x in(p,*p.parents):need(not x.is_symlink(),'LIB_SYMLINK')
 need(digest(p)==LIB_SHA,'LIB_PIN');s=importlib.util.spec_from_file_location('frozen_bounded_gzip_v4',p);v=importlib.util.module_from_spec(s);s.loader.exec_module(v);m,g,old,ops=v.deps(root);return m,g,v,old,ops
def ref(root,m,path):return m.reference(root,m.safe(root,path))
def doc(root,m,r):return json.loads(m.checked(root,r))
def free(root):
 s=os.statvfs(root);return s.f_bavail*s.f_frsize

def normal(row):
 st=dict(row['stat']);need(st.pop('nlink',None)==1,'METADATA_SINGLE_LINK');st['mode']&=0o7777;return st

def recorded_identity_equal(g,actual,entry):
 expected=normal(entry)
 if 'gid'not in expected:
  origin=entry.get('metadata_manifest_ref',{});need(origin.get('path')==METADATA[1][0]and origin.get('sha256')==METADATA[1][1],'GID_ABSENCE_NOT_AUTHORIZED');need(set(actual)-set(expected)=={'gid'}and not set(expected)-set(actual),'RECORDED_METADATA_KEYS')
 else:need(set(actual)==set(expected),'RECORDED_METADATA_KEYS')
 # Existing allocated_bytes gauge semantics unchanged. No other field omitted.
 return g.identity_equal({k:actual[k]for k in expected},expected)

def metadata(root,m):
 manifests=[];candidates={};context={};excluded={};protected={}
 for path,sha in METADATA:
  r=ref(root,m,path);need(r['sha256']==sha,'FIXED_METADATA_PIN');d=doc(root,m,r);manifests.append(r);need(len(d['selection'])==d['selected_count'],'METADATA_COUNT')
  for row in d['selection']:
   p=Path(row['path']);need(p.suffix in('.rlib','.rmeta','.o')and normal(row)['flags']==0,'NONEXEC_COMPILER_METADATA');need(row['path']not in candidates,'DUPLICATE_UNION_PATH');candidates[row['path']]=dict(row,metadata_manifest_ref=r)
  for r in d.get('source_build_gate_metadata_refs',[])+d.get('excluded_population_refs',[])+d.get('exclusion_metadata_refs',[]):need(context.setdefault(r['path'],r)==r,'CONFLICTING_CONTEXT_REF')
 need(len(candidates)<=MAX_FILES and sum(r['stat']['allocated_bytes']for r in candidates.values())<=MAX_ALLOCATED and sum(r['stat']['bytes']for r in candidates.values())<=MAX_LOGICAL,'UNION_BOUND')
 for r in context.values():m.checked(root,r)
 for path,sha in [('evidence/qualification/compiler-cache-s3-actual-plan-v2/plan.json','22d491b681e6db738b108faade57fb15ded3672de9378e246bbd3e27c834f281'),('evidence/qualification/historical-additional-intermediate-eligibility-v1/manifest.json','1a51e88fd817c8ef3787289c5c741a7d8f527e10160d95a64f0fdbb7edcd95ae'),('evidence/qualification/historical-eight-intermediate-eligibility-v1/manifest.json','a6468f13a3a0f6179549feeeacf6945deb4f5c51f813057a9a66c70c846088a1')]:
  r=ref(root,m,path);need(r['sha256']==sha,'EXCLUDED_POPULATION_PIN');d=doc(root,m,r);context[path]=r
  for row in d.get('rows',d.get('selection',[])):excluded[row['path']]=row
  for pr in d.get('protected_refs',[]):need(protected.setdefault(pr['path'],pr)==pr,'CONFLICTING_PROTECTED_REF')
  if d.get('protected_review_ref'):
   pr=d['protected_review_ref'];context[pr['path']]=pr
   for x in doc(root,m,pr)['protected_refs']:need(protected.setdefault(x['path'],x)==x,'CONFLICTING_PROTECTED_REF')
 need(len(protected)>=135,'COMPLETE_PROTECTED_CONTEXT');return manifests,candidates,list(context.values()),list(protected.values()),excluded

def exclusions(root,m,protected,excluded):
 names,ids=m.excluded_metadata(root,protected)
 for row in excluded.values():names.add(m.safe(root,row['path']));ids.add((row['stat']['dev'],row['stat']['inode']))
 return names,ids

def choose(observations,free_bytes,margin):
 need(type(margin)is int and 0<margin<=160*1024**2,'EXPLICIT_MARGIN');required=max(0,FLOOR+margin-free_bytes);ranked=sorted(observations,key=lambda r:(-r['stat']['allocated_bytes'],r['path']));selected=[];total=0
 if not required:return selected,required,total
 for r in ranked:
  if total>=required:break
  selected.append(r);total+=r['stat']['allocated_bytes']
 need(total>=required and total<=MAX_ALLOCATED and len(selected)<=MAX_FILES,'INSUFFICIENT_OR_EXCESS_STANDBY_ALLOCATION_ESTIMATE');return selected,required,total

def prepare_locked(root,margin,producer):
 m,g,v,old,ops=deps(root);manifests,candidates,context,protected,excluded=metadata(root,m);source=m.source_authority(root);m.protected(root,protected,'evidence/control/stop-resumed.json');names,ids=exclusions(root,m,protected,excluded);observations=[]
 for path,entry in candidates.items():
  p=m.safe(root,path);st=m.metadata(p);need(recorded_identity_equal(g,st,entry)and st['flags']==0 and p not in names and(st['dev'],st['inode'])not in ids,'CURRENT_ELIGIBILITY_OR_PROTECTED');observations.append({'path':path,'stat':st,'metadata_manifest_ref':entry['metadata_manifest_ref'],'historical_gid_status':'RECORDED'if'gid'in entry['stat']else'NOT_RECORDED'})
 measured=free(root);selected,required,estimated=choose(observations,measured,margin)
 if not selected:return {'status':'NO_ADDITIONAL_STANDBY_REQUIRED','observed_free_bytes':measured,'floor_bytes':FLOOR,'margin_bytes':margin,'rows':[]}
 need(sum(r['stat']['bytes']for r in selected)<=MAX_LOGICAL,'LOGICAL_BOUND');g.quiet_batched([m.safe(root,r['path'])for r in selected]);rows=[]
 for row in selected:
  p=m.safe(root,row['path']);need(g.identity_equal(m.metadata(p),row['stat']),'PRE_HASH_IDENTITY');sha=digest(p);need(g.identity_equal(m.metadata(p),row['stat']),'POST_HASH_IDENTITY');rows.append(dict(row,bytes=row['stat']['bytes'],sha256=sha))
 need(m.source_authority(root)==source,'SOURCE_CHANGED');m.protected(root,protected,'evidence/control/stop-resumed.json');return {'schema':'EXACT_STANDBY_SUBSET_GZIP_PLAN_V1','tool_ref':m.reference(root,Path(__file__).resolve()),'lib_ref':ref(root,m,LIB),'metadata_refs':manifests,'context_refs':context,'protected_refs':protected,'source_freeze_sha256':source,'observed_free_bytes':measured,'floor_bytes':FLOOR,'margin_bytes':margin,'required_estimated_allocated_bytes':required,'selected_estimated_allocated_bytes':estimated,'allocation_is_not_net_free':True,'observations':observations,'rows':rows,'preparation_action_id':producer,'not_preserve_or_reclaim_authority':True}

def validate_plan(root,m,g,plan,full):
 manifests,candidates,context,protected,excluded=metadata(root,m);need(plan.get('schema')=='EXACT_STANDBY_SUBSET_GZIP_PLAN_V1'and plan['tool_ref']==m.reference(root,Path(__file__).resolve())and plan['lib_ref']==ref(root,m,LIB)and plan['metadata_refs']==manifests and plan['context_refs']==context and plan['protected_refs']==protected,'EXACT_STANDBY_AUTHORITY');obs=plan['observations'];need(len(obs)==len(candidates)and {r['path']for r in obs}==set(candidates),'FULL_OBSERVATION_VECTOR')
 for r in obs:need(r.get('metadata_manifest_ref')==candidates[r['path']]['metadata_manifest_ref']and r.get('historical_gid_status')==('RECORDED'if'gid'in candidates[r['path']]['stat']else'NOT_RECORDED'),'OBSERVATION_GID_PROVENANCE');need(recorded_identity_equal(g,r['stat'],candidates[r['path']])and type(r['stat']['allocated_bytes'])is int and r['stat']['allocated_bytes']>=0,'OBSERVATION_METADATA')
 selected,required,estimated=choose(obs,plan['observed_free_bytes'],plan['margin_bytes']);need(plan['floor_bytes']==FLOOR and plan['required_estimated_allocated_bytes']==required and plan['selected_estimated_allocated_bytes']==estimated and plan['allocation_is_not_net_free']is True and selected and len(plan['rows'])==len(selected)and sum(r['bytes']for r in plan['rows'])<=MAX_LOGICAL,'EXACT_DEFICIT_SELECTION');names,ids=exclusions(root,m,protected,excluded)
 for chosen,row in zip(selected,plan['rows']):
  need({k:row[k]for k in chosen}==chosen and row['bytes']==chosen['stat']['bytes']and re.fullmatch('[0-9a-f]{64}',row['sha256']),'ROW_BINDING');p=m.safe(root,row['path']);st=m.metadata(p);need(p not in names and(st['dev'],st['inode'])not in ids and g.identity_equal(st,row['stat']),'CURRENT_SELECTED_ELIGIBILITY')
  if full:need(digest(p)==row['sha256']and g.identity_equal(m.metadata(p),row['stat']),'FRESH_SELECTED_BODY')
 m.protected(root,protected,'evidence/control/stop-resumed.json')
 if full:need(m.source_authority(root)==plan['source_freeze_sha256'],'SOURCE');g.quiet_batched([m.safe(root,r['path'])for r in plan['rows']])
 return plan['rows']

def native_action(root,m,r):
 t=doc(root,m,r);aid=t.get('action_id','');need(re.fullmatch('[0-9a-f]{32}',aid)and r['path']==f'evidence/actions/{aid}/terminal.json','ACTION_PATH');s=doc(root,m,ref(root,m,f'evidence/actions/{aid}/started.json'));need(t.get('schema_version')==3 and t.get('status')=='SUCCEEDED'and t.get('exit_code')==0 and t.get('operation')=='engineering-command'and t.get('cwd')==str(root)and s.get('status')=='STARTED'and all(s[k]==t[k]for k in ('schema_version','action_id','operation','cwd','argv','inputs','started_utc_ns'))and t['completed_utc_ns']>=t['started_utc_ns'],'NATIVE_SUCCESS_JOIN');return t

def prepare_authority(root,m,plan,pr,review):
 need(review.get('tool_ref')==m.reference(root,Path(__file__).resolve())and review.get('plan_ref')==pr,'EXACT_ROOT_TOOL_PLAN');t=native_action(root,m,review['plan_action_terminal_ref']);need(t['action_id']==plan['preparation_action_id']and pr in t.get('outputs',[]),'GENUINE_PREPARED_PLAN_OUTPUT');need(t['argv']==[t['argv'][0],str(Path(__file__).resolve()),'--root',str(root),'--prepare-plan',pr['path'],'--margin-bytes',str(plan['margin_bytes'])],'PREPARATION_ARGV');need(t['inputs']==[{'path':str(Path(__file__).resolve()),'sha256':digest(Path(__file__))},{'path':str(root/LIB),'sha256':LIB_SHA},*({'path':str(root/p),'sha256':h}for p,h in METADATA)],'PREPARATION_SOURCE_INPUTS')

def new_tx(root,m,name):
 need(str(Path(name).parent)==TX,'NEW_TX_SCOPE');p=m.safe(root,name);p.mkdir(parents=True,exist_ok=False);m.fsync(p.parent);return p

def preserve(root,plan,pr,review,txname):
 m,g,v,old,ops=deps(root);need(review.get('status')=='ROOT_APPROVED_EXACT_STANDBY_SUBSET_PRESERVE','PRESERVE_ROOT_REVIEW');prepare_authority(root,m,plan,pr,review)
 with m.native_lock(root):
  rows=validate_plan(root,m,g,plan,True);tx=new_tx(root,m,txname);m.create(tx/'INTENT.json',{'operation':'EXACT_STANDBY_SUBSET_PRESERVE','plan_ref':pr,'review':review});budget=ops.Budget(6*len(rows));proofs=[]
  try:
   m.create(tx/'IDENTITY.STARTED.json',{'operation':'STS_ACCOUNT_CHECK'});s3,identity=m.clients();need(identity.get('account')==m.ACCOUNT,'ACCOUNT');m.create(tx/'IDENTITY.OUTCOME.json',{'status':'SUCCEEDED','identity':identity})
   for i,row in enumerate(rows):
    p=m.safe(root,row['path']);m.protected(root,plan['protected_refs'],'evidence/control/stop-resumed.json');m.quiet([p]);need(g.identity_equal(m.metadata(p),row['stat']),'ORIGINAL_STAT');m.create(tx/f'{i}.STARTED.json',row);spool=tx/f'{i}.gz';e=g.compress_one(root,m,row,spool);remote={'bucket':m.BUCKET,'key':m.PREFIX+'gzip-v1/'+row['sha256']+'/'+e['sha256']+'.gz','bytes':e['bytes'],'sha256':e['sha256']};presult=ops.transfer(s3,m,g,old,row,spool,remote,i,tx,root,budget);need(g.identity_equal(m.metadata(p),row['stat'])and digest(p)==row['sha256']and g.identity_equal(m.metadata(p),row['stat']),'ORIGINAL_POST_GET');need(spool.stat().st_size==e['bytes']and digest(spool)==e['sha256'],'SPOOL_CHANGED');presult.update(path=row['path'],encoding=e,allocation_after_get=g.allocation_observation(row,m.metadata(p)),metric_scope='HOST_CACHE_PRESERVATION_NOT_QUERY');v.fresh_valid(m,row,presult);entry={'index':i,'proof':presult,'proof_origin':{'kind':'FRESH_BOUNDED_HOST_TRANSFER','fresh_transfer_performed':True,'timing_origin':'CURRENT_EXPLICIT_S3_ATTEMPTS_ONLY'}};m.create(tx/f'{i}.DONE.json',entry);proofs.append(entry);spool.unlink();m.fsync(tx);m.create(tx/f'{i}.SPOOL_REMOVED.json',{'encoded_sha256':e['sha256']})
   metadata(root,m);m.protected(root,plan['protected_refs'],'evidence/control/stop-resumed.json');need(m.source_authority(root)==plan['source_freeze_sha256'],'POST_SOURCE');m.create(tx/'TERMINAL.json',{'status':'ALL_SELECTED_STANDBY_ORIGINALS_FULL_GZIP_GET_PROVEN_NO_RECLAIM','files':len(rows),'proofs':proofs,'plan_ref':pr,'s3_object_operations':budget.used,'maximum_s3_object_operations':6*len(rows),'aws_identity':identity});return len(rows)
  except BaseException as error:
   m.create(tx/'FAILED.json',{'status':'FAILED_ORIGINALS_AND_SPOOLS_RETAINED_MANUAL_REVIEW','error_type':type(error).__name__,'s3_object_operations':budget.used})
   if(tx/'IDENTITY.STARTED.json').exists()and not(tx/'IDENTITY.OUTCOME.json').exists():m.create(tx/'IDENTITY.OUTCOME.json',{'status':'FAILED','error_type':type(error).__name__,'request_id':None,'request_id_available':False})
   if isinstance(error,Exception):raise old.ContinuationFailure(type(error).__name__)from None
   raise

def preserve_command(root,pr,rr,tx,python):return[python,str(Path(__file__).resolve()),'--root',str(root),'--plan-ref',enc(pr).decode().strip(),'--review-ref',enc(rr).decode().strip(),'--preserve','--transaction-relative',tx]
def preserve_inputs(root,pr,rr):return[{'path':str(Path(__file__).resolve()),'sha256':digest(Path(__file__))},{'path':str(root/LIB),'sha256':LIB_SHA},{'path':str(root/pr['path']),'sha256':pr['sha256']},{'path':str(root/rr['path']),'sha256':rr['sha256']}]

def validate_proof(root,m,g,v,plan,pr,pref,review):
 need(review.get('status')=='ROOT_APPROVED_EXACT_STANDBY_SUBSET_RECLAIM'and review.get('preservation_terminal_ref')==pref,'DISTINCT_RECLAIM_REVIEW');prepare_authority(root,m,plan,pr,review);rr=review['preserve_review_ref'];preserve_review=doc(root,m,rr);need(preserve_review.get('status')=='ROOT_APPROVED_EXACT_STANDBY_SUBSET_PRESERVE','ORIGINAL_PRESERVE_REVIEW');prepare_authority(root,m,plan,pr,preserve_review);t=native_action(root,m,review['preservation_action_terminal_ref']);tx=str(Path(pref['path']).parent);need(str(Path(tx).parent)==TX and t['argv']==preserve_command(root,pr,rr,tx,t['argv'][0])and t['inputs']==preserve_inputs(root,pr,rr)and pref in t.get('outputs',[]),'PRESERVE_NATIVE_AUTHORITY');terminal=doc(root,m,pref);rows=plan['rows'];need(terminal.get('status')=='ALL_SELECTED_STANDBY_ORIGINALS_FULL_GZIP_GET_PROVEN_NO_RECLAIM'and terminal.get('files')==len(rows)and len(terminal.get('proofs',[]))==len(rows)and terminal.get('plan_ref')==pr and terminal.get('maximum_s3_object_operations')==6*len(rows)and terminal.get('aws_identity',{}).get('account')==m.ACCOUNT,'ALL_SELECTED_PROOFS');need(doc(root,m,ref(root,m,tx+'/INTENT.json'))=={'operation':'EXACT_STANDBY_SUBSET_PRESERVE','plan_ref':pr,'review':preserve_review},'INTENT_JOIN');serial=[]
 for i,(row,entry)in enumerate(zip(rows,terminal['proofs'])):
  need(entry.get('index')==i and entry['proof_origin']=={'kind':'FRESH_BOUNDED_HOST_TRANSFER','fresh_transfer_performed':True,'timing_origin':'CURRENT_EXPLICIT_S3_ATTEMPTS_ONLY'},'ENTRY_ORIGIN');v.fresh_valid(m,row,entry['proof']);serial.extend(v.validate_operations(root,m,entry,t['outputs'],tx))
  for name,value in[(f'{i}.STARTED.json',row),(f'{i}.DONE.json',entry),(f'{i}.SPOOL_REMOVED.json',{'encoded_sha256':entry['proof']['encoding']['sha256']})]:
   r=ref(root,m,tx+'/'+name);need(r in t['outputs']and doc(root,m,r)==value,'PERFILE_NATIVE_OUTPUT')
 for name,value in [('IDENTITY.STARTED.json',{'operation':'STS_ACCOUNT_CHECK'}),('IDENTITY.OUTCOME.json',{'status':'SUCCEEDED','identity':terminal['aws_identity']})]:
  r=ref(root,m,tx+'/'+name);need(r in t['outputs']and doc(root,m,r)==value,'IDENTITY_NATIVE_OUTPUT')
 need(serial==list(range(1,len(serial)+1))and len(serial)==terminal['s3_object_operations']<=6*len(rows),'GLOBAL_OPS');return rows

def reclaim(root,plan,pr,pref,review,txname):
 m,g,v,old,ops=deps(root);validate_proof(root,m,g,v,plan,pr,pref,review)
 with m.native_lock(root):
  rows=validate_plan(root,m,g,plan,True);tx=new_tx(root,m,txname);m.create(tx/'INTENT.json',{'operation':'DISTINCT_ROOT_REVIEWED_STANDBY_RECLAIM','plan_ref':pr,'review':review});before=free(root)
  try:
   for i,row in enumerate(rows):
    p=m.safe(root,row['path']);m.protected(root,plan['protected_refs'],'evidence/control/stop-resumed.json');m.quiet([p]);need(g.identity_equal(m.metadata(p),row['stat'])and digest(p)==row['sha256']and g.identity_equal(m.metadata(p),row['stat']),'FRESH_PREUNLINK');m.create(tx/f'{i}.STARTED.json',row);m.create(tx/f'{i}.ALLOCATION.json',g.allocation_observation(row,m.metadata(p)));m.quiet([p]);need(g.identity_equal(m.metadata(p),row['stat']),'IMMEDIATE_UNLINK');p.unlink();m.fsync(p.parent);m.create(tx/f'{i}.DONE.json',{'path':row['path'],'status':'FULLY_REMOTE_PROVEN_HOST_INTERMEDIATE_RECLAIMED'})
   metadata(root,m);m.protected(root,plan['protected_refs'],'evidence/control/stop-resumed.json');need(m.source_authority(root)==plan['source_freeze_sha256'],'POST_SOURCE');after=free(root);m.create(tx/'TERMINAL.json',{'status':'EXACT_STANDBY_RECLAIM_COMPLETE','files':len(rows),'free_before':before,'free_after':after,'dispatch_floor_met_observation':after>=FLOOR,'query_admission_granted':False})
  except BaseException as error:m.create(tx/'FAILED.json',{'status':'PARTIAL_RECLAIM_MANUAL_RECONCILIATION_NO_RESUME','error_type':type(error).__name__});raise

def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',type=Path,default=ROOT);p.add_argument('--prepare-plan');p.add_argument('--margin-bytes',type=int);p.add_argument('--plan-ref');p.add_argument('--review-ref');p.add_argument('--preservation-ref');p.add_argument('--transaction-relative');flags=p.add_mutually_exclusive_group();flags.add_argument('--preserve',action='store_true');flags.add_argument('--reclaim',action='store_true');a=p.parse_args();m,g,v,old,ops=deps(a.root);root=m.rootpath(a.root);sys.path.insert(0,str(root/'python'));from actions import run_action
 if a.prepare_plan:
  need(a.margin_bytes is not None and not a.plan_ref and not a.preserve and not a.reclaim,'PREPARE_ONLY');output=m.safe(root,a.prepare_plan);need(output.name=='plan.json'and output.is_relative_to(root/'evidence/qualification/standby-cache-subset-plans')and not output.parent.exists(),'NEW_PLAN_DIRECTORY');argv=[sys.executable,str(Path(__file__).resolve()),'--root',str(root),'--prepare-plan',a.prepare_plan,'--margin-bytes',str(a.margin_bytes)];ins=[Path(__file__).resolve(),root/LIB,*[root/x for x,h in METADATA]]
  def callback(directory):
   with m.native_lock(root):plan=prepare_locked(root,a.margin_bytes,Path(directory).name);output.parent.mkdir(parents=True,exist_ok=False);m.create(output,plan)
   return {'artifact_paths':[output],'plan_ref':m.reference(root,output),'sdk_calls':0}
 elif a.plan_ref:
  pr=json.loads(a.plan_ref);plan=doc(root,m,pr)
  if not a.preserve and not a.reclaim:validate_plan(root,m,g,plan,False);print('PLAN_METADATA_AND_PROTECTED_CHECKED_NO_SDK');return
  need(a.review_ref and a.transaction_relative,'REVIEW_AND_NEW_TX');rr=json.loads(a.review_ref);review=doc(root,m,rr)
  if a.preserve:
   argv=preserve_command(root,pr,rr,a.transaction_relative,sys.executable);ins=[Path(x['path'])for x in preserve_inputs(root,pr,rr)]
   def callback(directory):return {'files':preserve(root,plan,pr,review,a.transaction_relative),'artifact_paths':list((root/a.transaction_relative).glob('*.json'))}
  else:
   need(a.preservation_ref,'FULL_PROOF_REQUIRED');pref=json.loads(a.preservation_ref);argv=[sys.executable,str(Path(__file__).resolve()),*sys.argv[1:]];ins=[Path(__file__).resolve(),root/pr['path'],root/rr['path'],root/pref['path']]
   def callback(directory):
    reclaim(root,plan,pr,pref,review,a.transaction_relative);return {'status':'RECLAIM_COMPLETE','artifact_paths':list((root/a.transaction_relative).glob('*.json'))}
 else:raise ValueError('PLAN_OR_PREPARE_REQUIRED')
 receipt=run_action(root,'engineering-command',argv,callback,inputs=ins,why='Exact fixed standby compiler union deficit subset; plan or bounded S3 preservation or separately root-reviewed reclaim. No query admission.');print(json.dumps({'action_id':receipt['action_id'],'status':receipt['status']}))
if __name__=='__main__':main()
