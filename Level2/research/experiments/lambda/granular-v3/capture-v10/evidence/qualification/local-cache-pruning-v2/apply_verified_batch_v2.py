#!/usr/bin/env python3
"""Fail-closed apply helper for root review. Default is read-only; never run --apply without review."""
from __future__ import annotations
import argparse, datetime, hashlib, json, os, pathlib, subprocess, sys

ROOT=pathlib.Path(__file__).resolve().parents[3]
MEM=ROOT/'evidence/qualification/memory-probe'
HERE=ROOT/'evidence/qualification/local-cache-pruning-v2'
MANIFEST=HERE/'pruning-manifest.json'
V1=ROOT/'evidence/qualification/local-cache-pruning-v1/pruning-manifest.json'
EXPECTED_V2='557a53a5bb51266ed3edaeb89cac6f4de013af73f77429aa755f233e1fe9fe43'
EXPECTED_V1='5deef1b6161a6e712fa5e0ce90dc18dd4405d3b7ca416801f17033ea9477e17d'
SEALED_PARENT=MEM/'full-system-x86-v1/run-003/offline-run.qcow2'
SEALED_PARENT_SHA='5a0a0321726472b76b64b16ec20838cf5d7410a1fbcf863e8719bbfbb831c5d7'
JOURNAL_DIR=HERE/'apply-journal-v2'

class Refusal(RuntimeError): pass

def file_hash(path:pathlib.Path):
    h=hashlib.sha256(); n=0
    with path.open('rb') as f:
        for b in iter(lambda:f.read(8*1024*1024),b''):
            n+=len(b); h.update(b)
    s=path.stat()
    return n,h.hexdigest(),getattr(s,'st_blocks',0)*512

def hash_bytes(data:bytes): return hashlib.sha256(data).hexdigest()
def load_json(path): return json.loads(path.read_text())
def path_key(path): return os.path.abspath(os.fspath(path))

def fsync_dir(path:pathlib.Path):
    fd=os.open(path,os.O_RDONLY)
    try: os.fsync(fd)
    finally: os.close(fd)

def active_blockers():
    out=subprocess.check_output(['ps','-A','-o','pid=,comm='],text=True)
    blockers=[]
    for line in out.splitlines():
        bits=line.strip().split(None,1)
        if len(bits)<2: continue
        pid,comm=bits[0],pathlib.Path(bits[1]).name.lower()
        if comm in {'cargo','rustc','qemu','qemu-system-x86_64','qemu-system-aarch64','qemu-system-arm','qemu-system-riscv64'} or comm.startswith('qemu-system-'):
            blockers.append({'pid':pid,'comm':comm})
    return blockers

def qemu_chain(path:pathlib.Path):
    raw=subprocess.check_output(['qemu-img','info','--output=json','--backing-chain',str(path)],text=True)
    nodes=json.loads(raw)
    chain=[path_key(n['filename']) for n in nodes if n.get('filename')]
    if not chain or chain[0]!=path_key(path): raise Refusal(f'Unexpected qcow backing chain for {path}: {chain}')
    return chain

def member_index_entry(idx,path):
    entries=idx.get('selected_files',idx.get('files',[]))
    entry=next((e for e in entries if e.get('path')==path),None)
    if entry is None and idx.get('raw_output',{}).get('path')==path:
        entry=idx['raw_output']
    return entry

