"""Read-only fixed debug-cache selection; outputs a proposal, never unlinks."""
import argparse,hashlib,json,os,re,stat,subprocess,datetime
from pathlib import Path
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2];VERIFY='9719bcb75a4943fcb2aca8b0a20ec4a4';FREEZE='03ce4d2a44da9deacdf8cd571a3658bcfddbd048f5ce1e9b3a5c1ca77835ab25'
MAX_FILES=100000;MAX_TEXT=8*1024**3;MAX_ONE=64*1024**2
EXTENSIONS={'.json','.jsonl','.log','.md','.txt','.toml','.yaml','.yml','.py','.sh','.d'}
def need(v,c):
 if not v:raise ValueError(c)
def safe(root,name):
 p=Path(name);need(not p.is_absolute()and '..'not in p.parts,'PATH_SCOPE');q=root
 for n in p.parts:need('reserve'not in n.lower()and 'confirmation'not in n.lower(),'PROTECTED_DATA');q/=n;need(not q.is_symlink(),'SYMLINK')
 return q
def identity(p):
 s=p.lstat();need(stat.S_ISREG(s.st_mode),'NOT_REGULAR');return {k:getattr(s,'st_'+k)for k in ('dev','ino','mode','nlink','size','mtime_ns','ctime_ns') }|{'allocated_bytes':s.st_blocks*512}
def digest(p):
 h=hashlib.sha256()
 with p.open('rb')as f:
  for b in iter(lambda:f.read(1024**2),b''):h.update(b)
 return h.hexdigest()
def ref(root,p):return {'path':str(p.relative_to(root)),'bytes':p.stat().st_size,'sha256':digest(p)}
def quiet(root):
 ps=subprocess.run(['ps','-axo','pid,comm'],check=True,capture_output=True,text=True).stdout
 need(not any(any(x in line.lower()for x in ('/cargo','/rustc','rust-lld','/clang','/ld','/qemu'))for line in ps.splitlines()),'ACTIVE_BUILD_PROCESS')
 q=subprocess.run(['lsof','-nP','+D',str(root/'target/debug')],capture_output=True,text=True);need(q.returncode==1 and not q.stdout,'TARGET_OPEN_HANDLES_OR_LSOF_ERROR')
def discover(root,harnesses):
 out=[]
 for base,ds,fs in os.walk(safe(root,'target/debug'),followlinks=False):
  for n in ds:need(not(Path(base)/n).is_symlink(),'TARGET_ANCESTOR_SYMLINK')
  for n in fs:
   p=Path(base)/n;need(not p.is_symlink(),'TARGET_LEAF_SYMLINK');s=identity(p);relative=str(p.relative_to(root));kind=None
   if p.suffix in ('.rlib','.rmeta','.o')and not s['mode']&0o111:kind='REGENERABLE_COMPILER_INTERMEDIATE'
   elif relative in harnesses and s['mode']&0o111:
    with p.open('rb')as f:magic=f.read(4)
    if magic==bytes.fromhex('cffaedfe'):kind='ACTUAL_CARGO_DARWIN_TEST_HARNESS'
   if kind and s['nlink']==1:
    h=digest(p);need(identity(p)==s,'CHANGED_DURING_HASH');out.append({'path':relative,'sha256':h,'stat':s,'kind':kind})
 return out

