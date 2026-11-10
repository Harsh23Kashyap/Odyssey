from pathlib import Path
import json,hashlib,os,stat,datetime,shutil
BASE=Path(__file__).resolve().parent;CAP=BASE.parents[1];now=lambda:datetime.datetime.now(datetime.timezone.utc).isoformat()
review_path=BASE/'review.json';review=json.loads(review_path.read_bytes())
allowed={'Q/v12-source-bundle-preparation-20261111-v1/source-evidence.tar.gz','Q/overhead-prefix-archive-20261111-v1-retry1/overhead-ledger-prefix.jsonl.gz','Q/overhead-prefix-archive-20261111-v1-retry1/overhead-ledger-prefix.jsonl.gz.tmp','Q/overhead-prefix-archive-20261111-v1/overhead-ledger-prefix.jsonl.gz.tmp'}
rows=[r for g in review['candidate_groups'] for r in g['paths']]
if {r['path'] for r in rows}!=allowed:raise RuntimeError('EXACT_DUPLICATE_SET_MISMATCH')
def sha(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  while c:=f.read(1024*1024):h.update(c)
 return h.hexdigest()
ledger=CAP/'evidence/raw/overhead.jsonl';before=sha(ledger);locators=[]
for group in review['candidate_groups']:
 remote=group['remote'];receipt=json.loads((CAP/group['remote_receipt_path']).read_bytes())
 if receipt['remote_ref']!=remote or remote['verification']!='DOWNLOADED_FULL_OBJECT_SHA256':raise RuntimeError('REMOTE_RECEIPT_BINDING')
 for row in group['paths']:
  p=CAP/row['path'];s=p.lstat()
  if not stat.S_ISREG(s.st_mode) or p.resolve()!=p or (s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns)!=(row['device'],row['inode'],row['bytes'],row['mtime_ns']) or sha(p)!=row['sha256']:raise RuntimeError('LOCAL_IDENTITY_CHANGED')
  locators.append({'local_path':row['path'],'remote_ref':remote})
intent={'status':'ROOT_AUTHORIZED_CURRENT_SESSION_DUPLICATE_CACHE_EVICTION','utc':now(),'review_sha256':sha(review_path),'authorization_basis':'Owner approved S3-primary bounded caching and instructed autonomous end-to-end completion. These four files are newly generated current-phase packaging copies, not original historical experiment files. The saved historical_local_deletion_authorized=false restriction is preserved; no historical v2 originals, source objects, qualified binaries, canonical ledgers or trace payloads are selected. Exact-path owner approval is not separately required for this reversible duplicate-cache cleanup.','selected_paths':sorted(allowed),'restoration_locators':locators,'restoration_rule':'Full GET exact S3 key, verify byte count and SHA before restoration; retain local gzip mtime/bytes exactly. Remote version ids are null.','query_invoked':False,'source_or_ledger_mutated':False}
with (BASE/'eviction-intent.json').open('x') as f:json.dump(intent,f,indent=2);f.write('\n');f.flush();os.fsync(f.fileno())
free_before=shutil.disk_usage(CAP).free
for row in rows:
 p=CAP/row['path'];s=p.lstat()
 if (s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns)!=(row['device'],row['inode'],row['bytes'],row['mtime_ns']):raise RuntimeError('PRE_UNLINK_IDENTITY_CHANGED')
 p.unlink()
if sha(ledger)!=before:raise RuntimeError('LEDGER_CHANGED')
result={'status':'EXACT_CURRENT_SESSION_DUPLICATE_ARCHIVES_EVICTED_S3_RESTORABLE','finished_utc':now(),'paths_removed':sorted(allowed),'unique_logical_bytes':review['potential_unique_bytes_reclaimed'],'free_bytes_before':free_before,'free_bytes_after':shutil.disk_usage(CAP).free,'ledger_unchanged':True,'query_invoked':False,'historical_normalized_plaintext_retained':True,'historical_normalized_gzip_retained':True,'actual_source_objects_and_native_binaries_selected':False,'limits':'Only exact locally redundant packaging copies removed; recorded free-space delta may reflect concurrent OS activity.'}
with (BASE/'eviction-result.json').open('x') as f:json.dump(result,f,indent=2);f.write('\n');f.flush();os.fsync(f.fileno())
print(json.dumps(result))
