#!/usr/bin/env python3
"""Archive three consumed QEMU overlay leaves; never prunes local files or backing images."""
from __future__ import annotations
import base64, hashlib, json, os, pathlib, subprocess, tempfile, time
import argparse

ROOT=pathlib.Path(__file__).resolve().parents[3]
OUT=pathlib.Path(__file__).resolve().parent/'archive-overlay-packet-v1'
BUCKET='harsh-lambda-full-v1-356764711652'; OWNER='356764711652'; REGION='us-west-1'; PROFILE='edinburgh-shyam'
PREFIX='campaigns/lambda-granular-v3-capture-r10/qualification-host/cache-prune-v1/qemu-overlay-leaves'
EXPECTED_PARENT_SHA='5a0a0321726472b76b64b16ec20838cf5d7410a1fbcf863e8719bbfbb831c5d7'
LEAF_RELS=[
 'evidence/qualification/memory-probe/full-bootstrap-x86-v8-prepared/run-001/fresh-overlay.qcow2',
 'evidence/qualification/memory-probe/full-bootstrap-x86-v9-prepared/run-001/fresh-overlay.qcow2',
 'evidence/qualification/memory-probe/full-bootstrap-x86-v9-serial-prepared/run-002/fresh-overlay.qcow2',
]
PROTECTED_ANCESTORS={
 'evidence/qualification/memory-probe/full-system-x86-v1/run-003/offline-run.qcow2',
 'evidence/qualification/memory-probe/full-system-x86-v1/run-003/guest.qcow2',
 'evidence/qualification/memory-probe/full-system-x86-v1/downloads-001/noble-server-cloudimg-amd64.img',
}

def digest(p):
 h=hashlib.sha256();n=0
 with p.open('rb') as f:
  while b:=f.read(4*1024*1024):n+=len(b);h.update(b)
 return h.hexdigest(),n

def aws(args):
 cp=subprocess.run(['aws',*args,'--profile',PROFILE,'--region',REGION,'--output','json'],capture_output=True,text=True)
 if cp.returncode: raise RuntimeError(f'AWS {args[0:2]} failed ({cp.returncode}): {cp.stderr[-1200:]}')
 return json.loads(cp.stdout) if cp.stdout.strip() else {}

def put_get(path,key,sha,size,extra):
 checksum=base64.b64encode(bytes.fromhex(sha)).decode('ascii')
 args=['s3api','put-object','--bucket',BUCKET,'--expected-bucket-owner',OWNER,'--key',key,'--body',str(path),
       '--if-none-match','*','--checksum-algorithm','SHA256','--checksum-sha256',checksum,
       '--metadata',json.dumps({'sha256':sha,'bytes':str(size),**extra},separators=(',',':'))]
 try:
  response=aws(args);state='CREATED_IF_NONE_MATCH';version=response.get('VersionId')
 except RuntimeError as put_error:
  head=aws(['s3api','head-object','--expected-bucket-owner',OWNER,'--bucket',BUCKET,'--key',key,'--checksum-mode','ENABLED'])
  if head.get('ContentLength')!=size or head.get('Metadata',{}).get('sha256')!=sha or head.get('Metadata',{}).get('bytes')!=str(size):
   raise RuntimeError('EXISTING_REMOTE_OBJECT_CONFLICT:'+key) from put_error
  state='EXISTING_IDENTITY_RECONCILED';version=head.get('VersionId')
 with tempfile.TemporaryDirectory(prefix='overlay-full-get-') as td:
  dst=pathlib.Path(td)/'body'
  get=['s3api','get-object','--expected-bucket-owner',OWNER,'--bucket',BUCKET,'--key',key]
  if version:get+=['--version-id',version]
  aws(get+[str(dst)])
  got,n=digest(dst)
 if (got,n)!=(sha,size):raise RuntimeError('FULL_GET_MISMATCH:'+key)
 return {'key':key,'sha256':got,'bytes':n,'write_status':state,'version_id':version,'full_get_sha256_verified':True}

