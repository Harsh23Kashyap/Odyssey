#!/usr/bin/env python3
"""Fail-closed apply helper for v3 candidates. Not executed as part of preparation."""
from __future__ import annotations
import argparse, hashlib, json, os, pathlib, subprocess, sys, time

ROOT = pathlib.Path(__file__).resolve().parents[3]
BASE = pathlib.Path(__file__).resolve().parent
MANIFEST = BASE / "readonly-inventory.json"
EXPECTED_MANIFEST_SHA = "1ab47b6b0d8f6f976293211534f2b702f4a6ba24e88c8f6cd3fcebe90eedd250"

def sha(path: pathlib.Path) -> tuple[int, str]:
    h=hashlib.sha256(); n=0
    with path.open('rb') as f:
        while b:=f.read(1024*1024): n+=len(b);h.update(b)
    return n,h.hexdigest()

def fsync_dir(path: pathlib.Path) -> None:
    fd=os.open(path,os.O_RDONLY)
    try: os.fsync(fd)
    finally: os.close(fd)

def current_manifest():
    raw=MANIFEST.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=EXPECTED_MANIFEST_SHA: raise RuntimeError('INVENTORY_MANIFEST_SHA_CHANGED')
    d=json.loads(raw)
    if d.get('purpose')!='READ_ONLY_CANDIDATE_INVENTORY_NO_DELETION': raise RuntimeError('INVENTORY_SCOPE_CHANGED')
    return d

def active_builders():
    ps=subprocess.run(['ps','-axo','command'],check=True,capture_output=True,text=True).stdout
    forbidden=('cargo build','cargo test','rustc ','cargo lambda','qemu-system')
    return [line for line in ps.splitlines() if any(x in line for x in forbidden) and 'apply_reviewed_inventory.py' not in line]

def validate(d, mode):
    if active_builders(): raise RuntimeError('ACTIVE_BUILD_OR_VM_PROCESS_PRESENT')
    targets=d['target_cache_inventory']
    root=(ROOT/'target').resolve()
    if mode in {'target','all'}:
        current=[]
        for p in sorted((ROOT/'target').rglob('*')):
            if p.is_symlink(): raise RuntimeError('SYMLINK_IN_TARGET:'+str(p))
            if p.is_file():
                if not p.resolve().is_relative_to(root): raise RuntimeError('TARGET_PATH_ESCAPE:'+str(p))
                n,h=sha(p);current.append({'path':str(p.relative_to(ROOT)),'bytes':n,'sha256':h})
        if current!=targets: raise RuntimeError('TARGET_FILESET_OR_HASH_CHANGED')
    rows=d['sf1_input_candidates']
    for row in rows:
        raw=ROOT/row['path']
        if not raw.is_relative_to(ROOT) or raw.is_symlink() or not raw.is_file(): raise RuntimeError('UNSAFE_DATASET_CANDIDATE:'+row['path'])
        if any(parent.is_symlink() for parent in raw.parents if parent != ROOT.parent): raise RuntimeError('SYMLINK_PARENT_IN_DATASET_PATH:'+row['path'])
        p=raw.resolve()
        if not p.is_relative_to(ROOT.resolve()): raise RuntimeError('DATASET_PATH_ESCAPE:'+row['path'])
        n,h=sha(p)
        if (n,h)!=(row['bytes'],row['sha256']): raise RuntimeError('DATASET_CANDIDATE_CHANGED:'+row['path'])
        proof=row['canonical_remote_full_get_proof']
        rpraw=ROOT/proof['receipt']
        if rpraw.is_symlink() or any(parent.is_symlink() for parent in rpraw.parents if parent != ROOT.parent): raise RuntimeError('SYMLINK_FULL_GET_RECEIPT_PATH:'+proof['receipt'])
        rp=rpraw.resolve()
        if not rp.is_relative_to(ROOT.resolve()) or sha(rp)[1]!=proof['receipt_sha256']: raise RuntimeError('FULL_GET_RECEIPT_CHANGED:'+proof['receipt'])
        rd=json.loads(rp.read_text())
        if rd.get('verification')!='DOWNLOADED_FULL_OBJECT_SHA256' or rd.get('expected_sha256')!=h or rd.get('bytes')!=n:
            raise RuntimeError('FULL_GET_RECEIPT_NOT_MATCHING:'+proof['receipt'])
        if rd.get('key')!=proof['key'] or rd.get('bucket')!=proof['bucket'] or rd.get('version_state')!='UNVERSIONED':
            raise RuntimeError('REMOTE_INPUT_IDENTITY_CHANGED:'+proof['receipt'])
    return rows, targets if mode in {'target','all'} else []

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--mode',choices=['datasets','target','all'],required=True)
    ap.add_argument('--apply',action='store_true',help='Required to delete; without it only validates and prints candidate counts.')
    args=ap.parse_args();d=current_manifest();rows,targets=validate(d,args.mode)
    paths=([ROOT/x['path'] for x in rows] if args.mode in {'datasets','all'} else [])
    paths += ([ROOT/x['path'] for x in targets] if args.mode in {'target','all'} else [])
    print(json.dumps({'status':'READY_FOR_REVIEW' if not args.apply else 'APPLYING','mode':args.mode,
                      'manifest_sha256':EXPECTED_MANIFEST_SHA,'candidate_count':len(paths),
                      'candidate_bytes':sum(p.stat().st_size for p in paths),'deletion_performed':False},sort_keys=True))
    if not args.apply:return
    journal=BASE/f"apply-journal-{args.mode}-{int(time.time())}.jsonl"
    with journal.open('x') as jf:
        os.chmod(journal,0o600)
        for p in paths:
            n,h=sha(p)
            record={'path':str(p),'bytes':n,'sha256':h,'manifest_sha256':EXPECTED_MANIFEST_SHA,'state':'ABOUT_TO_UNLINK'}
            jf.write(json.dumps(record,sort_keys=True)+'\n');jf.flush();os.fsync(jf.fileno())
            p.unlink();fsync_dir(p.parent)
            record['state']='UNLINKED';jf.write(json.dumps(record,sort_keys=True)+'\n');jf.flush();os.fsync(jf.fileno())
    print(json.dumps({'status':'APPLIED','journal':str(journal),'deleted':len(paths)},sort_keys=True))
if __name__=='__main__':main()