def census(root,rows):
 """All ordinary evidence text + actual source metadata; no target bookkeeping."""
 bypath={x['path']:x for x in rows};bysha={x['sha256'] for x in rows};byn={}
 for row in rows:byn.setdefault(Path(row['path']).name,[]).append(row);excluded={};scanned=[];total=0
 scopes=('evidence','python','src','crates','tests','config','schemas','.cargo')
 for scope in scopes:
  for base,ds,fs in os.walk(root/scope,followlinks=False):
   ds[:]=[n for n in ds if not any(w in n.lower()for w in ('reserve','confirmation'))and n not in ('target','cargo-target','__pycache__','.git')]
   for n in ds:need(not(Path(base)/n).is_symlink(),'CENSUS_ANCESTOR_SYMLINK')
   for n in fs:
    p=Path(base)/n
    if p.suffix not in EXTENSIONS or any(w in n.lower()for w in ('reserve','confirmation')):continue
    need(not p.is_symlink(),'CENSUS_LEAF_SYMLINK');s=p.stat();need(s.st_size<=MAX_ONE,'TEXT_FILE_EXCEEDS_CENSUS_BOUND:'+str(p.relative_to(root)));total+=s.st_size;need(total<=MAX_TEXT and len(scanned)<MAX_FILES,'CENSUS_TOTAL_BOUND');raw=p.read_bytes();need(p.stat().st_size==s.st_size and p.stat().st_mtime_ns==s.st_mtime_ns,'CENSUS_CHANGED');scanned.append({'path':str(p.relative_to(root)),'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()})
    hashes=set(re.findall(rb'(?<![0-9a-f])[0-9a-f]{64}(?![0-9a-f])',raw));boundhash={x.decode()for x in hashes}&bysha
    text=raw.decode('utf8',errors='replace');mentions=set(re.findall(r'[A-Za-z0-9_.-]+',text)) & set(byn) if 'target/debug'in text else set()
    # A SHA occurrence is conservatively binding even if prose; a path-only
    # Running/log/depfile mention proves provenance but not a retained body.
    for row in rows:
     if row['sha256']in boundhash:excluded.setdefault(row['path'],[]).append(scanned[-1])
    if mentions and p.suffix=='.json':
     try:v=json.loads(text)
     except ValueError:continue
     def visit(x):
      if isinstance(x,dict):
       for k,y in x.items():
        if k in ('path','artifact_path','binary_path','executable_path')and isinstance(y,str):
         for name in mentions:
          for row in byn[name]:
           if y.endswith(row['path'])or y==row['path']:excluded.setdefault(row['path'],[]).append(scanned[-1])
        visit(y)
      elif isinstance(x,list):
       for y in x:visit(y)
     visit(v)
 return excluded,scanned,total

def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--build-action',required=True);p.add_argument('--output',required=True);a=p.parse_args();root=ROOT;out=safe(root,a.output);need(out.parent==HERE and out.name.endswith('.json')and not out.exists(),'EXCLUSIVE_SELECTION_OUTPUT');quiet(root)
 verify=root/'evidence/actions'/VERIFY/'terminal.json';v=json.loads(verify.read_bytes());need(v['status']=='SUCCEEDED'and v['exit_code']==0,'VERIFY_NOT_SUCCEEDED');need(digest(root/'evidence/source/freeze.json')==FREEZE,'FROZEN_SOURCE_CHANGED');need(re.fullmatch('[0-9a-f]{32}',a.build_action),'BUILD_ACTION_ID');build=root/'evidence/actions'/a.build_action/'terminal.json';b=json.loads(build.read_bytes());need(b['status']=='SUCCEEDED'and b['exit_code']==0 and b['operation']=='build','BUILD_NOT_SUCCEEDED')
 log=root/'evidence/actions'/VERIFY/'rust-tests.stderr.log';harnesses=set(re.findall(r'\((target/debug/deps/[^)]+)\)',log.read_text()));rows=discover(root,harnesses);before={x['path']:x['stat']for x in rows};excluded,scanned,total=census(root,rows)
 freeze=json.loads((root/'evidence/source/freeze.json').read_bytes());protected={x['path']for x in freeze['artifacts']}|{x['path']for x in v['outputs']+b['outputs']};eligible=[x for x in rows if x['path']not in excluded and x['path']not in protected]
 quiet(root)
 for row in rows:need(identity(root/row['path'])==before[row['path']],'SELECTION_CHANGED')
 value={'schema_version':1,'status':'PROPOSED_EXACT_REGENERABLE_CACHE_SELECTION_NOT_DELETE_APPROVAL','observed_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'tool_ref':ref(root,Path(__file__).resolve()),'verify_terminal_ref':ref(root,verify),'build_terminal_ref':ref(root,build),'source_freeze_ref':ref(root,root/'evidence/source/freeze.json'),'eligible_files':eligible,'eligible_count':len(eligible),'allocated_bytes_gross':sum(x['stat']['allocated_bytes']for x in eligible),'logical_bytes':sum(x['stat']['size']for x in eligible),'excluded_reference_files':excluded,'scanned_text_refs':scanned,'scanned_text_bytes':total,'all_candidates_identity_rechecked':True,'actual_delete_performed':False,'limits':['No safe deletion until separate independent exact selection/root approval and fresh protected-state/liveness revalidation.','Hash/path references conservatively excluded; no generic qualification namespace exemption.','Cargo-internal target/cargo-target bookkeeping excluded, protected reserve/confirmation never read.','Selected bytes are regenerable cache, not original scientific evidence; actual physical reclaim may differ.']}
 with out.open('x')as f:json.dump(value,f,sort_keys=True,indent=2);f.write('\n');f.flush();os.fsync(f.fileno())
 print(json.dumps(ref(root,out)))
if __name__=='__main__':main()