def main():
 parser=argparse.ArgumentParser();parser.add_argument('--preflight-only',action='store_true');args=parser.parse_args()
 procs=subprocess.run(['ps','-axo','command'],check=True,capture_output=True,text=True).stdout
 if any(any(t in row for t in ('qemu-system','cargo build','cargo test','rustc ','cargo lambda')) for row in procs.splitlines()):
  raise RuntimeError('ACTIVE_VM_OR_BUILD_PROCESS_PRESENT')
 qemu=ROOT/'evidence/qualification/memory-probe/full-system-x86-v1/run-003'
 parent_sha,parent_bytes=digest(qemu/'offline-run.qcow2')
 if parent_sha!=EXPECTED_PARENT_SHA:raise RuntimeError('SEALED_PARENT_IDENTITY_CHANGED')
 chain_cache={};digest_cache={};chain_by_leaf={}
 for rel in LEAF_RELS:
  leaf=ROOT/rel
  if leaf.is_symlink() or not leaf.is_file():raise RuntimeError('UNSAFE_OR_MISSING_LEAF:'+rel)
  info=json.loads(subprocess.run(['/opt/homebrew/bin/qemu-img','info','--backing-chain','--output=json',str(leaf)],check=True,capture_output=True,text=True).stdout)
  chain=[]
  for level in info:
   f=pathlib.Path(level['filename']).resolve()
   try: localrel=str(f.relative_to(ROOT.resolve()))
   except ValueError:raise RuntimeError('BACKING_CHAIN_ESCAPES_REPO:'+str(f))
   if localrel not in digest_cache:digest_cache[localrel]=digest(f)
   sh,n=digest_cache[localrel]
   entry={'path':localrel,'sha256':sh,'bytes':n,'format':level.get('format'),'virtual_size':level.get('virtual-size'),
          'backing_filename':level.get('backing-filename'),'backing_filename_format':level.get('backing-filename-format')}
   chain.append(entry);chain_cache[localrel]=entry
  if chain[0]['path']!=rel or not PROTECTED_ANCESTORS.issubset({x['path'] for x in chain[1:]}):
   raise RuntimeError('UNEXPECTED_BACKING_CHAIN:'+rel)
  if chain[1]['path']!='evidence/qualification/memory-probe/full-system-x86-v1/run-003/offline-run.qcow2' or chain[1]['sha256']!=EXPECTED_PARENT_SHA:
   raise RuntimeError('LEAF_NOT_BACKED_BY_SEALED_PARENT:'+rel)
  chain[0]['qemu_img_info']={'filename':info[0]['filename'],'full_backing_filename':info[0].get('full-backing-filename'),
                             'actual_size':info[0].get('actual-size'),'virtual_size':info[0].get('virtual-size'),
                             'cluster_size':info[0].get('cluster-size'),'dirty_flag':info[0].get('dirty-flag')}
  chain_by_leaf[rel]=chain
 leaves=[{'path':rel,'sha256':chain_by_leaf[rel][0]['sha256'],'bytes':chain_by_leaf[rel][0]['bytes'],
           'backing_chain':chain_by_leaf[rel]} for rel in LEAF_RELS]
 manifest={'schema_version':1,'purpose':'REMOTE_BACKUP_ONLY_NO_LOCAL_PRUNE','created_unix':int(time.time()),
  'bucket':BUCKET,'region':REGION,'profile_name':PROFILE,'prefix':PREFIX,
  'protected_parent':{'path':'evidence/qualification/memory-probe/full-system-x86-v1/run-003/offline-run.qcow2','sha256':parent_sha,'bytes':parent_bytes,'seal_path':'evidence/qualification/memory-probe/full-bootstrap-x86-v3/supplemental-derived-parent-seal-v1.json'},
  'protected_backing_ancestors':[chain_cache[k] for k in sorted(PROTECTED_ANCESTORS)],
  'leaves':leaves,
  'limitations':['Only the three qcow2 overlay leaf files are uploaded.','No backing ancestor, raw run output, source tree, build package, or canonical input is selected.',
                 'All local files remain untouched. Deletion is forbidden until a separate review confirms full GET and dependency analysis.',
                 'This archive does not claim the overlays are independently restorable; their backing chain is recorded and protected.']}
 # Chain rows were normalized and hashed as they were read from qemu-img above.
 OUT.mkdir(parents=True,exist_ok=True)
 mp=OUT/'overlay-chain-manifest.json';mb=(json.dumps(manifest,indent=2,sort_keys=True)+'\n').encode()
 if mp.exists():
  prior=json.loads(mp.read_text());manifest['created_unix']=prior.get('created_unix')
  mb=(json.dumps(manifest,indent=2,sort_keys=True)+'\n').encode()
  if mp.read_bytes()!=mb:raise RuntimeError('REFUSING_TO_OVERWRITE_MANIFEST')
 else:mp.write_bytes(mb)
 manifest_sha=hashlib.sha256(mb).hexdigest();items=[]
 if args.preflight_only:
  print(json.dumps({'status':'PREFLIGHT_PASSED_NO_UPLOAD','manifest_sha256':manifest_sha,'manifest_path':str(mp.relative_to(ROOT)),
                    'leaf_count':len(manifest['leaves']),'leaf_bytes':sum(x['bytes'] for x in manifest['leaves']),
                    'protected_ancestor_count':len(PROTECTED_ANCESTORS),'upload_skipped':True,'local_prune_performed':False},sort_keys=True));return
 for row in manifest['leaves']:
  path=ROOT/row['path'];key=f"{PREFIX}/{row['sha256']}/{path.name}"
  items.append({'path':row['path'],**put_get(path,key,row['sha256'],row['bytes'],{'manifest_sha256':manifest_sha})})
 items.append({'path':str(mp.relative_to(ROOT)),**put_get(mp,f'{PREFIX}/manifests/{manifest_sha}/overlay-chain-manifest.json',manifest_sha,len(mb),{'manifest_sha256':manifest_sha})})
 receipt={'schema_version':1,'status':'ARCHIVED_FULL_GET_VERIFIED_LOCAL_FILES_RETAINED','bucket':BUCKET,'region':REGION,'prefix':PREFIX,
          'manifest_path':str(mp.relative_to(ROOT)),'manifest_sha256':manifest_sha,'items':items,
          'local_prune_performed':False,'limitations':manifest['limitations']}
 rp=OUT/'archive-receipt.json';rb=(json.dumps(receipt,indent=2,sort_keys=True)+'\n').encode()
 if rp.exists() and rp.read_bytes()!=rb:raise RuntimeError('REFUSING_TO_OVERWRITE_RECEIPT')
 if not rp.exists():rp.write_bytes(rb)
 print(json.dumps({'status':receipt['status'],'manifest_sha256':manifest_sha,'objects':len(items),'bytes':sum(x['bytes'] for x in items),'receipt':str(rp.relative_to(ROOT))},sort_keys=True))
if __name__=='__main__':main()
