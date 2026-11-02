#!/usr/bin/env python3
"""Prepare and persist lossless failed-download cache representations. No eviction."""
import argparse,base64,hashlib,importlib.util,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];HERE=Path(__file__).resolve().parent
V4=ROOT/'evidence/qualification/warm-off-ancestor-restore-v4/actual-1'
CANON=V4/'ranged/fresh-object.tar.gz'
ENC=HERE/'encoding.py'
EXPECTED_ENCODER='bc7b18f63c7e129714b7991b006369720f010b771c51c157e47d523d001f8d7d'
OUT=HERE/'actual-1'
ACCOUNT='356764711652'
ARCHIVE_SHA='89e69e7f5ed623e13468c075d33aa056d15e68995f9de922817ae491e7aa37db'
def digest(p):
 h=hashlib.sha256()
 with Path(p).open('rb') as f:
  for b in iter(lambda:f.read(1048576),b''):h.update(b)
 return h.hexdigest()
def raw(v):return (json.dumps(v,sort_keys=True,indent=2)+'\n').encode()
def save(p,v):
 with p.open('xb') as f:f.write(raw(v));f.flush();__import__('os').fsync(f.fileno())
def prepare():
 if OUT.exists() or OUT.is_symlink():raise ValueError('new output required')
 assert digest(ENC)==EXPECTED_ENCODER
 terminal=json.loads((V4/'terminal.json').read_text())
 assert terminal['status']=='RESTORED_TWO_ANCESTORS_VERIFIED_CANONICAL_CACHE_RETAINED'
 assert terminal['archive_sha256']==ARCHIVE_SHA and terminal['decoded_original_count']==3 and terminal['query_invocations']==0
 index_path=ROOT/'evidence/qualification/vm-three-body-preservation/after-v5-archive-2/index.json'
 assert digest(index_path)=='215d4adcab2c428a63af0c6964a2fea03546462bdb1b10f4d26871f4e67db472'
 expected_rows=json.loads(index_path.read_text())['rows']
 decoded=json.loads((V4/'decoded-proof.json').read_text())
 key=lambda r:(r['path'],r['bytes'],r['sha256'])
 assert decoded['compressed_sha256']==ARCHIVE_SHA and decoded['compressed_bytes']==1481913275 and decoded['gzip_eof'] is True
 assert sorted(map(key,decoded['decoded']))==sorted(map(key,expected_rows))
 selected={'db9f11e98c04e0ed17066de0f43b59c5a0bc801122cac985d508f88cd875bfbb','04e8f2461a16a44e78a370284471f29616cdd9baf1893df25807b71f985b6c94'}
 assert sorted(map(key,terminal['restored_files']))==sorted(key(r) for r in expected_rows if r['sha256'] in selected)

 proof=json.loads((V4/'ranged/range-proof.json').read_text())
 assert proof['sha256']==ARCHIVE_SHA and proof['bytes']==1481913275
 for r in terminal['restored_files']:
  p=ROOT/r['path'];assert p.is_file() and not p.is_symlink() and p.stat().st_size==r['bytes'] and digest(p)==r['sha256']
 assert len(terminal['restored_files'])==2
 intent_path=ROOT/'evidence/qualification/vm-three-body-preservation/after-v5-offload-1/upload-intent.json'
 assert digest(intent_path)=='735321de8aa8b3e3d018ea23a936f5ef7a2d36b75e07b050db56ce1b4a451561'
 old=json.loads(intent_path.read_text())
 ref={'bucket':old['bucket'],'key':old['key'],'bytes':1481913275,'sha256':ARCHIVE_SHA,'etag':'"8199ce0d9588786e84e4c8537bd42f0c"','version_id':None}
 spec=importlib.util.spec_from_file_location('exact_failed_cache_encoding',ENC);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
 manifests=[]
 for version in ['v2','v3']:
  d=ROOT/f'evidence/qualification/warm-off-ancestor-restore-{version}/actual-1/ranged'
  manifests.append(m.encode_failed_cache(CANON,d/'fresh-object.tar.gz',d,ref))
 packet={'schema_version':1,'classification':'LOSSLESS_REPRESENTATION_NOT_CACHE_EVICTION_AUTHORIZATION','encoding':'COPY_SAME_OFFSETS_AND_ZERO_GAPS','source_archive':ref,'manifests':manifests,'encoding_source_sha256':EXPECTED_ENCODER,'encoding_source_utf8':ENC.read_text(),'reconstruction_recipe':'Create a zero-filled file of target bytes; for each kept_spans interval copy source_archive bytes at identical offsets; verify complete target SHA-256; restore recorded mode and mtime. Never execute remote code.','decoded_proof_sha256':digest(V4/'decoded-proof.json'),'original_index_sha256':digest(index_path),'restore_terminal_sha256':digest(V4/'terminal.json'),'range_proof_sha256':digest(V4/'ranged/range-proof.json')}
 payload=raw(packet);assert len(payload)<1048576
 OUT.mkdir(mode=0o700)
 with (OUT/'packet.json').open('xb') as f:f.write(payload)
 sha=hashlib.sha256(payload).hexdigest()
 key='campaigns/lambda-granular-v3-capture-r10/qualification-host/failed-read-cache-encodings/v1/'+sha+'/packet.json'
 save(OUT/'prepared.json',{'status':'TWO_FAILED_CACHE_ENCODINGS_LOCALLY_RECONSTRUCTED_AND_HASH_MATCHED','bytes':len(payload),'sha256':sha,'bucket':ref['bucket'],'key':key,'file_count':len(manifests),'cache_eviction_authorized':False})
 print('Prepared exact lossless encodings',sha)
