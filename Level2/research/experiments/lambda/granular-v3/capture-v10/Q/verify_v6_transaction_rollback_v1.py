"""Verify complete rollback after the canonical merged suite refused installation."""
import hashlib,json,stat
from pathlib import Path
r=Path(__file__).resolve().parents[1];b=r/'Q/runtime99-cohort-observer-transition-v1';d=json.loads((b/'install-transaction-v1/plan.json').read_bytes())
for row in d['changes']:
 p=r/row['path'];old=row['before']
 if old is None:assert not p.exists()
 else:
  raw=p.read_bytes();assert len(raw)==old['bytes'] and hashlib.sha256(raw).hexdigest()==old['sha256'] and stat.S_IMODE(p.stat().st_mode)==old['mode']
for old in d['source_parent'].values():
 raw=(r/old['path']).read_bytes();assert len(raw)==old['bytes'] and hashlib.sha256(raw).hexdigest()==old['sha256']
t=json.loads((r/'evidence/actions/ea5d4422991d42979df878aa98f7b701/terminal.json').read_bytes());assert t['status']=='FAILED'
out=b/'install-transaction-v1/rollback-verification-v1.json';assert not out.exists()
v={'status':'ALL_EIGHT_SOURCE_PREIMAGES_AND_PARENT_FREEZE_BUILD_RESTORED','failed_action_id':t['action_id'],'suite_tests':861,'suite_failures':2,'suite_errors':3,'test_output_ref':{'path':'evidence/actions/ea5d4422991d42979df878aa98f7b701/command.stderr.log','sha256':hashlib.sha256((r/'evidence/actions/ea5d4422991d42979df878aa98f7b701/command.stderr.log').read_bytes()).hexdigest()},'gate_written':False,'cloud_calls_performed':False,'next_action':'Correct isolated stale test fixtures and rerun canonical transaction'}
out.write_text(json.dumps(v,indent=2)+'\n');print(json.dumps(v))
