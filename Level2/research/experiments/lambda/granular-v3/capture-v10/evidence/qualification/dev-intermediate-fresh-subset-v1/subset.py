"""Fresh untouched single-link subset; no old transaction resume or implicit approval."""
import argparse,hashlib,json,importlib.util,os,shutil,time,uuid
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];REPO=Path(__file__).resolve().parents[9];HERE=Path(__file__).resolve().parent
OLD='evidence/qualification/future-dev-intermediate-reclaim-v3/reclaim.py';OLD_SHA='e1e66143f0fcf80fcd89e329ea93fc3dc43062420310749c71a8424e3bbbb5f3'
CHECK='evidence/qualification/dev-intermediate-partial-reconciliation-v1/check.py';CHECK_SHA='9399fbd38ceb7887a7c63bde508069d8813253161856a3f9cceb9886aae258f7'
RECON='evidence/actions/5f7124d21a00491789228c0d73e225ca'
SUBJECTS='evidence/qualification/dev-intermediate-fresh-subset-subjects-v1'
RECON_SHA='8a668457d21bd61561f077b5de14405106a831e7e24db9589e34f03b04caab09'
def need(ok,why):
 if not ok:raise ValueError(why)
def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def encoded(value):return (json.dumps(value,sort_keys=True)+'\n').encode()
def ref(path):return {'path':str(path.relative_to(ROOT)),'bytes':path.stat().st_size,'sha256':sha(path)}
def load(name,rel,expected):
 path=ROOT/rel;need(not path.is_symlink()and sha(path)==expected,'PINNED_TOOL_CHANGED');s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
def modules():return load('subset_original',OLD,OLD_SHA),load('subset_recon',CHECK,CHECK_SHA)
def recon_receipt(m):
 d=m.clean_path(ROOT,RECON);need(m.sha(d/'terminal.json')==RECON_SHA,'EXACT_RECON_TERMINAL_CHANGED');terminal=json.loads((d/'terminal.json').read_bytes());started=json.loads((d/'command-started.json').read_bytes());exit=json.loads((d/'command-exit.json').read_bytes());need(terminal['status']=='SUCCEEDED'and exit['exit_code']==0 and terminal['argv']==started['argv']==exit['argv']and CHECK in terminal['argv'],'GENUINE_RECON_ACTION_REQUIRED');need(m.sha(d/'command.stdout.log')==exit['stdout_sha256']and m.sha(d/'command.stderr.log')==exit['stderr_sha256'],'RECON_LOG_CHANGED');result=json.loads((d/'command.stdout.log').read_bytes());need(result['status']=='READ_ONLY_PARTIAL_RECONCILIATION_CONSISTENT_NOT_RESUMED'and result['done_count']==486 and result['remaining_count']==4893 and result['new_unlinks']==0 and result['original_failure_preserved']is True,'RECON_SCOPE');return ref(d/'terminal.json')
def select(rows,count,identity):
 touched={tuple(row['stat'][:2])for row in rows[:count]};result=[]
 for row in rows[count:]:
  if tuple(row['stat'][:2])in touched:continue
  current=identity(row)
  need(current==row['stat'],'UNTOUCHED_FILE_IDENTITY_CHANGED')
  if current[6]==1:result.append(row)
 return result

def census(m,c,inventory,selection_ref=None):
 # Original reviewed census + exact verified oldprogress metadata, then at most
 # one hash-bound current selection document. No namespace blanket exemption.
 import inspect
 source=inspect.getsource(m.refuse_current_proof_references);known={str(m.clean_path(ROOT,c.TX+'/intent.json').resolve()):c.INTENT_SHA}
 for i,row in enumerate(inventory['eligible_files'][:486]):
  for suffix,value in [('started',row),('done',{'path':row['path'],'sha256':row['sha256']})]:known[str(m.clean_path(ROOT,c.TX+f'/{i:05d}-{suffix}.json').resolve())]=hashlib.sha256(encoded(value)).hexdigest()
 if selection_ref is not None:
  path=m.clean_path(ROOT,selection_ref['path']);need(ref(path)==selection_ref,'SELECTION_METADATA_CHANGED');known[str(path.resolve())]=selection_ref['sha256']
 marker='  original=ROOT/FIXED_INVENTORY_REL';need(source.count(marker)==1,'CENSUS_SHAPE_CHANGED');source=source.replace(marker,"  if str(file.resolve())in KNOWN:\n   need(sha(file)==KNOWN[str(file.resolve())],'EXACT_METADATA_CHANGED');continue\n"+marker);scope=dict(m.__dict__,KNOWN=known);exec(compile(source,'<finite-metadata-census>','exec'),scope);scope['refuse_current_proof_references'](REPO,inventory)
def prepared(m,c,selection_ref=None):
 receipt=recon_receipt(m)
 # Execute exact pinned checker code with independent globals and the same
 # census plus the one reviewed selection metadata ref, never mutate its module.
 import types
 globals_copy=dict(c.check.__globals__)
 globals_copy['check_census']=lambda repo,inventory,original:census(original,c,inventory,selection_ref)
 types.FunctionType(c.check.__code__,globals_copy,'read_only_reconciliation')()
 inventory=m.fixed_inventory(ROOT,ROOT/m.FIXED_INVENTORY_REL);names=m.tracked(REPO)
 def identity(row):
  path=m.validate_row(REPO,row,names);return m.identity(path)
 rows=select(inventory['eligible_files'],486,identity);need(bool(rows),'NO_ELIGIBLE_UNTOUCHED_SINGLE_LINK_FILES');return inventory,{'schema_version':1,'status':'FRESH_FIXED_SUBSET_NOT_APPROVED','selection_kind':'UNTOUCHED_ORIGINAL_INODE_GROUPS_NLINK1','original_inventory_sha256':m.FIXED_INVENTORY_SHA,'original_intent_sha256':c.INTENT_SHA,'reconciliation_terminal_ref':receipt,'tool_ref':ref(Path(__file__).resolve()),'eligible_files':rows,'protected_before':m.current_protected(ROOT),'worker_dispatch_floor_bytes':m.MIN_FREE,'metadata_reserve_bytes':m.RESTORE_METADATA_RESERVE}