def validate():
    mbytes=MANIFEST.read_bytes()
    if hash_bytes(mbytes)!=EXPECTED_V2: raise Refusal('v2 manifest SHA mismatch; refusing to prune')
    v1bytes=V1.read_bytes()
    if hash_bytes(v1bytes)!=EXPECTED_V1: raise Refusal('v1 manifest SHA mismatch; refusing to use its candidate paths')
    manifest=json.loads(mbytes); old=json.loads(v1bytes)
    if manifest.get('classification')!='READ_ONLY_VERIFIED_PRUNING_CANDIDATES_NOT_DELETED': raise Refusal('unexpected v2 manifest classification')
    rows=manifest.get('candidates',[])
    if len(rows)!=11: raise Refusal(f'expected 11 v2 candidates, got {len(rows)}')
    old_paths={path_key(pathlib.Path(r['path'])) for r in old.get('candidates',[])}
    candidates={path_key(pathlib.Path(r['path'])) for r in rows}
    if len(candidates)!=len(rows): raise Refusal('duplicate v2 candidate path')
    if old_paths & candidates: raise Refusal('v2 list overlaps v1; refusing stale/repeated prune')
    # Verify the sealed parent and query its complete backing chain. Parent/ancestors are immutable guards.
    if not SEALED_PARENT.is_file() or file_hash(SEALED_PARENT)[1]!=SEALED_PARENT_SHA: raise Refusal('sealed parent identity mismatch')
    protected=set(qemu_chain(SEALED_PARENT))
    # Include all complete backing-chain ancestors recorded in v2 and re-query the current qcow leaf chains.
    for row in rows:
        for p in row.get('backing_chain',[])[1:]:
            if p: protected.add(path_key(pathlib.Path(p)))
    for row in old.get('candidates',[]):
        p=pathlib.Path(row['path'])
        if p.suffix=='.qcow2' and p.exists():
            protected.update(qemu_chain(p)[1:])
    for row in rows:
        p=pathlib.Path(row['path'])
        if p.suffix=='.qcow2':
            chain=qemu_chain(p)
            if chain[1:] != [path_key(pathlib.Path(x)) for x in row.get('backing_chain',[])[1:]]:
                raise Refusal(f'qcow backing chain changed since manifest: {p}')
            protected.update(chain[1:])
    if candidates & protected: raise Refusal('candidate path is a backing-chain ancestor or sealed parent')
    # Only allow the exact paths committed in the reviewed manifest, in the workspace or the qualification tmp root.
    allowed_roots=[path_key(ROOT/'evidence/qualification/memory-probe'),'/tmp/edinburgh-qual']
    verified=[]
    for row in rows:
        p=pathlib.Path(row['path'])
        key=path_key(p)
        if not any(key==root or key.startswith(root.rstrip('/')+'/') for root in allowed_roots): raise Refusal('candidate outside exact allowed roots: '+key)
        if p.is_symlink() or not p.is_file(): raise Refusal('candidate missing, symlink, or non-regular file: '+key)
        st=p.stat()
        if st.st_nlink!=1: raise Refusal('candidate has multiple hard links: '+key)
        n,h,allocated=file_hash(p)
        if (n,h)!=(row['bytes'],row['sha256']): raise Refusal('local candidate hash/size changed: '+key)
        recpath=pathlib.Path(row['receipt']['path']); idxpath=pathlib.Path(row['selection_index']['path'])
        rec=load_json(recpath); idx=load_json(idxpath)
        if hash_bytes(recpath.read_bytes())!=row['receipt']['sha256']: raise Refusal('receipt file changed: '+str(recpath))
        if hash_bytes(idxpath.read_bytes())!=row['selection_index']['sha256']: raise Refusal('selection index file changed: '+str(idxpath))
        idx_size=idxpath.stat().st_size
        if idx_size!=row['selection_index']['bytes']: raise Refusal('selection index size changed: '+str(idxpath))
        ro=row['remote_archive']
        obj=next((o for o in rec.get('objects',[]) if o.get('key')==ro['key'] and o.get('full_get_sha256_verified') is True and o.get('sha256')==ro['sha256'] and o.get('bytes')==ro['bytes']),None)
        if obj is None: raise Refusal('remote archive full-GET receipt mismatch: '+ro['key'])
        index_row=row['selection_index']
        iobj=next((o for o in rec.get('objects',[]) if o.get('key')==index_row['remote_key'] and o.get('full_get_sha256_verified') is True and o.get('sha256')==index_row['sha256'] and o.get('bytes')==idx_size),None)
        if iobj is None: raise Refusal('selection index lacks matching full-GET receipt: '+str(idxpath))
        member=row.get('member_path')
        if row['coverage_kind'].startswith('selected_member:'):
            if member is None: raise Refusal('member path missing from candidate row')
            ent=member_index_entry(idx,member)
            if not ent or (ent.get('bytes'),ent.get('sha256'))!=(n,h): raise Refusal('archive member path/size/SHA mismatch: '+str(p))
        else:
            if (n,h)!=(ro['bytes'],ro['sha256']): raise Refusal('packet does not match remote archive object: '+str(p))
        verified.append({'path':key,'bytes':n,'sha256':h,'allocated_bytes_estimate':allocated,'member_path':member,'archive_key':ro['key'],'archive_sha256':ro['sha256'],'index_key':index_row['remote_key'],'index_sha256':index_row['sha256']})
    blockers=active_blockers()
    if blockers: raise Refusal('active cargo/rustc/QEMU process detected: '+json.dumps(blockers))
    # lsof is read-only and fails closed if any process currently has a candidate open.
    for row in verified:
        cp=subprocess.run(['lsof','-t',row['path']],capture_output=True,text=True)
        if cp.returncode==0 and cp.stdout.strip(): raise Refusal('candidate is open by a process: '+row['path']+' pids='+cp.stdout.strip())
        if cp.returncode not in (0,1): raise Refusal('could not establish candidate open-file state with lsof for '+row['path'])
    return manifest,verified,sorted(protected)

