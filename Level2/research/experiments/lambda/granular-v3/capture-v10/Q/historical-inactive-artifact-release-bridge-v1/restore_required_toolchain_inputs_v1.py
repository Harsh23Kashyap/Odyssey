"""Restore two verification inputs from retained exact source CAS, no network."""
from pathlib import Path
import datetime
import hashlib
import json
import os
import shutil
import stat

cap = Path(__file__).resolve().parents[2]
out = Path(__file__).resolve().parent / 'required-toolchain-restore-v1'
out.mkdir(exist_ok=False)
inventory = json.loads((cap / 'Q/historical-inactive-artifact-preservation-v4/inventory-v4.json').read_bytes())
rows = {r['path']:r for r in inventory['members']}
wanted = ['evidence/build/toolchain/cargo-lambda-v1.9.2.aarch64-apple-darwin.tar.gz','evidence/build/toolchain/zig-wheel/ziglang-0.14.1-py3-none-macosx_12_0_arm64.whl']
def write(name, data):
    with (out / name).open('x') as f:
        json.dump(data,f,sort_keys=True,indent=2)
        f.write('\n')
write('STARTED.json',{'utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'reason':'Two released archives remain required by the normal hosted native verification provenance check; restore exact retained CAS bytes.','paths':wanted,'network_calls':0,'query_invoked':False})
result=[]
for rel in wanted:
    row=rows[rel]
    source=cap / 'evidence/source/objects' / row['sha256']
    target=cap / rel
    assert source.is_file() and not source.is_symlink() and not target.exists()
    assert source.stat().st_size == row['bytes'] and hashlib.sha256(source.read_bytes()).hexdigest() == row['sha256']
    temp=target.with_name(target.name+'.cas-restore-v1.tmp')
    with source.open('rb') as src, temp.open('xb') as dst:
        shutil.copyfileobj(src,dst,1024*1024)
        dst.flush(); os.fsync(dst.fileno())
    os.chmod(temp,stat.S_IMODE(row['mode']))
    os.chown(temp,row['uid'],row['gid'])
    os.utime(temp,ns=(row['mtime_ns'],row['mtime_ns']))
    assert hashlib.sha256(temp.read_bytes()).hexdigest() == row['sha256']
    os.link(temp,target); temp.unlink()
    fd=os.open(target.parent,os.O_RDONLY)
    try: os.fsync(fd)
    finally: os.close(fd)
    result.append({'path':rel,'bytes':row['bytes'],'sha256':row['sha256'],'source_cas':str(source.relative_to(cap)),'original_mode_uid_gid_mtime_restored':True})
write('result-v1.json',{'status':'TWO_REQUIRED_TOOLCHAIN_INPUTS_RESTORED_FROM_EXACT_RETAINED_CAS','restored':result,'network_calls':0,'query_invoked':False,'prior_release_receipts_preserved':True})
print(json.dumps({'status':'TWO_REQUIRED_TOOLCHAIN_INPUTS_RESTORED_FROM_EXACT_RETAINED_CAS','bytes':sum(r['bytes'] for r in result)}))
