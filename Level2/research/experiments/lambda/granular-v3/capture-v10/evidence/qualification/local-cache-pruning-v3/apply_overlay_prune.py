#!/usr/bin/env python3
"""Fail-closed overlay leaf pruning; requires completed archive receipts and explicit --apply."""
from __future__ import annotations
import argparse,hashlib,json,pathlib,subprocess,os,time

ROOT=pathlib.Path(__file__).resolve().parents[3]
BASE=pathlib.Path(__file__).resolve().parent
PARENT_SHA='5a0a0321726472b76b64b16ec20838cf5d7410a1fbcf863e8719bbfbb831c5d7'
PARENT_PATH='evidence/qualification/memory-probe/full-system-x86-v1/run-003/offline-run.qcow2'
PARENT_BYTES=473563136
ANCESTORS={PARENT_PATH,'evidence/qualification/memory-probe/full-system-x86-v1/run-003/guest.qcow2',
 'evidence/qualification/memory-probe/full-system-x86-v1/downloads-001/noble-server-cloudimg-amd64.img'}
PACKETS=[BASE/'archive-overlay-packet-v1',BASE/'archive-overlay-packet-v2',BASE/'archive-overlay-packet-v3']
EXPECTED_ARCHIVE_RECEIPTS={
 'archive-overlay-packet-v1':'14e3f65d45f84cba7e8c88acfd964f53d0c0f4161960854b76a0a3ed7f000ea4',
 'archive-overlay-packet-v2':'75bc1d42dbe17732f739f1269d5e08d6e1deef61677bea7c8cc0b51d19ef64b7',
 'archive-overlay-packet-v3':'b1600548a8d9d6830682347fbdd93721edbb1a4204ecddb2e4ac5c9ff3d57835',
}

def sha(p):
 h=hashlib.sha256();n=0
 with pathlib.Path(p).open('rb') as f:
  while b:=f.read(4*1024*1024):n+=len(b);h.update(b)
 return h.hexdigest(),n
def alive():
 p=subprocess.run(['ps','-axo','command'],check=True,capture_output=True,text=True).stdout
 return [x for x in p.splitlines() if any(t in x for t in ('qemu-system','cargo build','cargo test','rustc ','cargo lambda')) and 'apply_overlay_prune.py' not in x]
def read_pair(directory):
 mpath=directory/'overlay-chain-manifest.json';rpath=directory/'archive-receipt.json'
 if not mpath.is_file() or not rpath.is_file():raise RuntimeError('ARCHIVE_PAIR_MISSING:'+str(directory))
 manifest=json.loads(mpath.read_text());receipt=json.loads(rpath.read_text());msha=sha(mpath)[0]
 expected_receipt=EXPECTED_ARCHIVE_RECEIPTS.get(directory.name)
 if not expected_receipt or sha(rpath)[0]!=expected_receipt:raise RuntimeError('ARCHIVE_RECEIPT_SHA_NOT_PINNED:'+str(directory))
 if receipt.get('manifest_sha256')!=msha or receipt.get('local_prune_performed') is not False:raise RuntimeError('ARCHIVE_MANIFEST_RECEIPT_BINDING_FAILED:'+str(directory))
 if manifest.get('protected_parent',{}).get('path')!=PARENT_PATH or manifest.get('protected_parent',{}).get('sha256')!=PARENT_SHA:
  raise RuntimeError('ARCHIVE_SEALED_PARENT_BINDING_FAILED:'+str(directory))
 if directory.name=='archive-overlay-packet-v1':
  if receipt.get('status')!='ARCHIVED_FULL_GET_VERIFIED_LOCAL_FILES_RETAINED':raise RuntimeError('V1_ARCHIVE_NOT_COMPLETE')
  if len(manifest.get('leaves',[]))!=3 or len(receipt.get('items',[]))!=4:raise RuntimeError('V1_EXPECTED_THREE_LEAVES_PLUS_MANIFEST')
  for x in receipt.get('items',[]):
   if x.get('full_get_sha256_verified') is not True:raise RuntimeError('V1_FULL_GET_FALSE')
  bypath={x['path']:x for x in manifest.get('leaves',[])}
  for rel,row in bypath.items():
   chain=row.get('backing_chain',[])
   if len(chain)<4 or chain[1].get('path')!=PARENT_PATH or chain[1].get('sha256')!=PARENT_SHA or not ANCESTORS.issubset({x.get('path') for x in chain[1:]}):
    raise RuntimeError('V1_MANIFEST_BACKING_CHAIN_INVALID:'+rel)
  candidates=[]
  for x in receipt['items']:
   p=x.get('path')
   if p in bypath:
    if (x.get('sha256'),x.get('bytes'))!=(bypath[p]['sha256'],bypath[p]['bytes']):raise RuntimeError('V1_LEAF_ARCHIVE_IDENTITY_MISMATCH:'+p)
    candidates.append({'path':p,'sha256':x['sha256'],'bytes':x['bytes'],'proof':x['key'],'archive_manifest_sha256':msha})
 elif directory.name in ('archive-overlay-packet-v2','archive-overlay-packet-v3'):
  if receipt.get('status')!='ARCHIVED_FULL_GET_AND_RECONSTRUCTED_HASH_VERIFIED_LOCAL_FILES_RETAINED':raise RuntimeError('COMPRESSED_ARCHIVE_NOT_COMPLETE:'+directory.name)
  expected_leaves=2 if directory.name=='archive-overlay-packet-v2' else 6
  if len(manifest.get('leaves',[]))!=expected_leaves or len(receipt.get('items',[]))!=expected_leaves+1:
   raise RuntimeError('COMPRESSED_ARCHIVE_ITEM_COUNT_MISMATCH:'+directory.name)
  manifest_item=next((x for x in receipt.get('items',[]) if x.get('source_path')==str(mpath.relative_to(ROOT))),None)
  if not manifest_item or manifest_item.get('full_get_sha256_verified') is not True or manifest_item.get('sha256')!=msha:
   raise RuntimeError('COMPRESSED_REMOTE_MANIFEST_FULL_GET_MISSING:'+directory.name)
  bypath={x['path']:x for x in manifest.get('leaves',[])}
  for rel,row in bypath.items():
   chain=row.get('backing_chain',[])
   if len(chain)<4 or chain[1].get('path')!=PARENT_PATH or chain[1].get('sha256')!=PARENT_SHA or not ANCESTORS.issubset({x.get('path') for x in chain[1:]}):
    raise RuntimeError('COMPRESSED_MANIFEST_BACKING_CHAIN_INVALID:'+rel)
  candidates=[]
  for x in receipt.get('items',[]):
   p=x.get('source_path')
   if p in bypath:
    if x.get('full_get_sha256_verified') is not True:raise RuntimeError('COMPRESSED_FULL_GET_FALSE:'+directory.name)
    if (x.get('decompressed_original_sha256'),x.get('decompressed_original_bytes'))!=(bypath[p]['sha256'],bypath[p]['bytes']):raise RuntimeError('COMPRESSED_RECONSTRUCTED_IDENTITY_MISMATCH:'+p)
    candidates.append({'path':p,'sha256':bypath[p]['sha256'],'bytes':bypath[p]['bytes'],'proof':x['key'],'archive_manifest_sha256':msha})
 if not candidates:raise RuntimeError('NO_ARCHIVED_LEAFS:'+str(directory))
 return manifest,candidates

