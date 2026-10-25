"""Assemble explicit current-runtime pressure fixture from verified immutable inputs."""
from pathlib import Path
import hashlib,json,shutil
R=Path('.').resolve();H=Path(__file__).resolve().parent
P=R/'evidence/qualification/platform-group-allocation-v1/worker-fixtures/protocol/candidate-run003'
O=R/'evidence/build/full-truststore-candidate-v1';D=H/'candidate-run001'
F='8b178c97e102f3bbe6390e0a07987d7525b4bd4d7d8beb4958ad6a54a8761eb3';B='058aa84b25035fde26c1d0fd7881160712b81d3eb84ea7f23eeabe03b3814976'
def sha(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
 return h.hexdigest()
def ident(p):return {'path':str(p.relative_to(R)),'bytes':p.stat().st_size,'sha256':sha(p)}
def verify(base,m):
 for row in m['files']:
  rel=Path(row['path']);assert not rel.is_absolute() and '..' not in rel.parts
  p=base/rel;assert p.is_file() and not p.is_symlink() and p.stat().st_size==row['bytes'] and sha(p)==row['sha256'],p
pm=json.loads((P/'candidate-manifest.json').read_text());assert sha(P/'candidate-manifest.json')=='b6d571d6e935fedc9bbb4b9158dcb408c5e27f3f57e0efd4885bb1779d277217';verify(P,pm)
om=json.loads((O/'candidate-manifest.json').read_text());assert sha(O/'candidate-manifest.json')=='0d935e0931bc6ff77705874046cf57a0a549933a247ab1b5993eb32dd51bc24c';verify(O,om)
build=json.loads((R/'evidence/build/manifest.json').read_text());assert sha(R/'evidence/build/manifest.json')==B and build['source_freeze_sha256']==F
reuse=H/'probe-reuse-output-current/build-receipt.json';rr=json.loads(reuse.read_text());assert rr['source_freeze_sha256']==F and rr['source_inputs_unchanged'] is True and rr['exit_code']==0
assert not D.exists();shutil.copytree(P,D)
# These copied receipts remain historical probe-build provenance. Current reuse is explicit.
for row in om['files']:
 rel=row['path']
 if rel.startswith('supplemental/'):
  q=D/rel;q.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(O/rel,q)
# Current pressure-probe identity/reuse proof, without claiming a new compile.
q=D/'supplemental/pressure-probe-x86_64';shutil.copyfile(H/'probe-reuse-output-current/pressure-probe-x86_64',q)
assert sha(q)=='cb47a24e7e99f583af6b7f0d2a1e51bbd8ad7fc63fdf4079ec5561c39b4db8cd'
shutil.copyfile(reuse,D/'supplemental/current-pressure-probe-reuse.json')
# Canonical runtime bytes already come from the verified current protocol candidate.
for key,name in [('extension_sha256','telemetry-extension'),('launcher_sha256','telemetry-limit-launcher')]:assert sha(D/'binaries'/name)==build[key]
assert sha(D/'supplemental/pressure_v4_protocol_fixture.py')=='e3cf68514cc06121c3618376f48635fd0523a0f07adb11b81deb177289628984'
# New component identity; no historical bundle or probe compile is relabelled.
m={'schema_version':2,'candidate_id':'current-platform-group-full-pressure-v1','classification':'NOT_CANONICAL_NOT_ADMISSION','admission_eligible':False,'scope':'CURRENT_RUNTIME_FULL_TRUSTSTORE_PRESSURE_WITH_EXPLICIT_REUSED_PROBES','source_freeze_sha256':F,'canonical_build_manifest_sha256':B,'canonical_build_action_id':'03ebeba75d084672aa2d8708528c9261','canonical_build':{k:build[k] for k in ['bootstrap_sha256','extension_sha256','launcher_sha256','package_sha256','telemetry_layer_sha256']},'limits':om['limits'],'probe_binaries':pm['binaries'],'pressure_probe_reuse_receipt':ident(reuse),'protocol_probe_reuse_proof':ident(P/'identities/probe-reuse-input-equivalence-v1.json'),'input_sources':{'protocol_current_candidate':ident(P/'candidate-manifest.json'),'historical_pressure_supplement':ident(O/'candidate-manifest.json')},'files':[]}
# Every selected source and binary is rehashed, including unchanged historical provenance.
for p in sorted(D.rglob('*')):
 if p.is_file() and p.name!='candidate-manifest.json':m['files'].append({'path':str(p.relative_to(D)),'bytes':p.stat().st_size,'sha256':sha(p)})
(D/'candidate-manifest.json').write_text(json.dumps(m,indent=2,sort_keys=True)+'\n');verify(D,m)
print(json.dumps({'candidate':ident(D/'candidate-manifest.json'),'files':len(m['files']),'vm_launched':False}))
