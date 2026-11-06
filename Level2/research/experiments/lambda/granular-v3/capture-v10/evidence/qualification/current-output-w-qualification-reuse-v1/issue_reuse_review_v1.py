"""Issue root review for exact native artifact reuse and bounded archive transport."""
from pathlib import Path
import json,hashlib,datetime,shutil
here=Path(__file__).resolve().parent;root=here.parents[2];repo=root.parents[5]
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
draft=here/'root-reuse-review-DRAFT-v2.json';assert sha(draft)=='bd0facd65be6329aed636f91dfccb31dbb8ce7ee79ef29b7ddf167e273a07754';d=json.loads(draft.read_bytes());assert d['status']=='DRAFT_NOT_APPROVED'
for row in d['files']:
 p=root/row['path'];assert p.is_file()and not p.is_symlink()and p.stat().st_size==row['bytes']and sha(p)==row['sha256'],row['path']
source=here/'qualification-reuse-candidate-v2.yml';dest=repo/'.github/workflows/edinburgh-granular-v3-output-w-qualification-reuse.yml';assert sha(source)==d['workflow_sha256'];assert not dest.exists();shutil.copyfile(source,dest)
setup=here/'setup_archive_urls_v1.py';d['secret_setup_sha256']=sha(setup);d['files'].append({'path':str(setup.relative_to(root)),'bytes':setup.stat().st_size,'sha256':sha(setup)})
d.update(status='ROOT_REVIEWED_CURRENT_W_QUALIFICATION_ONLY_REUSE',reviewed_by='root',reviewed_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),aws_invocations_scope='Lambda worker/auditor invocations only; S3 archive transport separately allowed',maximum_S3_put_attempts=1,maximum_S3_get_attempts=1,archive_bytes_each_direction=179239796,source_read_method='Original driver fully read; v2 diff fully reviewed; actual GitHub immutable ZIP digest plus CRC-selected metadata; host must verify entire ZIP before use',native_rebuild_authorized=False,owner_attempt_ceilings_unchanged=True)
out=here/'root-reuse-review-v2.json'
with out.open('x')as f:f.write(json.dumps(d,indent=2,sort_keys=True)+'\n')
print(json.dumps({'status':d['status'],'review_sha256':sha(out),'workflow_sha256':sha(dest),'setup_sha256':sha(setup),'lambda_invoked':False}))
