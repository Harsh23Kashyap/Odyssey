#!/usr/bin/env python3
"""Inventory bounded image archive member metadata without extracting files."""
from __future__ import annotations
import argparse, hashlib, json, os, tarfile
from pathlib import Path, PurePosixPath

MAX_ARCHIVE_BYTES = 512 * 1024 * 1024
MAX_MEMBERS = 400_000
MAX_DECLARED_BYTES = 2 * 1024 * 1024 * 1024
MAX_SELECTED_ROWS = 100_000
PREFIXES = (
    "var/lang/", "var/runtime/", "usr/local/bin/python", "usr/local/lib/python",
    "usr/bin/python", "usr/lib/python", "usr/lib64/", "lib64/", "lib/",
    "etc/pki/", "etc/ssl/", "etc/ld.so", "usr/lib/ssl/", "usr/share/ca-certificates/",
)


def digest_file(path: Path) -> str:
    h=hashlib.sha256()
    with path.open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''): h.update(b)
    return h.hexdigest()


def norm_name(name: str) -> str:
    # Archive names commonly start with ./; preserve absolute/traversal evidence.
    while name.startswith('./'): name=name[2:]
    p=PurePosixPath(name)
    if p.is_absolute() or '..' in p.parts or '\\' in name:
        return '!UNSAFE!'+name
    return str(p)


def matches(name: str) -> bool:
    base=PurePosixPath(name).name
    return (name.startswith(PREFIXES) or name in ('etc/ld.so.cache','etc/ld.so.conf','var','var/lang')
            or name.startswith('var/lang/')
            or (base.startswith('.wh.') and (name.startswith('var/') or name in ('.wh.var',))))


def inspect_image(archive: Path, recovery: dict) -> dict:
    if archive.stat().st_size > MAX_ARCHIVE_BYTES: raise ValueError('outer image archive exceeds 512 MiB')
    verified=recovery.get('verification',{})
    if recovery.get('status')!='VERIFIED_DAEMONLESS_PINNED_IMAGE_ARCHIVE': raise ValueError('image archive recovery receipt is not verified')
    if verified.get('archive_sha256')!=digest_file(archive) or verified.get('archive_bytes')!=archive.stat().st_size: raise ValueError('archive does not match recovery receipt')
    with tarfile.open(archive,mode='r:*') as indexed:
        manifest_member=indexed.extractfile('manifest.json')
        if manifest_member is None: raise ValueError('legacy archive lacks manifest.json')
        raw=manifest_member.read(8*1024*1024+1)
        if len(raw)>8*1024*1024: raise ValueError('legacy manifest exceeds metadata cap')
        manifest=json.loads(raw)
    if not isinstance(manifest,list) or len(manifest)!=1 or not isinstance(manifest[0].get('Layers'),list): raise ValueError('malformed legacy manifest')
    expected_layers=manifest[0]['Layers']
    receipt_layers=recovery.get('verification',{}).get('legacy_archive_manifest',{}).get('Layers')
    if expected_layers!=receipt_layers or len(expected_layers)!=len(verified.get('layers',[])): raise ValueError('legacy manifest layer order differs from verified recovery receipt')
    layer_order={name:i for i,name in enumerate(expected_layers)}
    if len(layer_order)!=len(expected_layers): raise ValueError('duplicate layer path in legacy manifest')
    layers=[]; member_count=0; declared_total=0; selected=[]; outer_names=set(); encountered=[]
    with tarfile.open(archive,mode='r|*') as outer:
        for m in outer:
            if not m.isfile(): raise ValueError('unexpected non-file outer image archive member')
            if m.name in outer_names: raise ValueError('duplicate outer archive member')
            outer_names.add(m.name)
            if not m.name.endswith('/layer.tar'): continue
            if m.name not in layer_order: raise ValueError('unlisted layer member in outer archive: '+m.name)
            layer_index=layer_order[m.name]
            encountered.append(m.name)
            f=outer.extractfile(m)
            if f is None: raise ValueError('cannot stream layer')
            layer_files=0; layer_bytes=0; selected_start=len(selected)
            with tarfile.open(fileobj=f,mode='r|') as inner:
                for item in inner:
                    member_count+=1
                    if member_count>MAX_MEMBERS: raise ValueError('expanded member count exceeds cap')
                    size=max(0,int(item.size)); declared_total+=size; layer_bytes+=size; layer_files+=1
                    if declared_total>MAX_DECLARED_BYTES: raise ValueError('declared expanded file bytes exceed 2 GiB inspection cap')
                    name=norm_name(item.name)
                    if matches(name):
                        if len(selected)>=MAX_SELECTED_ROWS: raise ValueError('selected metadata rows exceed cap')
                        kind=('file' if item.isfile() else 'symlink' if item.issym() else 'hardlink' if item.islnk() else 'directory' if item.isdir() else 'other')
                        selected.append({'layer_index':layer_index,'path':name,'type':kind,'mode':oct(item.mode),'size':size,'linkname':item.linkname or None,'whiteout':PurePosixPath(name).name.startswith('.wh.')})
                # tarfile stream has consumed the member; drain any trailing padding.
                while f.read(1024*1024): pass
            layers.append({'index':layer_index,'outer_member':m.name,'outer_bytes':m.size,'member_count':layer_files,'declared_file_bytes':layer_bytes,'selected_member_count':len(selected)-selected_start})
    if set(encountered)!=set(expected_layers) or len(encountered)!=len(expected_layers): raise ValueError('outer layer members do not exactly match legacy manifest Layers array')
    layers.sort(key=lambda row:row['index'])
    return {'legacy_layer_order_source':'manifest.json Layers array','image_reference':recovery.get('image_reference'),'archive_path':str(archive),'archive_bytes':archive.stat().st_size,'archive_sha256':verified['archive_sha256'],'config_sha256':verified.get('config_sha256'),'layer_count':len(layers),'layers':layers,'expanded_member_count':member_count,'expanded_declared_file_bytes':declared_total,'selected_prefixes':list(PREFIXES)+['var/lang exact root and overlay whiteouts under /var or /'],'selected_member_rows':selected,'extraction_performed':False,'limits':{'archive_bytes':MAX_ARCHIVE_BYTES,'member_count':MAX_MEMBERS,'declared_file_bytes':MAX_DECLARED_BYTES,'selected_rows':MAX_SELECTED_ROWS}}


def main() -> int:
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--image-name',choices=('provided-al2023','python312'),required=True)
    ap.add_argument('--archive',type=Path,required=True)
    ap.add_argument('--recovery-receipt',type=Path,required=True)
    ap.add_argument('--output',type=Path,required=True)
    a=ap.parse_args()
    out=a.output.expanduser().absolute()
    if out.exists() or out.is_symlink(): raise FileExistsError(f'refusing to overwrite {out}')
    rec=json.loads(a.recovery_receipt.read_text())
    data=inspect_image(a.archive,rec); data['image_name']=a.image_name
    out.parent.mkdir(parents=True,exist_ok=True)
    with out.open('x',encoding='utf-8') as f: json.dump(data,f,indent=2,sort_keys=True); f.write('\n')
    print(json.dumps({'status':'MEMBER_METADATA_INVENTORIED_NO_EXTRACTION','image_name':a.image_name,'output':str(out),'archive_sha256':data['archive_sha256'],'layer_count':data['layer_count'],'expanded_member_count':data['expanded_member_count'],'selected_member_rows':len(data['selected_member_rows'])},sort_keys=True))
    return 0
if __name__=='__main__': raise SystemExit(main())