def inspect_all_qcows(candidates):
 targets={str((ROOT/x['path']).resolve()):x['path'] for x in candidates}
 qcows=[]
 for base in [ROOT/'evidence/qualification',pathlib.Path('/tmp/edinburgh-qual')]:
  if base.exists():qcows.extend(p for p in base.rglob('*.qcow2') if p.is_file() and not p.is_symlink())
 refs=[]
 for p in sorted(set(qcows)):
  raw=subprocess.run(['/opt/homebrew/bin/qemu-img','info','--backing-chain','--output=json',str(p)],capture_output=True,text=True)
  if raw.returncode:raise RuntimeError('CANNOT_VERIFY_QCOW_CHAIN:'+str(p)+':'+raw.stderr[-400:])
  chain=json.loads(raw.stdout)
  for level in chain:
   back=level.get('filename')
   if back and str(pathlib.Path(back).resolve()) in targets and pathlib.Path(back).resolve()!=p.resolve():
    refs.append({'child':str(p),'candidate_backing':targets[str(pathlib.Path(back).resolve())]})
 if refs:raise RuntimeError('CANDIDATE_HAS_QCOW_DESCENDANTS:'+json.dumps(refs))

def main():
 ap=argparse.ArgumentParser();ap.add_argument('--apply',action='store_true');a=ap.parse_args()
 if alive():raise RuntimeError('ACTIVE_VM_OR_BUILD_PROCESS_PRESENT')
 parent=ROOT/PARENT_PATH
 if parent.is_symlink() or sha(parent)!=(PARENT_SHA,PARENT_BYTES):raise RuntimeError('ACTUAL_SEALED_PARENT_IDENTITY_CHANGED')
 packetdata=[read_pair(d) for d in PACKETS]
 candidates=[row for _,rows in packetdata for row in rows]
 if len({x['path'] for x in candidates})!=len(candidates):raise RuntimeError('DUPLICATE_OVERLAY_CANDIDATES')
 inspect_all_qcows(candidates)
 for x in candidates:
  raw=ROOT/x['path']
  if not raw.is_file() or raw.is_symlink():raise RuntimeError('UNSAFE_OR_MISSING_LOCAL_LEAF:'+x['path'])
  resolved=raw.resolve()
  if not resolved.is_relative_to(ROOT.resolve()):raise RuntimeError('LEAF_PATH_ESCAPE:'+x['path'])
  if sha(resolved)!=(x['sha256'],x['bytes']):raise RuntimeError('LOCAL_LEAF_IDENTITY_CHANGED:'+x['path'])
  if x['path'].endswith('/offline-run.qcow2') or x['sha256']==PARENT_SHA:raise RuntimeError('PROTECTED_PARENT_AS_LEAF')
  if not x['proof'] or not x['archive_manifest_sha256']:raise RuntimeError('REMOTE_PROOF_INCOMPLETE')
 if alive():raise RuntimeError('VM_OR_BUILD_STARTED_DURING_CHECK')
 report={'status':'READY_FOR_ROOT_REVIEW' if not a.apply else 'APPLYING','candidates':candidates,
         'total_bytes':sum(x['bytes'] for x in candidates),'local_delete':a.apply,
         'ancestors_protected':True,'qcow_descendant_scan':'PASS'}
 print(json.dumps(report,sort_keys=True))
 if a.apply:
  journal=BASE/f"overlay-prune-journal-{int(time.time())}.jsonl"
  with journal.open('x') as f:
   for x in candidates:
    p=ROOT/x['path'];f.write(json.dumps({'state':'ABOUT_TO_UNLINK',**x},sort_keys=True)+'\n');f.flush();os.fsync(f.fileno())
    p.unlink();fd=os.open(p.parent,os.O_RDONLY);os.fsync(fd);os.close(fd)
    f.write(json.dumps({'state':'UNLINKED',**x},sort_keys=True)+'\n');f.flush();os.fsync(f.fileno())
  print(json.dumps({'status':'APPLIED','journal':str(journal.relative_to(ROOT)),'deleted':len(candidates)},sort_keys=True))
if __name__=='__main__':main()
