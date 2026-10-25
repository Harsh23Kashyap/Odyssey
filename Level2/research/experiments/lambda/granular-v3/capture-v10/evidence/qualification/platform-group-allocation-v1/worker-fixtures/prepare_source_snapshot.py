#!/usr/bin/env python3
"""Create a bounded current-freeze source view for durable fixture staging."""
from __future__ import annotations
import hashlib,json,shutil
from pathlib import Path,PurePosixPath

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[3]
OUT=HERE/'current-source-snapshot-v2'
FREEZE='8b178c97e102f3bbe6390e0a07987d7525b4bd4d7d8beb4958ad6a54a8761eb3'
MAX_BYTES=256*1024*1024

def ident(p):
    h=hashlib.sha256();n=0
    with p.open('rb') as f:
        while b:=f.read(1024*1024):h.update(b);n+=len(b)
    return h.hexdigest(),n

def main():
    if OUT.exists() or OUT.is_symlink():raise RuntimeError('SOURCE_SNAPSHOT_OUTPUT_EXISTS')
    freeze_path=ROOT/'evidence/source/freeze.json'
    if freeze_path.is_symlink() or not freeze_path.is_file() or ident(freeze_path)[0]!=FREEZE:raise RuntimeError('CURRENT_SOURCE_FREEZE_MISMATCH')
    freeze=json.loads(freeze_path.read_text()); rows={r['path']:r for r in freeze.get('artifacts',[]) if isinstance(r,dict) and isinstance(r.get('path'),str)}
    selected=[]
    for rel,row in rows.items():
        if (rel.startswith('python/') and rel.endswith('.py')) or rel.startswith('config/') or rel=='src/bin/bootstrap.rs' or rel in {'vendor/lambda_runtime-0.14.4/src/lib.rs','vendor/lambda_runtime-0.14.4/src/types.rs'}:
            selected.append((rel,row))
    refs=[]
    for query in ('Q3','Q9'):
        rel=f'evidence/references/{query}-SF1.json'; p=ROOT/rel
        if p.is_symlink() or not p.is_file():raise RuntimeError(f'REFERENCE_MISSING:{rel}')
        sha,size=ident(p);refs.append((rel,{'sha256':sha,'bytes':size,'archived_path':rel}))
    build_path=ROOT/'evidence/build/manifest.json'; build=json.loads(build_path.read_text())
    build_sha,build_size=ident(build_path)
    if build_sha!='058aa84b25035fde26c1d0fd7881160712b81d3eb84ea7f23eeabe03b3814976' or build.get('source_freeze_sha256')!=FREEZE:
        raise RuntimeError('CURRENT_BUILD_MANIFEST_MISMATCH')
    build_items=[('evidence/build/manifest.json',{'sha256':build_sha,'bytes':build_size,'archived_path':'evidence/build/manifest.json','kind':'canonical_build_manifest'})]
    for key in ('worker_package_path','telemetry_layer_path'):
        rel=build.get(key)
        if not isinstance(rel,str) or not rel.startswith('evidence/build/artifacts/'+FREEZE+'/'):
            raise RuntimeError(f'BUILD_ARTIFACT_PATH_INVALID:{key}')
        p=ROOT/rel;sha,size=ident(p)
        expected=build.get('package_sha256' if key=='worker_package_path' else 'telemetry_layer_sha256')
        if sha!=expected:raise RuntimeError(f'BUILD_ARTIFACT_IDENTITY_MISMATCH:{key}')
        build_items.append((rel,{'sha256':sha,'bytes':size,'archived_path':rel,'kind':'current_build_artifact'}))
    total=sum(r['bytes'] for _,r in selected+refs+build_items)
    if total>MAX_BYTES:raise RuntimeError('SOURCE_SNAPSHOT_LIMIT_256_MIB')
    OUT.mkdir(mode=0o700)
    manifest=[]
    for rel,row in selected+refs+build_items:
        pp=PurePosixPath(rel)
        if pp.is_absolute() or '..' in pp.parts:raise RuntimeError(f'UNSAFE_SOURCE_PATH:{rel}')
        src=ROOT/row['archived_path']
        if src.is_symlink() or not src.is_file():raise RuntimeError(f'SOURCE_NOT_REGULAR:{src}')
        sha,size=ident(src)
        if (sha,size)!=(row['sha256'],row['bytes']):raise RuntimeError(f'SOURCE_IDENTITY_MISMATCH:{rel}')
        dst=OUT/rel;dst.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(src,dst)
        if ident(dst)!=(sha,size):raise RuntimeError(f'COPIED_SOURCE_IDENTITY_MISMATCH:{rel}')
        kind=row.get('kind','reference_provenance' if rel in {x[0] for x in refs} else 'freeze_bound_source')
        manifest.append({'path':rel,'sha256':sha,'bytes':size,'identity_scope':kind})
    value={'schema_version':1,'status':'CURRENT_FREEZE_AND_BUILD_BOUNDED_SOURCE_VIEW_PREPARED','source_freeze_sha256':FREEZE,'build_manifest_sha256':'058aa84b25035fde26c1d0fd7881160712b81d3eb84ea7f23eeabe03b3814976','selected_file_count':len(manifest),'selected_bytes':total,'scope':'Python/config source, worker request schema, two bounded runtime source files, Q3/Q9 SF1 reference provenance, canonical build manifest and worker/layer ZIPs. Not full source or data closure.','files':manifest}
    (OUT/'snapshot-manifest.json').write_text(json.dumps(value,sort_keys=True,indent=2)+'\n')
    print(json.dumps({'status':value['status'],'path':str(OUT),'selected_file_count':len(manifest),'selected_bytes':total},sort_keys=True))
if __name__=='__main__':main()