def prepare(output):
 m,c=modules();from actions import campaign_lock
 with campaign_lock(ROOT):
  m.restore_space_guard(shutil.disk_usage(ROOT).free,True);out=m.clean_path(ROOT,output);need(Path(output).is_relative_to(SUBJECTS)and not out.exists(),'NEW_SELECTION_NAMESPACE_REQUIRED');inventory,document=prepared(m,c);census(m,c,inventory);need(len(encoded(document))<=4*1024**2,'SELECTION_METADATA_CAP');m.restore_space_guard(shutil.disk_usage(ROOT).free,True);m.durable(out,document);return {'status':'FRESH_SUBSET_PREPARED_NOT_APPLIED','selection_ref':ref(out),'files':len(document['eligible_files']),'logical_bytes':sum(r['stat'][2]for r in document['eligible_files'])}
def apply(path,digest,review_path):
 m,c=modules();from actions import campaign_lock
 with campaign_lock(ROOT):
  selected=m.clean_path(ROOT,path);need(Path(path).is_relative_to(SUBJECTS)and sha(selected)==digest,'SELECTION_SCOPE_CHANGED');document=json.loads(selected.read_bytes());review_file=m.clean_path(ROOT,review_path);review=json.loads(review_file.read_bytes());need(review.get('status')=='ROOT_APPROVED_EXACT_DEV_INTERMEDIATE_FRESH_SUBSET_UNLINK'and review.get('selection_ref')==ref(selected)and review.get('tool_ref')==ref(Path(__file__).resolve())and review.get('restore_headroom_only')is True and review.get('worker_dispatch_floor_bytes')==m.MIN_FREE and review.get('metadata_reserve_bytes')==m.RESTORE_METADATA_RESERVE,'EXACT_NEW_ROOT_REVIEW_REQUIRED');inventory,fresh=prepared(m,c,ref(selected));need(fresh==document,'FRESH_SUBSET_OR_PROTECTED_CONTEXT_CHANGED');census(m,c,inventory,ref(selected));m.restore_space_guard(shutil.disk_usage(ROOT).free,True)
  folder=HERE/'transactions';need(not folder.exists()or all((p/'terminal.json').is_file()for p in folder.iterdir()),'UNFINISHED_NEW_TRANSACTION');directory=folder/uuid.uuid4().hex;before=document['protected_before'];m.durable(directory/'intent.json',{'status':'STARTED','selection_ref':ref(selected),'review_ref':ref(review_file),'protected_before':before,'free_before':shutil.disk_usage(ROOT).free});names=m.tracked(REPO)
  try:
   for i,row in enumerate(document['eligible_files']):
    m.restore_space_guard(shutil.disk_usage(ROOT).free,True);m.live_compile();target=m.validate_row(REPO,row,names);need(m.identity(target)[6]==1,'NLINK1_REQUIRED');m.durable(directory/f'{i:05d}-started.json',row);m.live_compile();target=m.validate_row(REPO,row,names);need(m.identity(target)[6]==1,'FINAL_NLINK1_REQUIRED');target.unlink();fd=os.open(target.parent,os.O_RDONLY)
    try:os.fsync(fd)
    finally:os.close(fd)
    m.durable(directory/f'{i:05d}-done.json',{'path':row['path'],'sha256':row['sha256']})
   need(m.current_protected(ROOT)==before,'PROTECTED_CONTEXT_CHANGED');free=shutil.disk_usage(ROOT).free;ok=free>=m.MIN_FREE;m.durable(directory/'terminal.json',{'status':'COMPLETE'if ok else'INCOMPLETE_HEADROOM_REQUIRES_REVIEW','protected_unchanged':True,'free_after':free,'dispatch_admitted':False});need(ok,'UNCHANGED_WORKER_FLOOR_NOT_RESTORED')
  except BaseException as e:m.durable(directory/'failure.json',{'status':'FAILED_REQUIRES_MANUAL_RECONCILIATION','type':type(e).__name__,'message':str(e)});raise
  return {'status':'COMPLETE_LOCAL_RECLAIM_NOT_DISPATCH_ADMISSION','transaction':str(directory.relative_to(ROOT))}
if __name__=='__main__':
 import sys
 sys.path.insert(0,str(ROOT/'python'))
 p=argparse.ArgumentParser();p.add_argument('--prepare',action='store_true');p.add_argument('--output');p.add_argument('--apply',action='store_true');p.add_argument('--selection');p.add_argument('--selection-sha256');p.add_argument('--review');a=p.parse_args();need(a.prepare!=a.apply,'EXACT_MODE_REQUIRED')
 if a.prepare:need(a.output and not any([a.selection,a.selection_sha256,a.review]),'PREPARE_ARGUMENTS');result=prepare(a.output)
 else:need(a.selection and a.selection_sha256 and a.review and not a.output,'APPLY_ARGUMENTS');result=apply(a.selection,a.selection_sha256,a.review)
 print(json.dumps(result,sort_keys=True,indent=2))
