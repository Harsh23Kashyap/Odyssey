"""Preserve one reviewed control packet and independently audit its full remote body."""
import argparse, base64, hashlib, importlib.util, json, stat, sys
from pathlib import Path
import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SOURCE_AUDITOR = ROOT/'evidence/qualification/bounded-async-chunk-commit-v1/post-phase-b-admission-audit-v1/current-source-control-upload-v1/preserve.py'
EXPECTED_SOURCE_AUDITOR = '6bc4221a1e26704c9d06663ed27b26bd5f67d9df48941fe10de847135339bf94'
ACCOUNT = '356764711652'; BUCKET = 'harsh-lambda-full-v1-356764711652'

def digest(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for b in iter(lambda:f.read(1024**2),b''): h.update(b)
    return h.hexdigest()

def safe_relative(name):
    rel=Path(name)
    if not isinstance(name,str) or not name or rel.is_absolute() or any(p.casefold() in ('','.','..','sealed-reserve','reserve') for p in name.split('/')) or '\\' in name:
        raise ValueError('UNSAFE_PACKET_REF')
    return rel

def checked(row, cap=512*1024**2):
    rel=safe_relative(row['path'])
    p=ROOT/rel
    cursor=ROOT
    for index,part in enumerate(rel.parts):
        cursor=cursor/part; info=cursor.lstat()
        if stat.S_ISLNK(info.st_mode) or (index<len(rel.parts)-1 and not stat.S_ISDIR(info.st_mode)):
            raise ValueError('SYMLINK_OR_INVALID_ANCESTOR')
    if type(row['bytes']) is not int or not 0<=row['bytes']<=cap: raise ValueError('PACKET_REF_SIZE_BOUND')
    if p.is_symlink() or not p.is_file() or not p.resolve().is_relative_to(ROOT) or p.stat().st_size!=row['bytes'] or digest(p)!=row['sha256']:
        raise ValueError('PACKET_REF_DRIFT')
    return p

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--descriptor',type=Path,required=True)
    ap.add_argument('--expected-descriptor-sha256',required=True)
    ap.add_argument('--verify-local',action='store_true');args=ap.parse_args()
    if digest(SOURCE_AUDITOR)!=EXPECTED_SOURCE_AUDITOR: raise ValueError('STREAM_AUDITOR_DRIFT')
    spec=importlib.util.spec_from_file_location('source_auditor',SOURCE_AUDITOR)
    auditor=importlib.util.module_from_spec(spec);spec.loader.exec_module(auditor)
    descriptor=ROOT/safe_relative(args.descriptor.as_posix())
    descriptor=checked({'path':descriptor.relative_to(ROOT).as_posix(),'bytes':descriptor.stat().st_size,'sha256':args.expected_descriptor_sha256},2*1024**2)
    descriptor_sha=digest(descriptor)
    d=json.loads(descriptor.read_text())
    prefix='current-native-control-packet-descriptor-v';version=d['schema'].removeprefix(prefix)
    if not d['schema'].startswith(prefix) or not version.isdigit() or not 1<=int(version)<=100: raise ValueError('DESCRIPTOR_SCHEMA')
    archive=checked(d['archive'],512*1024**2);mp=checked(d['manifest'],8*1024**2);audit_path=checked(d['local_member_audit'],8*1024**2)
    manifest_raw=mp.read_bytes();manifest=json.loads(manifest_raw)
    local_audit=json.loads(audit_path.read_text())
    if manifest['schema']!='current-native-control-packet-manifest-v'+version or manifest['status']!='FROZEN_LOCAL_CONTROL_MEMBERS' or manifest['root_relative'] is not True:
        raise ValueError('MANIFEST_SCHEMA_OR_STATE')
    if d['status']!='FROZEN_LOCAL_PACKET_PENDING_ROOT_REVIEW' or archive.stat().st_size>512*1024**2 or manifest['raw_bytes']>512*1024**2:
        raise ValueError('PACKET_BOUND_OR_STATE')
    if not isinstance(manifest['files'],list) or not 0<len(manifest['files'])<=500: raise ValueError('MANIFEST_FILE_BOUND')
    rows=[dict(r,archive_member='payload/'+r['path']) for r in manifest['files']]
    if len(rows)!=manifest['member_count'] or len({r['archive_member'] for r in rows})!=len(rows): raise ValueError('PACKET_MEMBER_SET')
    if sum(r['bytes'] for r in rows)!=manifest['raw_bytes']: raise ValueError('PACKET_RAW_BYTES')
    for row in rows:
        safe_relative(row['path'])
        if type(row['mode']) is not int or not 0<=row['mode']<=0o777 or type(row['bytes']) is not int or row['bytes']<0 or len(row['sha256'])!=64 or any(c not in '0123456789abcdef' for c in row['sha256']):
            raise ValueError('PACKET_MEMBER_METADATA')
    embedded={'archive_member':mp.name,'bytes':len(manifest_raw),'mode':0o644,'sha256':hashlib.sha256(manifest_raw).hexdigest()}
    row_sha=hashlib.sha256(json.dumps(rows,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    audit_manifest={'source_members':rows,'control_members':[embedded],'source_rows_sha256':row_sha,'rows_sha256':row_sha}
    expected_audit=[{'path':mp.name,'bytes':len(manifest_raw),'mode':0o644,'sha256':embedded['sha256']}]+manifest['files']
    expected_audit=[dict(row,path=('payload/'+row['path']) if index else row['path']) for index,row in enumerate(expected_audit)]
    if (d['member_count']!=len(rows) or d['raw_bytes']!=manifest['raw_bytes']
        or local_audit['schema']!='current-native-control-packet-local-audit-v'+version
        or local_audit['status']!='ALL_MEMBERS_VERIFIED' or local_audit['member_count']!=len(rows)+1
        or local_audit['raw_bytes']!=manifest['raw_bytes']+len(manifest_raw)
        or local_audit['archive_bytes']!=d['archive']['bytes'] or local_audit['archive_sha256']!=d['archive']['sha256']
        or local_audit['manifest_sha256']!=d['manifest']['sha256'] or local_audit['members']!=expected_audit):
        raise ValueError('DESCRIPTOR_MANIFEST_LOCAL_AUDIT_BINDING')
    if args.verify_local:
        with archive.open('rb') as raw:
            body=auditor.ObservedBody(raw,d['archive']['bytes'])
            members=auditor.audit(body,audit_manifest)
        if body.count!=d['archive']['bytes'] or body.hash.hexdigest()!=d['archive']['sha256']: raise ValueError('LOCAL_FULL_BODY')
        print(json.dumps({'status':'INDEPENDENT_LOCAL_PACKET_AND_ALL_MEMBERS_VERIFIED','member_audit':members,'network_used':False}))
        return
    output=descriptor.with_name('s3-full-readback-'+descriptor.stem+'.json')
    if output.exists(): raise ValueError('EXISTING_PROOF_RECONCILE')
    session=boto3.Session(profile_name='edinburgh-shyam',region_name='us-west-1')
    cfg=Config(connect_timeout=5,read_timeout=60,retries={'total_max_attempts':1})
    who=session.client('sts',config=cfg).get_caller_identity()
    if who['Account']!=ACCOUNT or who['Arn']!='arn:aws:iam::356764711652:user/harsh': raise ValueError('WRONG_AWS_IDENTITY')
    s3=session.client('s3',config=cfg,endpoint_url='https://s3.us-west-1.amazonaws.com')
    sha=d['archive']['sha256'];n=d['archive']['bytes'];key='campaigns/lambda-granular-v3-capture-r10/qualification/current-native-control-packet-v1/'+sha+'/'+archive.name
    common={'Bucket':BUCKET,'Key':key,'ExpectedBucketOwner':ACCOUNT};put=None
    try: head=s3.head_object(**common)
    except ClientError as exc:
        if exc.response['ResponseMetadata']['HTTPStatusCode']!=404: raise
        with archive.open('rb') as body:
            put=s3.put_object(**common,Body=body,ContentLength=n,IfNoneMatch='*',ChecksumSHA256=base64.b64encode(bytes.fromhex(sha)).decode(),Metadata={'sha256':sha})
        head=s3.head_object(**common)
    if head['ContentLength']!=n: raise ValueError('REMOTE_LENGTH')
    if head.get('VersionId') is not None: common['VersionId']=head['VersionId']
    response=s3.get_object(**common);body=auditor.ObservedBody(response['Body'],n)
    try: member_audit=auditor.audit(body,audit_manifest)
    finally: response['Body'].close()
    if body.count!=n or body.hash.hexdigest()!=sha or response['ETag']!=head['ETag']: raise ValueError('REMOTE_FULL_GET')
    if digest(descriptor)!=descriptor_sha or digest(archive)!=sha or digest(mp)!=d['manifest']['sha256']: raise ValueError('LOCAL_DRIFT')
    result={'schema':'current-native-control-packet-full-s3-readback-v1','status':'FULL_REMOTE_CONTROL_PACKET_AND_ALL_MEMBERS_VERIFIED',
        'descriptor_sha256':descriptor_sha,'manifest_sha256':d['manifest']['sha256'],'auditor_sha256':digest(Path(__file__)),
        'stream_auditor_sha256':EXPECTED_SOURCE_AUDITOR,'bucket':BUCKET,'key':key,'bytes':n,'sha256':sha,
        'etag':response['ETag'],'version_id':response.get('VersionId'),'get_request_id':response['ResponseMetadata']['RequestId'],
        'put_performed':put is not None,'full_get':{'bytes':body.count,'sha256':body.hash.hexdigest()},'member_audit':member_audit,
        'campaign_admission':False,'deployment_authorized':False,'lambda_invoked':False}
    with output.open('x') as f:json.dump(result,f,indent=2,sort_keys=True);f.write('\n')
    print(result['status'],n,member_audit['member_count'])

if __name__=='__main__':main()
