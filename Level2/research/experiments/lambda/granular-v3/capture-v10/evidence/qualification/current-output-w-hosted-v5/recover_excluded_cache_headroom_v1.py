"""Preserve old diagnostic ELF then clear excluded generated Cargo cache."""
from pathlib import Path
import hashlib,json,gzip,shutil,stat,datetime
here=Path(__file__).resolve().parent;root=here.parents[2]
base=root/'evidence/build/output-role-candidate/a796dff3405a03e1bb96571604716621f306135f97da89aa98d93b5a7c4b1482/attempt-1'
cache=base/'cargo-target'
def sha(p):
 with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
freeze=root/'evidence/source/freeze.json';build=root/'evidence/build/manifest.json'
assert sha(freeze)=='99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084'
assert sha(build)=='2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b'
frozen={r['path']for r in json.loads(freeze.read_bytes())['artifacts']};buildraw=build.read_text()
rows=[]
for p in sorted(cache.rglob('*')):
 assert not p.is_symlink()
 if p.is_dir():continue
 assert stat.S_ISREG(p.stat().st_mode)
 rel=str(p.relative_to(root));assert rel not in frozen and rel not in buildraw
 rows.append({'path':rel,'bytes':p.stat().st_size,'sha256':sha(p),'mode':stat.S_IMODE(p.stat().st_mode)})
assert len(rows)==3971 and sum(r['bytes']for r in rows)==377422207
retained=base/'lambda-local32/bootstrap/bootstrap';bootstrap=cache/'x86_64-unknown-linux-gnu/release/deps/bootstrap-6300e5a502189285'
assert sha(retained)==sha(bootstrap)=='77c88b976c0a032bb0cc7386863eb18ac4a33b9ca18f08bb80f94b9791f65564'
witness=cache/'x86_64-unknown-linux-gnu/release/deps/synthetic_local_t_stream_witness-8d5ea41d32223526'
assert witness.stat().st_size==61867584 and sha(witness)=='4afe5b44d4b151a1d35875ada8ad74dc1ee7bdc237b055418552f550d0e55cb3'
compressed=here/'retained-old-synthetic-witness.elf.gz'
with witness.open('rb') as src,compressed.open('xb') as raw:
 with gzip.GzipFile(fileobj=raw,mode='wb',mtime=0,compresslevel=6) as dst:shutil.copyfileobj(src,dst,1024**2)
with gzip.open(compressed,'rb') as f:assert hashlib.file_digest(f,'sha256').hexdigest()==sha(witness)
receipt={'schema':'excluded-generated-cargo-cache-cleanup-with-diagnostic-retention-v1','started_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'status':'INVENTORIED_ALL_BYTES_NOT_YET_REMOVED','files':rows,'cache_bytes':sum(r['bytes']for r in rows),'retained_bootstrap':str(retained.relative_to(root)),'retained_bootstrap_sha256':sha(retained),'retained_witness_gzip':{'path':str(compressed.relative_to(root)),'bytes':compressed.stat().st_size,'sha256':sha(compressed),'uncompressed_bytes':61867584,'uncompressed_sha256':sha(witness),'complete_decompression_hash_verified':True},'free_bytes_before_deletion':shutil.disk_usage(root).free,'current_frozen_sources_removed':False,'current_build_artifacts_removed':False,'measurement_or_log_removed':False,'reserve_accessed':False}
out=here/'excluded-cache-headroom-recovery-v1.json'
with out.open('x') as f:json.dump(receipt,f,indent=2)
n=0
try:
 for row in rows:
  p=root/row['path'];assert p.stat().st_size==row['bytes'] and sha(p)==row['sha256'];p.unlink();n+=1
finally:
 receipt.update(status='GENERATED_CACHE_REMOVED_RETAINED_DIAGNOSTIC_ELF'if n==len(rows)else'PARTIAL_CACHE_REMOVAL',removed_files=n,free_bytes_after=shutil.disk_usage(root).free,completed_utc=datetime.datetime.now(datetime.timezone.utc).isoformat());out.write_text(json.dumps(receipt,indent=2)+'\n')
assert sha(freeze)=='99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084' and sha(build)=='2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b'
print(json.dumps({k:v for k,v in receipt.items()if k!='files'},indent=2))
