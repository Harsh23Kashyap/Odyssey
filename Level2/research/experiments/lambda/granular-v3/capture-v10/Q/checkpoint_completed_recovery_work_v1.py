from pathlib import Path
import subprocess,json,hashlib,time,os
r=Path(__file__).resolve().parents[1];repo=r.parents[5];out=r/'Q/completed-recovery-git-checkpoint-v1';out.mkdir()
def git(*args,**kw):return subprocess.run(['git',*args],cwd=repo,check=True,**kw)
assert git('branch','--show-current',capture_output=True,text=True).stdout.strip()=='codex/lambda-granular-v3-r10'
assert not git('diff','--cached','--name-only',capture_output=True,text=True).stdout.strip(),'PREEXISTING_STAGED_FILES'
files=[r.parent/'ENGINEERING-JOURNAL.md',repo/'Level2/reports/study-guide/edinburgh-study-guide.html']
base=r/'evidence/qualification/readiness-budget-epoch-v1/native-epoch-successor-v1'
files += [base/n for n in ['candidate.json','root-review-v1.json','activation-v1.json']]
qdirs=['readiness-native-controller-gate-refresh-v1','git-loose-object-storage-recovery-v1','git-full-pack-storage-recovery-v1','git-full-pack-storage-recovery-continuation-v1','git-full-pack-storage-recovery-continuation-v2','historical-source-freeze-compression-plan-v1','historical-target-compression-plan-v1','historical-v2-hardlink-compression-plan-v1','storage-preparation-root-review-v1','study-storage-checkpoint-v1','current-panel-storage-recovered-v1','current-panel-auth-expired-after-recovery-v1','current-panel-readiness-passed-platform-live-v1']
for name in qdirs:
 d=r/'Q'/name
 if d.exists():files += [p for p in d.rglob('*') if p.is_file() and not p.is_symlink() and p.suffix in ('.json','.jsonl','.py','.md') and 'private-compressed-recovery-copies' not in p.parts and p.stat().st_size<1024**2]
for name in ['consolidate_git_packs_preserving_every_object_v1.py','continue_verified_git_pack_recovery_v1.py','continue_verified_git_pack_recovery_v2.py','pack_all_existing_loose_git_objects_v1.py','verify_new_git_pack_by_isolated_decode_v1.py','remove_verified_duplicate_loose_git_encodings_v1.py','root_native_controller_gate_refresh_v2.py','update_current_panel_after_storage_recovery_v1.py','update_current_panel_auth_hold_v1.py','update_current_panel_platform_live_v1.py','update_study_storage_checkpoint_v1.py','record_storage_preparation_review_v1.py','checkpoint_completed_recovery_work_v1.py']:
 p=r/'Q'/name
 if p.exists():files.append(p)
for action in ['a26f9f5a9f3949ff9c6f3e9bfc147745','f89b37ad64d5492db9bd2a1a66648320','2971db6d47654d34b5c192c30420125c','213e169fa56443d0bbeea4f43049033e','e072bd990fc846c8976b9cf84e446701','5c442c28d5e5437089e855efdf4129eb','bac4b5124f244f68ab53686e08b9b766','d04b17726ac5429483006ce356368a1b','e33419f39d88434daaf756d13458630b']:
 d=r/'evidence/actions'/action
 assert (d/'terminal.json').exists()
 files += [p for p in d.rglob('*') if p.is_file() and not p.is_symlink() and p.stat().st_size<1024**2]
files=sorted(set(files));rows=[{'path':str(p.relative_to(repo)),'bytes':p.stat().st_size,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()} for p in files]
manifest=out/'staged-inputs.json';manifest.write_text(json.dumps({'created_utc_ns':time.time_ns(),'scope':'Completed metadata/storage/documentation checkpoint; no active platform capture or raw payloads','files':rows},indent=2)+'\n');files.append(manifest)
paths=[str(p.relative_to(repo)) for p in files]
git('add','--',*paths)
staged=git('diff','--cached','--name-only','-z',capture_output=True).stdout.decode().split('\0');assert set(filter(None,staged)).issubset(set(paths))
git('-c','core.whitespace=-blank-at-eof','diff','--cached','--check')
git('commit','-m','Preserve verified storage recovery and readiness metadata renewal',stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
head=git('rev-parse','HEAD',capture_output=True,text=True).stdout.strip()
(out/'result.json').write_text(json.dumps({'status':'COMMITTED_NOT_YET_PUSHED','head':head,'selected_files':len(files),'active_capture_included':False,'raw_payloads_included':False},indent=2)+'\n');print(head,len(files))
