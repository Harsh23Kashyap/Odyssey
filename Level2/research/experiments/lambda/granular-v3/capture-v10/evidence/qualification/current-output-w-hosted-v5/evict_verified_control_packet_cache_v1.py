from pathlib import Path
import hashlib,json,shutil,datetime
here=Path(__file__).resolve().parent;root=here.parents[2]
def sha(p):
 with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
p=root/'Q/execution-environment-closure-v1/packet-v2/execution-environment-packet-v10.tar.gz';proof=root/'Q/execution-environment-closure-v1/packet-v2/s3-full-readback-packet-descriptor-v10.json'
assert sha(proof)=='c1936a16c4dac8f8cdbd9e496151051452ab83d22ab0e924f1472d002e533c00';d=json.loads(proof.read_bytes())
assert d['status']=='FULL_REMOTE_CONTROL_PACKET_AND_ALL_MEMBERS_VERIFIED' and d['member_audit']['all_members_verified'] is True and d['member_audit']['member_count']==45
assert d['full_get']=={'bytes':249767532,'sha256':'ad7169fd3225af17182674ed79d383edfe67dd5f9d9ffdaace2fc735fc586f36'}
assert p.is_file() and not p.is_symlink() and p.stat().st_nlink==1 and p.stat().st_size==d['full_get']['bytes'] and sha(p)==d['full_get']['sha256']
f=root/'evidence/source/freeze.json';b=root/'evidence/build/manifest.json';fh=sha(f);bh=sha(b)
assert fh=='99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084' and bh=='2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b'
rel=str(p.relative_to(root));assert rel not in {r['path']for r in json.loads(f.read_bytes())['artifacts']} and rel not in b.read_text()
r={'schema':'verified-control-packet-local-cache-eviction-v1','status':'VERIFIED_LOCAL_AND_PRIOR_FULL_S3_GET_BEFORE_EVICTION','started_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'local_path':rel,'bytes':p.stat().st_size,'sha256':sha(p),'remote':d,'proof_ref':{'path':str(proof.relative_to(root)),'bytes':proof.stat().st_size,'sha256':sha(proof)},'restoration':'Fetch exact bucket/key with ExpectedBucketOwner356764711652; require full byte count and SHA before atomic restore to local_path. No automatic restore performed.','free_bytes_before':shutil.disk_usage(root).free,'current_source_or_native_packages_removed':False,'raw_measurements_removed':False,'reserve_accessed':False}
out=here/'verified-control-packet-cache-eviction-v1.json'
with out.open('x') as h:json.dump(r,h,indent=2)
p.unlink();r.update(status='VERIFIED_DUPLICATE_LOCAL_ARCHIVE_CACHE_EVICTED_REMOTE_RETAINED',completed_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),free_bytes_after=shutil.disk_usage(root).free);out.write_text(json.dumps(r,indent=2)+'\n')
assert sha(f)==fh and sha(b)==bh
print(json.dumps({'status':r['status'],'free_bytes_after':r['free_bytes_after'],'required_floor_bytes':48*1024**3,'above_floor':r['free_bytes_after']>=48*1024**3}))
