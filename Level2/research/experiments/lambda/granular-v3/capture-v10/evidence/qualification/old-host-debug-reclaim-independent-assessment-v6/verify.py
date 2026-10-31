"""Read-only exact archive/reclaim audit; no extraction, SDK or lock."""
from pathlib import Path
import hashlib,json,tarfile,os,stat,datetime
C=Path(__file__).resolve().parents[3];R=C.parents[5];H=Path(__file__).resolve().parent
Q=C/'evidence/qualification';TX=Q/'old-host-debug-reclaim-actual-v6';P=Q/'old-host-debug-preservation-actual-v1';A=C/'evidence/actions/be1d96b89403494d818067d64d693e8c'
def need(x,msg):
 if not x:raise ValueError(msg)
def sha(p):
 h=hashlib.sha256()
 with p.open('rb')as f:
  for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
 return h.hexdigest()
def safe(name):
 p=R/name;need(not Path(name).is_absolute()and '..'not in Path(name).parts,'PATH')
 for x in [p,*p.parents]:
  if x==R.parent:break
  need(not x.is_symlink(),'SYMLINK')
 return p
def checked(ref):
 p=safe(ref['path']);need(p.stat().st_size==ref['bytes']and sha(p)==ref['sha256'],'REFERENCE_CHANGED');return p
prior=json.loads((Q/'old-host-debug-preservation-independent-assessment-v1/assessment.json').read_bytes());terminal=json.loads((TX/'terminal.json').read_bytes());intent=json.loads((TX/'intent.json').read_bytes());review=json.loads(checked(intent['review_ref']).read_bytes());receipt=json.loads(checked(intent['archive_receipt_ref']).read_bytes());index_path=checked(receipt['index_ref']);index_raw=index_path.read_bytes();index=json.loads(index_raw);rows=index['rows'];need(len(rows)==8 and len({x['path']for x in rows})==8,'EIGHT_EXACT_ROWS');need(len(intent['rows'])==8 and all(x['path']==y['path']and x['sha256']==y['sha256']and x['original_stat']==y['stat'] for x,y in zip(rows,intent['rows'])),'ORIGINAL_INDEX_INTENT_ROWS');paths=[x['path']for x in rows];need(paths==terminal['selected_paths']==review['selected_paths']==receipt['selected_paths']==prior['selected_paths'],'EXACT_SELECTED_SET');need(terminal['status']=='EXACT_EIGHT_ABSENT_HEADROOM_RESTORED'and terminal['directories_removed']==0 and terminal['dispatch_authorized']is False,'TERMINAL_SCOPE');need(review['status']=='ROOT_APPROVED_EXACT_EIGHT_OLD_HOST_RECLAIM'and review['restore_headroom_policy_sha256']==intent['restore_headroom_policy_sha256']==terminal['restore_headroom_policy_sha256'],'ROOT_REVIEW_POLICY');tool=C/'evidence/qualification/old-host-debug-lossless-reclaim-tool-v6/tool.py';need(sha(tool)==review['tool_sha256'],'ACTUAL_TOOL_CHANGED')
archive=checked(receipt['archive_ref']);need(receipt['archive_ref']==terminal['archive_ref']==prior['archive_ref']and receipt['index_ref']==prior['index_ref'],'ORIGINAL_ARCHIVE_ASSESSMENT_BINDING');expected={x['sha256']:x for x in rows};seen=set();decoded=0;index_seen=False
with tarfile.open(archive,mode='r|gz')as stream:
 for member in stream:
  need(member.isfile()and member.mode==0o444,'MEMBER_TYPE_MODE');f=stream.extractfile(member)
  if member.name=='index.json':need(not index_seen and member.size==len(index_raw)and f.read()==index_raw,'ARCHIVED_INDEX_BYTES');index_seen=True;continue
  need(member.name.startswith('objects/'),'UNEXPECTED_MEMBER');key=member.name[8:];need(key in expected and key not in seen and member.size==expected[key]['bytes'],'MEMBER_IDENTITY_SIZE');h=hashlib.sha256();n=0
  for b in iter(lambda:f.read(1024*1024),b''):h.update(b);n+=len(b)
  need(n==member.size and h.hexdigest()==key,'DECODED_PAYLOAD_CHANGED');seen.add(key);decoded+=n