def persist():
 import boto3
 from botocore.config import Config
 prep=json.loads((OUT/'prepared.json').read_text());payload=(OUT/'packet.json').read_bytes()
 assert hashlib.sha256(payload).hexdigest()==prep['sha256'] and len(payload)==prep['bytes']
 assert prep['bucket']=='harsh-lambda-full-v1-356764711652'
 assert prep['key']=='campaigns/lambda-granular-v3-capture-r10/qualification-host/failed-read-cache-encodings/v1/'+prep['sha256']+'/packet.json'
 packet=json.loads(payload);ref=packet['source_archive']
 assert ref['sha256']==ARCHIVE_SHA and ref['bytes']==1481913275
 save(OUT/'persist-started.json',{'status':'STARTED','packet_sha256':prep['sha256'],'bucket':prep['bucket'],'key':prep['key'],'cache_eviction_authorized':False})
 session=boto3.Session(profile_name='edinburgh-shyam',region_name='us-west-1')
 config=Config(connect_timeout=10,read_timeout=60,retries={'total_max_attempts':1})
 identity=session.client('sts',config=config).get_caller_identity()
 assert identity['Account']==ACCOUNT and identity['Arn'].endswith(':user/harsh')
 client=session.client('s3',config=config)
 head=client.head_object(Bucket=ref['bucket'],Key=ref['key'],IfMatch=ref['etag'],ExpectedBucketOwner=ACCOUNT)
 assert head['ContentLength']==ref['bytes'] and head['ETag']==ref['etag'] and head.get('VersionId')==ref['version_id'] and head.get('Metadata',{}).get('sha256')==ARCHIVE_SHA
 save(OUT/'source-head.json',{k:head.get(k) for k in ['ContentLength','ETag','VersionId','Metadata','ResponseMetadata']})
 put=None;error=None
 try:
  put=client.put_object(Bucket=prep['bucket'],Key=prep['key'],Body=payload,IfNoneMatch='*',ExpectedBucketOwner=ACCOUNT,ContentType='application/json',Metadata={'sha256':prep['sha256']},ChecksumSHA256=base64.b64encode(bytes.fromhex(prep['sha256'])).decode())
 except Exception as exc:error={'type':type(exc).__name__,'message':str(exc)[:1024]}
 save(OUT/'put-result.json',{'response':put,'error':error})
 # This GET reconciles even an uncertain conditional PUT; it never retries a PUT.
 response=client.get_object(Bucket=prep['bucket'],Key=prep['key'],ExpectedBucketOwner=ACCOUNT)
 body=response['Body']
 try:data=body.read(1048577);assert body.read(1)==b''
 finally:body.close()
 assert response['ResponseMetadata']['HTTPStatusCode']==200 and response['ResponseMetadata'].get('RetryAttempts',0)==0
 assert len(data)==prep['bytes']==response['ContentLength'] and hashlib.sha256(data).hexdigest()==prep['sha256']
 with (OUT/'remote-packet-verified.json').open('xb') as f:f.write(data)
 save(OUT/'persisted.json',{'status':'EXACT_LOSSLESS_ENCODING_PACKET_FULL_GET_VERIFIED_ON_S3','bucket':prep['bucket'],'key':prep['key'],'bytes':len(data),'sha256':prep['sha256'],'version_id':response.get('VersionId'),'etag':response['ETag'],'request_id':response['ResponseMetadata']['RequestId'],'put_had_error':error is not None,'source_archive_head_matches':True,'cache_eviction_authorized':False})
 print('Encoding packet durably GET-verified; no cache removed')
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('stage',choices=['prepare','persist']);a=p.parse_args()
 (prepare if a.stage=='prepare' else persist)()
