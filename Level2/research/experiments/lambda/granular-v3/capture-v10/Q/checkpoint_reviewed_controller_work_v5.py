"""Checkpoint completed reviewed candidates and recovery evidence; omit bulky caches."""
import subprocess,re
from pathlib import Path
root=Path(__file__).resolve().parents[1]
def git(*a,capture=False):return subprocess.run(['git',*a],cwd=root,check=True,text=True,capture_output=capture)
assert git('branch','--show-current',capture=True).stdout.strip()=='codex/lambda-granular-v3-r10'
assert not git('diff','--cached','--name-only',capture=True).stdout.strip()
files=[Path(__file__),root.parent/'ENGINEERING-JOURNAL.md',root.parents[4]/'reports/study-guide/edinburgh-study-guide.html',root/'evidence/gates/operator-mapping.json']
for name in ('rehydrate_verified_v8_source_parent_v1.py','review_platform_cohort_candidate_v1.py','review_campaign_archive_candidate_v4.py','record_reviewed_observer_correction_v1.py','record_orchestration_facade_rejection_v1.py','record_settled_transition_checkpoint_v1.py','prepare_overhead_original_response_recovery_v1.py','pilot_apfs_closed_ledger_compression_v1.py','pilot_apfs_closed_ledger_compression_v2.py','compress_closed_calibration_ledger_v1.py'):
 files.append(root/'Q'/name)
for name in ('run-until-qualification-backend-candidate-v1','run-until-qualification-backend-candidate-v2','run-until-qualification-backend-candidate-v3','run-until-qualification-backend-candidate-v4','runbook-orchestration-facade-candidate-v3','ledger-storage-forecast-v1','overhead-131b81b7-original-response-recovery-v1','apfs-closed-ledger-compression-pilot-v2','closed-calibration-transparent-compression-v1','reviewed-observer-correction-checkpoint-v1','settled-controller-transition-checkpoint-v1'):
 files.extend(p for p in (root/'Q'/name).rglob('*') if p.is_file() and p.suffix in ('.py','.json','.md','.diff'))
files.extend(p for p in (root/'evidence/qualification/platform-current-cohort-scope-v1').rglob('*') if p.is_file() and p.suffix in ('.py','.json','.md','.diff'))
base=root/'Q/runtime99-cohort-observer-transition-v1'
for name in ('transition-preimage-audit-v1.json','record_transition_preimage_audit_v1.py','pretransition-snapshot-v1.json','preserve_pretransition_snapshot_v1.py'):
 p=base/name
 if p.is_file():files.append(p)
for name in ('pretransition-snapshots-v1','parent-archive-rehydration-v1'):
 files.extend(p for p in (base/name).rglob('*.json') if p.is_file())
for aid in ('f610e4ab0af94055b39c57c6061ce440','47da6f78e674406a8bf661a87cd0988c','54baea2fd1bf435baf511ab4294a5d7d','0bf0dd81ce9b4a11af7035da0253787b','8f9acf50e93243d39bd9c3f392ca8351','767e3d39eff34ffb9a0bb38bd5d2501f','c95cfa1eef8f4849a3c9590696455012','1f446b6184ae4e40846245b98a93de26','87b0db9503624353be093c802037132e','cc51a171704e4e9f92774c7b43ed8606','5aa72d29602640d48ac79f8eb82d8826','272e2d04bb5c4ff88785c51ade68de43','399d83ba6f3d45d0a34f389f7b9e38cc','ad6e76d0b0ce4a42b1902d2460a0aa1d','a601e37fc56d472c8b1c74d2741a0573','74764c5a5744401b85ff229dcda71dff','ef3c2f8f2d0b4459ba7b00b44de6d58b','51f2330767ac4fd6adea7247ef312671','dc4e1a036e154774b0cae39a7745819b','952348b906174aea8dd8dffc6122d19c','e6cc3cf3611c45dc89538d50c9266b0e','b7b6d3b947704aa694ff8d26b2edc844','87e6ed5910bc45c692d955836b23ca90','5a0ec09eb73c488e99cb1ec7e255f723','b8f4b2d404b54debb009a3dda06d157f','4817a7e58c8f49f09e4c2cd9badc0b7b'):
 files.extend((root/'evidence/actions'/aid).glob('*.json'))
secret=re.compile(rb'(?:AKIA[0-9A-Z]{16}|gh[pousr]_[A-Za-z0-9]{30,}|xoxb-[A-Za-z0-9-]{20,})')
for p in files:
 assert p.is_file() and not p.is_symlink() and p.stat().st_size<64*1024**2
 assert not secret.search(p.read_bytes())
git('add','-f','--',*map(str,sorted(set(files))))
git('diff','--cached','--check','--','*.py','*.json')
git('commit','-m','Preserve settled overhead recovery and reviewed controller correction candidates')
git('push','origin','codex/lambda-granular-v3-r10')
print(git('rev-parse','HEAD',capture=True).stdout.strip())
print(git('rev-list','--left-right','--count','HEAD...origin/codex/lambda-granular-v3-r10',capture=True).stdout.strip())
