from pathlib import Path
import os,json,subprocess,hashlib,time
r=Path(__file__).resolve().parents[1];repo=r.parents[5];q=r/'Q/storage-round-git-checkpoint-v2';q.mkdir()
def git(*a,**kw):return subprocess.run(['git',*a],cwd=repo,check=True,**kw)
assert git('branch','--show-current',capture_output=True,text=True).stdout.strip()=='codex/lambda-granular-v3-r10'
assert not git('diff','--cached','--name-only',capture_output=True,text=True).stdout.strip()
cutoff=int(git('show','-s','--format=%ct','HEAD',capture_output=True,text=True).stdout.strip())
names=['historical-source-freeze-compression-plan-v1','historical-target-compression-plan-v1','historical-v2-hardlink-compression-plan-v1','closed-source-snapshot-compression-extra-v1','closed-action-log-compression-v1','inactive-historical-binary-compression-v1','historical-binary-cow-group-compression-v1','historical-binary-cow-group-compression-extra-v1','git-loose-object-storage-recovery-v2','verified-stress-accounting-reuse-v1','cache-enforcement-profile-v1','cache-after-cow-groups-v1','clonefile-backend-fixture-v1','current-panel-post-platform-storage-v1','current-panel-stress-resumed-after-recovery-v1','completed-recovery-git-checkpoint-v1']
files=[r.parent/'ENGINEERING-JOURNAL.md']
for name in names:
 d=r/'Q'/name
 if d.exists():
  files += [p for p in d.rglob('*') if p.is_file() and not p.is_symlink() and p.suffix in ('.py','.json','.jsonl','.md') and 'private-compressed-recovery-copies' not in p.parts and 'staging' not in p.parts and p.stat().st_size<1024**2]
files += [p for p in (r/'Q').glob('*.py') if p.stat().st_mtime>=cutoff and p.stat().st_size<1024**2]
closed=[]
for e in os.scandir(r/'evidence/actions'):
 d=Path(e.path);p=d/'terminal.json'
 if not p.is_file() or p.stat().st_mtime<cutoff:continue
 x=json.loads(p.read_text());op=str(x.get('operation','')).lower()
 if x.get('sensitivity')=='SEALED_RESERVE' or any(s in op for s in ['reserve','sealed']):continue
 if x.get('status') not in ['SUCCEEDED','FAILED','INTERRUPTED']:continue
 closed.append(e.name);files += [p for p in d.rglob('*') if p.is_file() and not p.is_symlink() and p.stat().st_size<1024**2]
files=sorted(set(files));rows=[{'path':str(p.relative_to(repo)),'bytes':p.stat().st_size,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()} for p in files]
manifest=q/'selected-inputs.json';manifest.write_text(json.dumps({'scope':'Closed storage/qualification metadata only; active capture and raw/native payloads excluded','created_utc_ns':time.time_ns(),'closed_actions':closed,'files':rows},indent=2)+'\n');paths=[x['path'] for x in rows]+[str(manifest.relative_to(repo))]
git('add','-f','--',*paths)
staged=set(filter(None,git('diff','--cached','--name-only','-z',capture_output=True).stdout.decode().split('\0')));assert staged.issubset(set(paths))
git('-c','core.whitespace=-blank-at-eof','diff','--cached','--check')
git('commit','-m','Preserve verified storage recovery and qualification progress',capture_output=True,text=True)
head=git('rev-parse','HEAD',capture_output=True,text=True).stdout.strip()
push=git('push','origin','codex/lambda-granular-v3-r10',capture_output=True,text=True);(q/'push.stdout.log').write_text(push.stdout);(q/'push.stderr.log').write_text(push.stderr)
remote=git('ls-remote','--heads','origin','refs/heads/codex/lambda-granular-v3-r10',capture_output=True,text=True).stdout.split()[0];assert remote==head
x={'status':'COMMITTED_PUSHED_AND_REMOTE_HEAD_VERIFIED','head':head,'remote_head':remote,'ahead_behind':git('rev-list','--left-right','--count','HEAD...origin/codex/lambda-granular-v3-r10',capture_output=True,text=True).stdout.strip(),'selected_files':len(paths),'closed_actions':len(closed),'active_capture_included':False,'raw_payloads_included':False};(q/'result.json').write_text(json.dumps(x,indent=2)+'\n');print(json.dumps(x))
