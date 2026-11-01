"""Read-only exact reviewed main-population gzip1 transfer-size and roundtrip measurement."""
import hashlib,importlib.util,json,os,platform,time,zlib
from pathlib import Path
HERE=Path(__file__).resolve().parent;R=HERE.parents[2];B=1024**2
BASE=R/'evidence/qualification/compiler-cache-s3-preservation-candidate-v3/cache_s3.py';BASE_SHA='f208a9fad9c9410d207e1a649ad895d3cddf31cbffedd933c5d073c4d03fca01';PLAN=R/'evidence/qualification/compiler-cache-s3-actual-plan-v2/plan.json';PLAN_SHA='22d491b681e6db738b108faade57fb15ded3672de9378e246bbd3e27c834f281'
def h(b):return hashlib.sha256(b).hexdigest()
def write_new(p,v):
 with p.open('xb')as f:f.write((json.dumps(v,sort_keys=True)+'\n').encode());f.flush();os.fsync(f.fileno())
def identity(a,b):return {k:v for k,v in a.items()if k!='allocated_bytes'}=={k:v for k,v in b.items()if k!='allocated_bytes'}
assert h(BASE.read_bytes())==BASE_SHA and h(PLAN.read_bytes())==PLAN_SHA
spec=importlib.util.spec_from_file_location('pinned_cache_base',BASE);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
plan=json.loads(PLAN.read_bytes());rows=plan['rows'];assert len(rows)==1643
oldpath=R/'evidence/qualification/historical-eight-intermediate-eligibility-v1/manifest.json';assert h(oldpath.read_bytes())=='a6468f13a3a0f6179549feeeacf6945deb4f5c51f813057a9a66c70c846088a1';old=json.loads(oldpath.read_bytes())['selection'];assert not{r['path']for r in rows}&{r['path']for r in old};assert not{(r['stat']['dev'],r['stat']['inode'])for r in rows}&{(r['stat']['dev'],r['stat']['inode'])for r in old}
versions={'python':platform.python_version(),'zlib_compile':zlib.ZLIB_VERSION,'zlib_runtime':zlib.ZLIB_RUNTIME_VERSION,'script_sha256':h(Path(__file__).read_bytes()),'source_plan_sha256':PLAN_SHA,'base_sha256':BASE_SHA,'files':1643,'buffer_bytes':B,'gzip_level':1,'gzip_wbits':31,'mtime':0,'no_disk_spool':True,'scope':'Read-only host backup transfer-size forecast, no SDK/lease/query/model use; original+encoded+decoded hashing included'};write_new(HERE/'versions.json',versions)
totalstart=time.monotonic_ns();total=ctotal=0;count=0;sum_elapsed=0;drifts=0;index=-1
try:
 with (HERE/'files.jsonl').open('xb')as records:
  for index,row in enumerate(rows):
   p=m.safe(R,row['path']);before=m.metadata(p);assert identity(before,row['stat']),'SOURCE_IDENTITY_BEFORE';c=zlib.compressobj(1,zlib.DEFLATED,31);d=zlib.decompressobj(31);a=hashlib.sha256();ch=hashlib.sha256();dh=hashlib.sha256();n=cn=dn=0;header=b'';start=time.monotonic_ns()
   def consume(b):
    global cn,dn,header
    if not b:return
    cn+=len(b);assert cn<=m.MAX_OBJECT+B,'ENCODED_BOUND';ch.update(b);header=(header+b)[:10]
    while b:
     decoded=d.decompress(b,B);dn+=len(decoded);assert dn<=row['bytes'],'DECODED_OVERRUN';dh.update(decoded);assert not d.unused_data,'TRAILING_OR_CONCAT';b=d.unconsumed_tail
   with p.open('rb')as source:
    assert identity(m.metadata(p),row['stat']),'SOURCE_IDENTITY_AT_OPEN'
    while b:=source.read(B):
     n+=len(b);assert n<=row['bytes'],'SOURCE_OVERRUN';a.update(b);consume(c.compress(b))
    consume(c.flush())
   after=m.metadata(p);assert identity(after,row['stat'])and identity(before,after),'SOURCE_IDENTITY_AFTER';assert n==row['bytes']and a.hexdigest()==row['sha256']and dn==n and dh.hexdigest()==a.hexdigest()and d.eof and not d.unused_data and not d.unconsumed_tail,'FULL_SHA_ROUNDTRIP_EOF';assert header[4:8]==bytes(4),'MTIME_NOT_ZERO'
   elapsed=time.monotonic_ns()-start;v={'index':index,'path':row['path'],'original_bytes':n,'encoded_bytes':cn,'encoded_sha256':ch.hexdigest(),'original_sha256':a.hexdigest(),'decoded_bytes':dn,'decoded_sha256':dh.hexdigest(),'single_gzip_eof_crc_valid':True,'input_identity_stable_except_allocation':True,'archived_plan_allocated_bytes':row['stat']['allocated_bytes'],'observed_allocated_before':before['allocated_bytes'],'observed_allocated_after':after['allocated_bytes'],'elapsed_ns_read_hash_encode_decode':elapsed};records.write((json.dumps(v,sort_keys=True)+'\n').encode());records.flush();os.fsync(records.fileno());total+=n;ctotal+=cn;count+=1;sum_elapsed+=elapsed;drifts+=before['allocated_bytes']!=row['stat']['allocated_bytes']
 summary={'status':'COMPLETE_ALL_1643_STREAMED_GZIP1_ENCODE_AND_FULL_DECODE_ROUNDTRIP_VERIFIED','files':count,'original_bytes':total,'encoded_bytes':ctotal,'encoded_fraction':ctotal/total,'reduction_fraction':1-ctotal/total,'elapsed_ns_whole_benchmark':time.monotonic_ns()-totalstart,'sum_file_elapsed_ns_read_hash_encode_decode':sum_elapsed,'allocation_different_from_archived_at_before_count':drifts,'file_records_sha256':h((HERE/'files.jsonl').read_bytes()),'versions_sha256':h((HERE/'versions.json').read_bytes()),'disk_spool_bytes':0,'measurement_limits':'One sequential local pass; includes read/hash/encode/decode and metadata checks, not pure codec speed or measured network throughput. No cache flushing or production transfer success claim.'};write_new(HERE/'summary.json',summary);print(json.dumps(summary))
except BaseException as e:
 write_new(HERE/'failure.json',{'status':'BENCHMARK_FAILED_NO_RETRY','error_type':type(e).__name__,'index':index,'completed_files':count});raise
