#!/usr/bin/env python3
"""Conditional S3 create-only/full-GET upload, hard-gated on root review.

Do not run until root supplies root-upload-authorization.json bound to the
prepared archive, selection index and manifest. This file has not been run.
"""
import hashlib, importlib.util, json, tempfile
from pathlib import Path

ROOT=Path('/Users/harshkashyap/Projects/Research/University of Edinburgh/Level2/research/experiments/lambda/granular-v3/capture-v10')
HERE=Path(__file__).resolve().parent
PREPARED=HERE/'prepared-local-v2'
AUTH=HERE/'root-upload-authorization-v2.json'
UTILITY=ROOT/'evidence/qualification/memory-probe/full-bootstrap-sf1-q9-v2b/archive-v1/archive-q9-v2b-success.py'
UTILITY_SHA='8efa3d88f4e608eeb7e8b147ffc9e7ffda11778e5eece713baf6b0f7ff4ba578'
BUCKET='harsh-lambda-full-v1-356764711652'; OWNER='356764711652'; REGION='us-west-1'; PROFILE='edinburgh-shyam'
PREFIX='campaigns/lambda-granular-v3-capture-r10/qualification-host/current-protocol-pressure-archive-v1/4b8ed54372a49ae885e5f874b388a488590bc465dba52b5cf0f8b6abb6b1c6f0/7705b0dde56eb805a37f8e07c9014cabbb58e10dce1ff9ea263bf2c59465f99a'

def identity(p):
    h=hashlib.sha256(); n=0
    with p.open('rb') as f:
        while b:=f.read(1024*1024): h.update(b); n+=len(b)
    return h.hexdigest(),n

def main():
    if not AUTH.is_file() or AUTH.is_symlink(): raise RuntimeError('ROOT_UPLOAD_AUTHORIZATION_MISSING')
    manifest_path=HERE/'selection-manifest-review-v2.json'
    manifest=json.loads(manifest_path.read_text())
    archive=PREPARED/'current-protocol-pressure-evidence.tar.gz'
    index=PREPARED/'selection-index.json'
    if not archive.is_file() or not index.is_file(): raise RuntimeError('LOCAL_PREPARATION_MISSING')
    archive_sha,archive_size=identity(archive); index_sha,index_size=identity(index)
    auth=json.loads(AUTH.read_text())
    if (auth.get('status')!='ROOT_REVIEWED_UPLOAD_AUTHORIZED'
            or auth.get('selection_manifest_sha256')!=hashlib.sha256(manifest_path.read_bytes()).hexdigest()
            or auth.get('archive_sha256')!=archive_sha
            or auth.get('selection_index_sha256')!=index_sha):
        raise RuntimeError('ROOT_REVIEW_AUTHORIZATION_BINDING_MISMATCH')
    if (manifest.get('destination',{}).get('bucket')!=BUCKET
            or manifest.get('destination',{}).get('account')!=OWNER
            or manifest.get('destination',{}).get('region')!=REGION
            or manifest.get('destination',{}).get('profile')!=PROFILE):
        raise RuntimeError('DESTINATION_BINDING_MISMATCH')
    if identity(UTILITY)[0]!=UTILITY_SHA: raise RuntimeError('PINNED_PUT_GET_UTILITY_HASH_MISMATCH')
    spec=importlib.util.spec_from_file_location('pinned_conditional_s3_put_get',UTILITY)
    if spec is None or spec.loader is None: raise RuntimeError('UTILITY_IMPORT_FAILED')
    module=importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    if (module.BUCKET,module.OWNER,module.REGION,module.PROFILE)!=(BUCKET,OWNER,REGION,PROFILE): raise RuntimeError('UTILITY_DESTINATION_MISMATCH')
    with tempfile.TemporaryDirectory(prefix='current-protocol-pressure-s3-full-get-') as tmp:
        scratch=Path(tmp)
        objects=[]
        for path,digest,size in ((archive,archive_sha,archive_size),(index,index_sha,index_size)):
            key=f'{PREFIX}/{digest}/{path.name}'
            objects.append(module.put_get(path,key,digest,size,scratch))
        receipt={'schema_version':1,'status':'CURRENT_PROTOCOL_PRESSURE_PACKET_AND_RECEIPT_FULL_GET_VERIFIED','archive_sha256':archive_sha,'archive_bytes':archive_size,'selection_index_sha256':index_sha,'selection_index_bytes':index_size,'destination':{'account':OWNER,'profile':PROFILE,'region':REGION,'bucket':BUCKET,'prefix':PREFIX},'objects':objects,'full_closure_claimed':False,'main_campaign_admission_claimed':False,'lambda_qualification_claimed':False}
        receipt_path=PREPARED/'preservation-receipt.json'
        receipt_path.write_text(json.dumps(receipt,sort_keys=True,indent=2)+'\n')
        receipt_sha,receipt_size=identity(receipt_path)
        receipt_obj=module.put_get(receipt_path,f'{PREFIX}/{receipt_sha}/{receipt_path.name}',receipt_sha,receipt_size,scratch)
        (PREPARED/'preservation-verification.json').write_text(json.dumps({'status':'PRESERVATION_RECEIPT_FULL_GET_VERIFIED','receipt_sha256':receipt_sha,'receipt_bytes':receipt_size,'receipt_object':receipt_obj,'full_closure_claimed':False},sort_keys=True,indent=2)+'\n')
        print(json.dumps({'status':receipt['status'],'archive_sha256':archive_sha,'receipt_sha256':receipt_sha,'bucket':BUCKET,'prefix':PREFIX},sort_keys=True))

if __name__=='__main__': main()
