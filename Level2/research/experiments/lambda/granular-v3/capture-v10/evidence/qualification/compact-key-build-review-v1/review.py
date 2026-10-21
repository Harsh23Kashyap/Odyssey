import hashlib,json,zipfile
from pathlib import Path
root=Path.cwd()
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
freeze=root/'evidence/source/freeze.json'; manifest=root/'evidence/build/manifest.json'
assert sha(freeze)=='1f9c308dd76e21cac6206e57ce91d3a978158faa35f459c6c9ea84c127a7948f'
assert sha(manifest)=='aa591fec9af9082f813bf0d35f499d15d5a060e872332d36c1ee28cc3fc8cdf3'
m=json.loads(manifest.read_text()); terminal=root/'evidence/actions/3d466e8af8ea43dc938f4b8eb48ee246/terminal.json'
t=json.loads(terminal.read_text());assert t['status']=='SUCCEEDED' and t['result']['status']=='BUILT_NOT_DEPLOYED'
assert m['source_freeze_sha256']==sha(freeze)
base=root/'evidence/build/artifacts'/sha(freeze)
rows=[]
for path,key in [('worker.zip','package_sha256'),('telemetry-layer.zip','telemetry_layer_sha256'),('lambda/bootstrap/bootstrap','bootstrap_sha256'),('lambda/telemetry-extension/bootstrap','extension_sha256'),('telemetry-limit-launcher','launcher_sha256')]:
 p=base/path
 expected=m.get(key)
 if expected is None:
  assert path=='telemetry-layer.zip';expected=m['telemetry_layer_zip_sha256']
 assert sha(p)==expected,(path,key)
 rows.append({'path':str(p.relative_to(root)),'bytes':p.stat().st_size,'sha256':sha(p)})
for archive,member,actual in [('worker.zip','bootstrap','lambda/bootstrap/bootstrap'),('telemetry-layer.zip','granular-telemetry/telemetry-extension','lambda/telemetry-extension/bootstrap'),('telemetry-layer.zip','extensions/granular-telemetry','telemetry-limit-launcher')]:
 with zipfile.ZipFile(base/archive) as z:assert hashlib.sha256(z.read(member)).hexdigest()==sha(base/actual)
limits=m['remote_trace_memory_identity'];assert limits['producer_wait_ms']==100 and limits['worker_fixed_heap_bytes']==16*1024**2 and limits['helper_rlimit_as_bytes']==40*1024**2
out={'status':'ROOT_REVIEWED_PACKAGE_IDENTITIES_ONLY','build_action':'3d466e8af8ea43dc938f4b8eb48ee246','source_freeze_sha256':sha(freeze),'manifest_sha256':sha(manifest),'build_terminal_sha256':sha(terminal),'artifacts':rows,'limits':limits,'launch_authorized':False,'runtime_qualification':'PENDING'}
p=root/'evidence/qualification/compact-key-build-review-v1/review.json';p.write_text(json.dumps(out,indent=2,sort_keys=True)+'\n');print(json.dumps(out))
