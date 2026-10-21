#!/usr/bin/env python3
"""Supplemental gzip-compressed archive of inactive pressure overlay leaves; never deletes local data."""
from __future__ import annotations
import argparse,base64,gzip,hashlib,json,pathlib,subprocess,tempfile,time

ROOT=pathlib.Path(__file__).resolve().parents[3]
OUT=pathlib.Path(__file__).resolve().parent/'archive-overlay-packet-v3'
BUCKET='harsh-lambda-full-v1-356764711652';OWNER='356764711652';REGION='us-west-1';PROFILE='edinburgh-shyam'
PREFIX='campaigns/lambda-granular-v3-capture-r10/qualification-host/cache-prune-v3/pressure-overlay-leaves'
PARENT='evidence/qualification/memory-probe/full-system-x86-v1/run-003/offline-run.qcow2'
PARENT_SHA='5a0a0321726472b76b64b16ec20838cf5d7410a1fbcf863e8719bbfbb831c5d7'
ANCESTORS={PARENT,'evidence/qualification/memory-probe/full-system-x86-v1/run-003/guest.qcow2',
 'evidence/qualification/memory-probe/full-system-x86-v1/downloads-001/noble-server-cloudimg-amd64.img'}
LEAVES=['evidence/qualification/memory-probe/simultaneous-pressure-x86-v3/run-001/pressure-v3-overlay.qcow2',
 'evidence/qualification/memory-probe/simultaneous-pressure-x86-v3/run-002/pressure-v3-overlay.qcow2',
 'evidence/qualification/memory-probe/simultaneous-pressure-x86-v3/run-003-prepared/pressure-v3-overlay.qcow2',
 'evidence/qualification/memory-probe/simultaneous-pressure-x86-v4/run-005-prepared/pressure-v4-overlay.qcow2',
 'evidence/qualification/memory-probe/simultaneous-pressure-x86-v4/run-006-prepared/pressure-v4-overlay.qcow2',
 'evidence/qualification/memory-probe/simultaneous-pressure-x86-v4/run-008-prepared/pressure-v4-overlay.qcow2']

def digest(p):
 h=hashlib.sha256();n=0
 with pathlib.Path(p).open('rb') as f:
  while b:=f.read(4*1024*1024):n+=len(b);h.update(b)
 return h.hexdigest(),n
def aws(args):
 r=subprocess.run(['aws',*args,'--profile',PROFILE,'--region',REGION,'--output','json'],capture_output=True,text=True)
 if r.returncode:raise RuntimeError(f'AWS {args[:2]} failed: {r.stderr[-1200:]}')
 return json.loads(r.stdout) if r.stdout.strip() else {}
def put_get(path,key,sha,size,metadata,tmp,original=None):
 check=base64.b64encode(bytes.fromhex(sha)).decode('ascii')
 args=['s3api','put-object','--bucket',BUCKET,'--expected-bucket-owner',OWNER,'--key',key,'--body',str(path),
       '--if-none-match','*','--checksum-algorithm','SHA256','--checksum-sha256',check,
       '--metadata',json.dumps({'sha256':sha,'bytes':str(size),**metadata},separators=(',',':'))]
 try:r=aws(args);state='CREATED_IF_NONE_MATCH';version=r.get('VersionId')
 except RuntimeError as err:
  head=aws(['s3api','head-object','--expected-bucket-owner',OWNER,'--bucket',BUCKET,'--key',key,'--checksum-mode','ENABLED'])
  if head.get('ContentLength')!=size or head.get('Metadata',{}).get('sha256')!=sha or head.get('Metadata',{}).get('bytes')!=str(size):raise RuntimeError('REMOTE_OBJECT_IDENTITY_CONFLICT:'+key) from err
  state='EXISTING_IDENTITY_RECONCILED';version=head.get('VersionId')
 dst=tmp/'remote-body';get=['s3api','get-object','--expected-bucket-owner',OWNER,'--bucket',BUCKET,'--key',key]
 if version:get+=['--version-id',version]
 aws(get+[str(dst)]);got,n=digest(dst)
 if (got,n)!=(sha,size):raise RuntimeError('COMPRESSED_OBJECT_FULL_GET_MISMATCH:'+key)
 result={'key':key,'sha256':got,'bytes':n,'write_status':state,'version_id':version,'full_get_sha256_verified':True}
 if original:
  h=hashlib.sha256();n=0
  with gzip.open(dst,'rb') as f:
   while b:=f.read(4*1024*1024):n+=len(b);h.update(b)
  if (h.hexdigest(),n)!=(original['sha256'],original['bytes']):raise RuntimeError('DECOMPRESSED_ORIGINAL_IDENTITY_MISMATCH:'+key)
  result['decompressed_original_sha256']=h.hexdigest();result['decompressed_original_bytes']=n
 dst.unlink();return result

