"""Identity envelope for exact closed packages; do not follow payload references."""
import pathlib,json,hashlib,datetime,stat
Q=pathlib.Path(__file__).resolve().parent;CAP=Q.parents[1]
ROOTS=['settled-cache-recovery-eacdb870-v1','qualified-runtime99-controller-build-candidate-20261110-v1','qualified-runtime99-controller-build-candidate-20261110-v2','qualified-runtime99-controller-build-candidate-20261110-v3','qualified-runtime99-v3-fixture-root-audit-v1','canonical-journal-consolidation-20261110-v1','auxiliary-source-transition-v12-combined-20261110-v1','auxiliary-source-transition-v12-combined-20261110-v2','qualified-runtime99-real-artifact-preflight-20261110-v1','auxiliary-v12-real-prefreeze-preflight-20261110-v1','overall-progress-estimate-20261110-v6','mentor-original-mail-access-20261110-v1','auxiliary-v12-prefreeze-root-review-20261110-v1','worked-invocation-20261110-v1','worked-join-example-20261110-v1/direct-build-v2','worked-join-example-20261110-v1/direct-build-v3','worked-join-example-20261110-v1/direct-build-paired-v1','overhead-710-worker-usage-20261110-v1']
EXTRA=['evidence/documentation/history/capture-local-journal-before-consolidation-54d0c16dc79be59c6d948123605fd79d198bd1c87f61868e06e9f5604ea34112.md']
paths=[];excluded=[]
for name in ROOTS:
 root=CAP/'Q'/name;assert root.is_dir() and not root.is_symlink()
 for p in sorted(root.rglob('*')):
  assert not p.is_symlink(),str(p)
  if p.is_file():
   if '__pycache__' in p.parts or p.suffix=='.pyc':excluded.append(str(p.relative_to(CAP)));continue
   paths.append(p)
paths += [CAP/p for p in EXTRA]
assert len(paths)==len(set(paths))
rows=[]
for p in sorted(paths):
 rel=p.relative_to(CAP).as_posix();assert 'sealed-reserve' not in p.parts and 'reserve' not in p.parts
 info=p.stat();assert stat.S_ISREG(info.st_mode)
 h=hashlib.sha256()
 with p.open('rb') as f:
  for block in iter(lambda:f.read(1024*1024),b''):h.update(block)
 schema=None;version=None;internal_campaign=None;parseable=None
 if p.suffix=='.json':
  try:
   obj=json.loads(p.read_bytes());parseable=True
   if isinstance(obj,dict):schema=obj.get('schema');version=obj.get('schema_version');internal_campaign=obj.get('campaign_id')
  except (ValueError,UnicodeError):parseable=False
 rows.append({'path':rel,'bytes':info.st_size,'sha256':h.hexdigest(),'internal_schema':schema,'internal_schema_version':version,'internal_campaign_id':internal_campaign,'json_parseable':parseable})
prior=CAP/'Q/continuation-artifact-identities-20261110-v3/artifact-identities.json';priorraw=prior.read_bytes();assert hashlib.sha256(priorraw).hexdigest()=='db1bede52cefe4f20861efd42431a3bb493cbd5e2b0e19bfd1c99801278df938'
generator=pathlib.Path(__file__);manifest={'schema':'granular-v3-continuation-artifact-identities-v4','schema_version':1,'campaign_id':'lambda-granular-v3-capture-r10','recorded_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'scope':'Explicit closed continuation roots only; payload refs not followed; not cumulative campaign closure','closed_roots':['Q/'+n for n in ROOTS],'extra_history_files':EXTRA,'prior_inventory_ref':{'path':str(prior.relative_to(CAP)),'bytes':len(priorraw),'sha256':hashlib.sha256(priorraw).hexdigest()},'generator_ref':{'path':str(generator.relative_to(CAP)),'bytes':generator.stat().st_size,'sha256':hashlib.sha256(generator.read_bytes()).hexdigest()},'excluded_reproducible_python_cache_files':excluded,'external_envelope_rule':'Every listed artifact is identified under this campaign and inventory schema; absent internal metadata stays null and source/raw bytes are unchanged.','files':rows,'limitations':['No remote durability or complete archive closure is established by this inventory.','Active forward-invocation-budget audit and live campaign ledgers/journal/study are excluded.','Large local fixtures, gzip and trace duplicates are identified here but not added to Git by this action.','Historical source/result failures and corrections remain visible; an identity entry is not an acceptance claim.'],'cloud_calls':0,'reserve_access':False}
p=Q/'artifact-identities.json'
with p.open('x') as f:json.dump(manifest,f,indent=2)
result={'schema_version':1,'campaign_id':'lambda-granular-v3-capture-r10','status':'LOCAL_CLOSED_PACKAGE_IDENTITIES_VERIFIED_NOT_ARCHIVE_CLOSURE','finished_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'root_count':len(ROOTS),'file_count':len(rows),'logical_bytes':sum(r['bytes'] for r in rows),'manifest_sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'manifest_bytes':p.stat().st_size,'excluded_python_cache_files':len(excluded),'payloads_changed':False}
with (Q/'result.json').open('x') as f:json.dump(result,f,indent=2)
print(json.dumps(result))