def append_fsynced(fd,record):
    data=(json.dumps(record,sort_keys=True,separators=(',',':'))+'\n').encode()
    view=memoryview(data)
    while view:
        written=os.write(fd,view)
        if written<=0: raise OSError('short write to unlink journal')
        view=view[written:]
    os.fsync(fd)

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--apply',action='store_true',help='Actually unlink only the exact candidates after all preflight checks pass. Default is read-only dry-run.')
    args=ap.parse_args()
    manifest,verified,protected=validate()
    if not args.apply:
        print(json.dumps({'status':'PREFLIGHT_PASS_DRY_RUN_ONLY','manifest_sha256':EXPECTED_V2,'candidate_count':len(verified),'logical_bytes':sum(x['bytes'] for x in verified),'allocated_bytes_estimate':sum(x['allocated_bytes_estimate'] for x in verified),'protected_backing_paths':protected,'candidates':verified},indent=2,sort_keys=True))
        return 0
    JOURNAL_DIR.mkdir(mode=0o700,exist_ok=False)
    fsync_dir(JOURNAL_DIR.parent)
    jpath=JOURNAL_DIR/'unlink-journal.jsonl'
    fd=os.open(jpath,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    try:
        append_fsynced(fd,{'event':'batch_preflight_passed','utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'manifest_sha256':EXPECTED_V2,'candidate_count':len(verified),'candidates':verified,'protected_backing_paths':protected})
        fsync_dir(JOURNAL_DIR)
        for row in verified:
            p=pathlib.Path(row['path'])
            if p.is_symlink() or not p.is_file(): raise Refusal('candidate changed type before unlink: '+str(p))
            n,h,_=file_hash(p)
            if (n,h)!=(row['bytes'],row['sha256']): raise Refusal('candidate changed before unlink: '+str(p))
            append_fsynced(fd,{'event':'unlink_intent','utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'path':str(p),'bytes':n,'sha256':h})
            p.unlink()
            fsync_dir(p.parent)
            append_fsynced(fd,{'event':'unlinked','utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'path':str(p),'bytes':n,'sha256':h})
        append_fsynced(fd,{'event':'batch_complete','utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'manifest_sha256':EXPECTED_V2,'unlinked_count':len(verified)})
    finally:
        os.close(fd)
    fsync_dir(JOURNAL_DIR)
    print(json.dumps({'status':'APPLIED','journal':str(jpath),'unlinked_count':len(verified)},sort_keys=True))
    return 0

if __name__=='__main__':
    try: raise SystemExit(main())
    except Refusal as exc:
        print('REFUSED: '+str(exc),file=sys.stderr); raise SystemExit(2)
