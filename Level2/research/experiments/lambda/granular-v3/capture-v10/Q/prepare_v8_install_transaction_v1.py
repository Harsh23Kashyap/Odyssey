"""Prepare exact beforeimages for reviewed controller installation; do not install."""
import hashlib,json,stat
from pathlib import Path
r=Path(__file__).resolve().parents[1];b=r/'Q/runtime99-cohort-observer-transition-v1';stage=b/'source-contract-candidate-v8';c=json.loads((stage/'source-contract-candidate-v1.json').read_bytes())
def identity(p):
 raw=p.read_bytes();return {'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest(),'mode':stat.S_IMODE(p.stat().st_mode)}
for row in c['controller_source_parent'].values():
 p=r/row['path'];a=identity(p);assert a['bytes']==row['bytes'] and a['sha256']==row['sha256']
prior=json.loads((b/'source-contract-candidate-v7/source-contract-candidate-v1.json').read_bytes());prior_rows={x['path']:x['after'] for x in prior['files']}
changes=[]
for row in c['files']:
 rel=row['path'];p=r/rel;new=stage/'staged'/rel;assert identity(new)==row['after']
 old=prior_rows[rel]
 if old is None:
  assert not p.exists();a=None
 else:
  a=identity(p);assert all(a[k]==v for k,v in old.items()),(rel,a,old)
 if a!=row['after']:changes.append({'path':rel,'before':a,'after':row['after'],'staged_path':str(new.relative_to(r))})
assert set(x['path'] for x in changes)=={'python/campaign.py','python/hosted_native_adoption/hosted_native_adoption_candidate.py','python/current_native_qualification_transition.py','python/t_witness.py','tests/test_auxiliary_schema.py'}
out=b/'install-transaction-v3';out.mkdir(exist_ok=False)
for row in changes:
 if row['before'] is not None:
  target=out/'beforeimages'/row['path'];target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes((r/row['path']).read_bytes());target.chmod(row['before']['mode']);assert identity(target)==row['before']
plan={'status':'EXACT_BEFOREIMAGES_PRESERVED_NOT_INSTALLED','changes':changes,'source_parent':c['controller_source_parent'],'requires_before_install':['Merged offline qualification passed','Campaign exclusive lock and no live or pending dispatches','Reverify all source/build preimages','Rollback every replaced file if installation fails'],'canonical_changed':False,'campaign_admission':False,'deployment_authorized':False}
(out/'plan.json').write_text(json.dumps(plan,indent=2,sort_keys=True)+'\n');print(json.dumps({'status':plan['status'],'change_count':len(changes),'paths':[x['path'] for x in changes]}))