def main():
 ap=argparse.ArgumentParser();ap.add_argument('--preflight-only',action='store_true');args=ap.parse_args()
 ps=subprocess.run(['ps','-axo','command'],check=True,capture_output=True,text=True).stdout
 if any(any(t in line for t in ('qemu-system','cargo build','cargo test','rustc ','cargo lambda')) for line in ps.splitlines()):raise RuntimeError('ACTIVE_VM_OR_BUILD_PROCESS_PRESENT')
 p=ROOT/PARENT;ph,pn=digest(p)
 if ph!=PARENT_SHA:raise RuntimeError('SEALED_PARENT_SHA_MISMATCH')
 chain_cache={};entries=[]
 for rel in LEAVES:
  leaf=ROOT/rel
  if leaf.is_symlink() or not leaf.is_file():raise RuntimeError('UNSAFE_LEAF:'+rel)
  info=json.loads(subprocess.run(['/opt/homebrew/bin/qemu-img','info','--backing-chain','--output=json',str(leaf)],check=True,capture_output=True,text=True).stdout)
  chain=[]
  for level in info:
   f=pathlib.Path(level['filename']).resolve();local=str(f.relative_to(ROOT.resolve()))
   if local not in chain_cache:chain_cache[local]=digest(f)
   sh,n=chain_cache[local]
   chain.append({'path':local,'sha256':sh,'bytes':n,'format':level.get('format'),'virtual_size':level.get('virtual-size'),
                 'backing_filename':level.get('backing-filename'),'backing_filename_format':level.get('backing-filename-format')})
  if chain[0]['path']!=rel or chain[1]['path']!=PARENT or chain[1]['sha256']!=PARENT_SHA or not ANCESTORS.issubset({x['path'] for x in chain[1:]}):raise RuntimeError('UNEXPECTED_CHAIN:'+rel)
  entries.append({'path':rel,'sha256':chain[0]['sha256'],'bytes':chain[0]['bytes'],'backing_chain':chain,
                  'archive_representation':'gzip -1 stream; mtime=0; full GET compressed hash plus decompressed source hash required'})
 OUT.mkdir(parents=True,exist_ok=True);mp=OUT/'overlay-chain-manifest.json'
 created=int(time.time())
 if mp.exists():created=json.loads(mp.read_text()).get('created_unix',created)
 script=pathlib.Path(__file__);scriptsha=digest(script)[0]
 manifest={'schema_version':1,'purpose':'SUPPLEMENTAL_REMOTE_BACKUP_ONLY_NO_LOCAL_PRUNE','created_unix':created,
  'tool_path':str(script.relative_to(ROOT)),'tool_sha256':scriptsha,'bucket':BUCKET,'region':REGION,'profile_name':PROFILE,'prefix':PREFIX,
  'protected_parent':{'path':PARENT,'sha256':ph,'bytes':pn},'protected_ancestors':[chain_cache[k][0] and {'path':k,'sha256':chain_cache[k][0],'bytes':chain_cache[k][1]} for k in sorted(ANCESTORS)],
  'leaves':entries,'limitations':['Only overlay leaf files are archived, gzip-compressed.','No backing ancestor, source, build artifact, canonical input, or raw result is selected.',
   'Local originals remain untouched. No local restoration or deletion has been attempted.',
   'Restore requires downloading the matching .qcow2.gz, verifying gzip-object SHA, decompressing, verifying original qcow2 SHA, then using recorded ancestor chain.']}
 mb=(json.dumps(manifest,indent=2,sort_keys=True)+'\n').encode()
 if mp.exists() and mp.read_bytes()!=mb:raise RuntimeError('REFUSING_TO_OVERWRITE_V3_MANIFEST')
 if not mp.exists():mp.write_bytes(mb)
 msha=hashlib.sha256(mb).hexdigest()
 if args.preflight_only:
  print(json.dumps({'status':'PREFLIGHT_PASSED_NO_UPLOAD','manifest_sha256':msha,'leaves':len(entries),'original_bytes':sum(x['bytes'] for x in entries),'local_prune_performed':False},sort_keys=True));return
 rows=[]
 with tempfile.TemporaryDirectory(prefix='overlay-gzip-v3-') as td:
  tmp=pathlib.Path(td)
  for item in entries:
   src=ROOT/item['path'];gz=tmp/(src.name+'.gz')
   with src.open('rb') as f,gz.open('wb') as raw:
    with gzip.GzipFile(filename='',mode='wb',fileobj=raw,compresslevel=1,mtime=0) as z:
     while b:=f.read(4*1024*1024):z.write(b)
   csha,cn=digest(gz);key=f"{PREFIX}/{item['sha256']}/{csha}/{src.name}.gz"
   rows.append({'source_path':item['path'],'original_sha256':item['sha256'],'original_bytes':item['bytes'],
                'compressed_sha256':csha,'compressed_bytes':cn,
                **put_get(gz,key,csha,cn,{'manifest_sha256':msha,'original_sha256':item['sha256'],'original_bytes':str(item['bytes'])},tmp,
                          {'sha256':item['sha256'],'bytes':item['bytes']})})
  rows.append({'source_path':str(mp.relative_to(ROOT)),'original_sha256':msha,'original_bytes':len(mb),
               **put_get(mp,f'{PREFIX}/manifest/{msha}/overlay-chain-manifest.json',msha,len(mb),{'manifest_sha256':msha},tmp)})
 receipt={'schema_version':1,'status':'ARCHIVED_FULL_GET_AND_RECONSTRUCTED_HASH_VERIFIED_LOCAL_FILES_RETAINED',
          'bucket':BUCKET,'region':REGION,'prefix':PREFIX,'manifest_path':str(mp.relative_to(ROOT)),
          'manifest_sha256':msha,'items':rows,'local_prune_performed':False}
 rp=OUT/'archive-receipt.json';rb=(json.dumps(receipt,indent=2,sort_keys=True)+'\n').encode()
 if rp.exists() and rp.read_bytes()!=rb:raise RuntimeError('REFUSING_TO_OVERWRITE_V3_RECEIPT')
 if not rp.exists():rp.write_bytes(rb)
 print(json.dumps({'status':receipt['status'],'manifest_sha256':msha,'receipt_path':str(rp.relative_to(ROOT)),
                   'original_bytes':sum(x['bytes'] for x in entries),'compressed_bytes':sum(x.get('compressed_bytes',x.get('original_bytes',0)) for x in rows)},sort_keys=True))
if __name__=='__main__':main()
