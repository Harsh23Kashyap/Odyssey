from pathlib import Path
import json,subprocess,hashlib
r=Path.cwd();q=r/'evidence/qualification';fixture=q/'repaired-instrument-linux-qualification-v1/actual-bootstrap-al2023-v2';stage=json.loads((fixture/'stage-done.json').read_text())
assert stage['status']=='STAGED_NOT_LAUNCHED'
parent=q/'memory-probe/full-system-x86-v1/run-003/offline-run.qcow2'
guard=q/'memory-probe/full-system-x86-v1/vm_guard.py'
if hashlib.sha256(guard.read_bytes()).hexdigest()!='f9e90f4c8cdfc035c4a10227dbd26f2a943fd71fe0757a6c403ef351c687d2f7':raise RuntimeError('QMP_GUARD_CHANGED')
cmd=['python3','-B',str(q/'repaired-instrument-linux-qualification-v1/actual-bootstrap-al2023-run003-preparer/vm_prepare.py'),'--parent-disk',str(parent),
 '--parent-seal',str(q/'memory-probe/full-bootstrap-x86-v3/supplemental-derived-parent-seal-v1.json'),
 '--parent-sha256','5a0a0321726472b76b64b16ec20838cf5d7410a1fbcf863e8719bbfbb831c5d7',
 '--fixture-root',str(fixture),'--fixture-manifest-sha256',stage['fixture_manifest_sha256'],
 '--bundle-root',str(q/'repaired-instrument-linux-qualification-v1/actual-bootstrap-al2023-bundle'),
 '--bundle-manifest-sha256',stage['bundle_manifest_sha256'],
 '--al2023-image-root',str(q/'platform-group-allocation-v1/al2023-analysis/preflight-run009-work/input-images'),
 '--python-overlay',str(q/'platform-group-allocation-v1/al2023-analysis/images/python312-overlay-run001'),
 '--overlay-manifest-sha256','44773d5ce97f8f5c015d5ba75a4b1f5d52fdb5796d092081c06f1ed97f02ca04',
 '--host-guard',str(guard),'--work-dir',str(q/'repaired-instrument-linux-qualification-v1/actual-bootstrap-al2023-run003-work'),
 '--output-share',str(q/'repaired-instrument-linux-qualification-v1/actual-bootstrap-al2023-run003-output')]
subprocess.run(cmd,check=True)
print('AL2023_Q6_VM_PREPARED_NOT_LAUNCHED')
