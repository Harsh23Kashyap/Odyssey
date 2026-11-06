"""Rehash preserved provenance references without executing historical commands."""
import hashlib,json
from pathlib import Path
root=Path(__file__).resolve().parents[3]
p=Path(__file__).parent/'manifest-v4.json'
assert hashlib.sha256(p.read_bytes()).hexdigest()=='4f559f531342bcee863f1a030c205a2b6e0371b9d9819236da1e06a884637111'
d=json.loads(p.read_bytes());n=0

def verify(v):
 global n
 if isinstance(v,dict):
  if {'path','bytes','sha256'}<=v.keys():
   rel=Path(v['path']);assert not rel.is_absolute() and '..' not in rel.parts
   p=root/rel;assert p.is_file() and not p.is_symlink()
   b=p.read_bytes();assert len(b)==v['bytes'] and hashlib.sha256(b).hexdigest()==v['sha256'];n+=1
  else:
   for x in v.values():verify(x)
 elif isinstance(v,list):
  for x in v:verify(x)
verify(d)
assert d['transcript_command_bindings']['count']==30 and len(d['receipt_only_gaps'])==30
verify(json.loads((root/d['transcript_command_bindings']['manifest_ref']['path']).read_bytes()))
print(json.dumps({'status':'ROOT_REHASHED_RECOVERED_PROVENANCE_WITH_EXPLICIT_GAPS','references_verified':n,'transcript_bindings':30,'receipt_only_gaps':30,'historical_commands_reexecuted':False,'complete_shell_history_claimed':False}))