need(index_seen and seen==set(expected)and len(seen)==6 and decoded==prior['decoded']['decoded_payload_bytes'],'COMPLETE_LOSSLESS_DECODE');absence=[]
for i,row in enumerate(rows):
 p=safe(row['path']);need(not p.exists()and not p.is_symlink()and p.parent.is_dir(),'SELECTED_ABSENCE_OR_PARENT');progress=json.loads((TX/f'progress-{i}.json').read_bytes());need(progress=={'path':row['path'],'sha256':row['sha256'],'status':'UNLINKED_EXACT_SELECTED_CACHE_FILE'},'PROGRESS_IDENTITY');need(row['mode']==stat.S_IMODE(row['original_stat']['mode'])and row['bytes']==row['original_stat']['bytes'],'ORIGINAL_METADATA');absence.append(dict(path=row['path'],absent=True,parent_directory_present=True,original_mode=row['mode'],original_bytes=row['bytes']))
need({x.name for x in TX.glob('progress-*.json')}=={f'progress-{i}.json'for i in range(8)},'EXACT_PROGRESS_SET');protected=[]
for ref in intent['protected_refs']:checked(ref);protected.append(ref)
need(protected==prior['preservation']['protected_refs_verified'],'SAME_ORIGINAL_PROTECTED_REFS')
act=json.loads((A/'terminal.json').read_bytes());start=json.loads((A/'started.json').read_bytes());child=json.loads((A/'command-started.json').read_bytes());exit=json.loads((A/'command-exit.json').read_bytes());need(act['status']=='SUCCEEDED'and act['exit_code']==exit['exit_code']==0 and act['argv']==start['argv']==child['argv']==exit['argv'],'ACTION_COMMAND_SUCCESS');need(sha(A/'command.stdout.log')==exit['stdout_sha256']and sha(A/'command.stderr.log')==exit['stderr_sha256'],'ACTION_LOG_HASH');need(json.loads((A/'command.stdout.log').read_bytes())==terminal,'STDOUT_TERMINAL');need('--restore-headroom-only'in act['argv'],'RESTORATION_ONLY_COMMAND')
failed=json.loads((Q/'calibration-expired-session-failure-independent-assessment-v1/assessment.json').read_bytes());lr=failed['ledger_prefix'];ledger=C/lr['path'];ledger_same=ledger.stat().st_size==lr['bytes']and sha(ledger)==lr['sha256'];stop=C/'evidence/control/stop-request.json';ack=C/'evidence/control/stop-resumed.json';need(not ack.is_symlink(),'ACK_SYMLINK');stop_expected='05952a787ddab1725009b7151061d1daa1e18d3c41f631e8cf1cd362d333cb33';free=os.statvfs(C).f_bavail*os.statvfs(C).f_frsize
result=dict(status='INDEPENDENTLY_VERIFIED_LOSSLESS_ARCHIVE_AND_EXACT_EIGHT_RECLAIM_NOT_DISPATCH_ADMISSION',archive_ref=receipt['archive_ref'],index_ref=receipt['index_ref'],decoded=dict(unique_payloads=len(seen),payload_bytes=decoded,index_byte_equal=True,unexpected_members=0,stream_only_no_extraction=True),absence=absence,progress_count=8,all_selected_parent_dirs_present=True,no_directory_removal_claim_scope='Exact reviewed tool+terminal/progress prove selected-file-only operation; no independent whole-filesystem before/after inventory.',protected_refs_verified=protected,root_review_ref=intent['review_ref'],restoration_policy_sha256=terminal['restore_headroom_policy_sha256'],action_id=act['action_id'],action_stdout_exit_join=True,ordinary_controls=dict(query_ledger_equal_prior_failure_snapshot=ledger_same,prior_failure_snapshot_observed_utc=failed['observed_utc'],reclaim_action_started_utc_ns=act['started_utc_ns'],stop_matches_known_sha256=sha(stop)==stop_expected,ack_absent=not ack.exists(),action_inputs_prove_stop_ack_unchanged=False,limitation='Native action inputs empty; current stop/ACK checked, no independent pre-action stop/ACK snapshot. Ledger equality only against cited earlier failure snapshot.'),free_after_audit_bytes=free,floor_bytes=51539607552,margin_bytes=134217728,above_floor_plus_margin=free>=51673825280,SDK=False,locks=False,mutation_or_unlink=False,protected_data_access=False)
with(H/'assessment.json').open('x')as f:json.dump(result,f,indent=2,sort_keys=True);f.write('\n')
print(json.dumps(dict(status=result['status'],decoded_bytes=decoded,free_bytes=free,ledger_same=ledger_same,stop_matches=result['ordinary_controls']['stop_matches_known_sha256'],ack_absent=not ack.exists())))
