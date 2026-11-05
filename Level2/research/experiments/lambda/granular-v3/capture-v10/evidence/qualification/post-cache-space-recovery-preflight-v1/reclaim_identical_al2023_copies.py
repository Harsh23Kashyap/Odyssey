"""Remove nine exact redundant local image copies, retaining complete verified bytes locally."""
import hashlib,json,os,shutil,stat
from pathlib import Path
ROOT=Path.cwd();HERE=Path(__file__).resolve().parent
SHA='36074d65f9fc0e374385509d21ec732c3f56fe08aa38de5943e313ba32faf091'
def digest(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for b in iter(lambda:f.read(1048576),b''):h.update(b)
 return h.hexdigest()
def checked(row):
 p=ROOT/row['path'];at=ROOT
 for x in Path(row['path']).parts:
  at=at/x
  if at.is_symlink():raise ValueError('SYMLINK')
 s=p.stat()
 if not stat.S_ISREG(s.st_mode) or s.st_nlink!=1 or (s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns)!=(row['device'],row['inode'],row['bytes'],row['mtime_ns']) or digest(p)!=SHA:raise ValueError('IDENTITY')
 return p,s
p=HERE/'al2023-duplicate-cleanup-proposal-v1.json';d=json.loads(p.read_text());freeze=ROOT/'evidence/source/freeze.json'
if digest(freeze)!=d['current_source_freeze_sha256']:raise ValueError('FREEZE_DRIFT')
frozen={r['path'] for r in json.loads(freeze.read_text())['artifacts']};rows=d['candidates'];keep=d['keep_local_path']
if len(rows)!=10 or len({r['path'] for r in rows})!=10 or sum(r['path']==keep for r in rows)!=1:raise ValueError('CANDIDATES')
proof=ROOT/d['remote_full_get_proof']['path']
if digest(proof)!=d['remote_full_get_proof']['sha256']:raise ValueError('REMOTE_PROOF_DRIFT')
opened=[]
for r in rows:
 if r['path'] in frozen or 'reserve' in r['path'].casefold() or not r['path'].startswith('evidence/qualification/platform-group-allocation-v1/al2023-analysis/'):raise ValueError('PROTECTED')
 p,s=checked(r);opened.append((r,p,s))
receipt=HERE/'al2023-duplicate-cleanup-execution-v1';receipt.mkdir(exist_ok=False)
def record(name,value):
 with (receipt/name).open('x') as f:json.dump(value,f,indent=2);f.write('\n');f.flush();os.fsync(f.fileno())
record('STARTED.json',{'root_review':'Exactnine redundant copies reviewed, complete identical canonical local image retained and prior fullS3proof pinned. User authorized boundedcache storage.','proposal_sha256':digest(HERE/'al2023-duplicate-cleanup-proposal-v1.json'),'free_before':shutil.disk_usage(ROOT).free})
for i,(r,p,s) in enumerate(opened):
 if r['path']==keep:continue
 if digest(ROOT/keep)!=SHA:raise ValueError('RETAINED_COPY_DRIFT')
 actual=p.stat()
 if (actual.st_dev,actual.st_ino,actual.st_size,actual.st_mtime_ns)!=(s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns):raise ValueError('LATE_DRIFT')
 record(str(i)+'-INTENT.json',r);p.unlink();record(str(i)+'-DONE.json',{'path':r['path'],'status':'REDUNDANT_COPY_REMOVED'})
record('terminal.json',{'status':'NINE_IDENTICAL_COPIES_REMOVED_ONE_FULL_COPY_RETAINED','retained':keep,'sha256':digest(ROOT/keep),'free_after':shutil.disk_usage(ROOT).free,'floor_unchanged':48*1024**3})
print('NINE_IDENTICAL_COPIES_REMOVED_ONE_FULL_COPY_RETAINED')
