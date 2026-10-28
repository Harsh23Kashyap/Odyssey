#!/usr/bin/env python3
"""Prepare offline production-controller requests for the output-role Linux fixture."""
from __future__ import annotations
import hashlib, json, os, shutil
from pathlib import Path

HERE=Path(__file__).resolve().parent
CAPTURE=HERE.parents[2]
PROJECT=CAPTURE.parent.parent
CANDIDATE=CAPTURE/'evidence/qualification/output-only-deployment-v2/source-candidates/archived-r3'
PACKAGE=CAPTURE/'evidence/build/output-role-package-r3/prepared-r1'
MANIFEST=CAPTURE/'evidence/build/output-role-package-r3/prepared-r1/build-manifest.json'
OUT=HERE/'request-root-r4'
PLAN=HERE/'fixture-plan-r4.json'

def sha(path: Path)->str:
    h=hashlib.sha256()
    with path.open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''): h.update(b)
    return h.hexdigest()

def put_copy(src: Path, dst: Path):
    if not src.is_file() or src.is_symlink(): raise ValueError(f'expected regular source: {src}')
    dst.parent.mkdir(parents=True,exist_ok=True)
    if dst.exists():
        if not dst.is_file() or dst.is_symlink() or sha(dst)!=sha(src): raise FileExistsError(f'conflicting staged file: {dst}')
        return
    shutil.copyfile(src,dst)
    if sha(dst)!=sha(src): raise IOError(f'copy hash mismatch: {dst}')

def main():
    build=json.loads(MANIFEST.read_text())
    if (build['role']!='output' or build['bootstrap_sha256']!='bb479bb7f7371d1d66f43f899026e89e4c2cfded760811515bc19c7e43fd822f'
        or build['package_sha256']!='7a5b1e96463151f47b032975232bf8503f33c65dbebd2bf63c6c4da621a32268'
        or build['source_candidate_manifest_sha256']!='4e7b92ec8dc816613008daf1974e3e6b4888e90fc1b78fc3e18af58a789da35c'):
        raise ValueError('OUTPUT_BUILD_IDENTITY_MISMATCH')
    if build['local_qualification']!='NOT_ESTABLISHED_FOR_NEW_ELF' or build['deployed_execution']!='NOT_EXERCISED':
        raise ValueError('OUTPUT_BUILD_SCOPE_CHANGED')
    if sha(PACKAGE/'worker.zip')!=build['package_sha256'] or sha(PACKAGE/'telemetry-layer.zip')!=build['telemetry_layer_sha256']:
        raise ValueError('OUTPUT_PACKAGE_BYTES_MISMATCH')
    if OUT.exists(): raise FileExistsError('request-root already exists; preserve and inspect prior preparation')
    OUT.mkdir()
    # Copy only the exact small inputs used by the production request builder and
    # archived descriptor verifier; no campaign source or active tree is edited.
    for rel in ('config/campaign.json','config/dataset-manifest.json','config/workloads.json',
                'config/output-fixture-catalog.json','config/auxiliary-preinvoke-catalog.json'):
        put_copy(CANDIDATE/rel,OUT/rel)
    fixture_catalog=json.loads((CANDIDATE/'config/output-fixture-catalog.json').read_text())
    put_copy(CAPTURE/fixture_catalog['manifest_path'],OUT/fixture_catalog['manifest_path'])
    pubrel='evidence/qualification/fixture-archive-publisher-v2/publish_fixtures.py'
    put_copy(CAPTURE/pubrel,OUT/pubrel)
    for row in fixture_catalog['fixtures']:
        put_copy(CAPTURE/row['archive_receipt_path'],OUT/row['archive_receipt_path'])
        ref=f"evidence/references/auxiliary/W{row['row_count']}.json"
        put_copy(CAPTURE/ref,OUT/ref)
    # Build requests with the pinned production controller. Only artifact-path
    # resolution is bound to the already-built output package/layer files.
    import sys
    original_path=list(sys.path)
    sys.path.insert(0,str(CANDIDATE/'python'))
    import controller, output_fixture_contract
    if (Path(controller.__file__).resolve()!=CANDIDATE/'python/controller.py'
            or Path(output_fixture_contract.__file__).resolve()!=CANDIDATE/'python/output_fixture_contract.py'):
        raise ValueError('CANDIDATE_MODULE_ORIGIN_MISMATCH')
    original_resolver=controller.build_artifact_path
    controller.build_artifact_path=lambda root,key,legacy: (PACKAGE/'telemetry-layer.zip' if key=='telemetry_layer_path' else PACKAGE/'worker.zip')
    config=json.loads((OUT/'config/campaign.json').read_bytes())
    config['_config_sha256']=sha(OUT/'config/campaign.json')
    config['_data_sha256']=sha(OUT/'config/dataset-manifest.json')
    workloads=json.loads((OUT/'config/workloads.json').read_bytes())
    requests=[]
    for workload in workloads['output_cells']:
        if workload['memory_mb']!=1769: continue
        cell=dict(workload,query=workload['cell_id'],auxiliary_kind='output')
        attempt='linux-fixture-'+workload['cell_id']
        selection={'role':'output','package_sha256':build['package_sha256']}
        request=controller.build_request(OUT,config,'auxiliary',cell,attempt,selection)
        if request['inputs'] or request['mode']!='auxiliary' or request['output_fixture']['fixture_id']!=f"W{workload['row_count']}":
            raise ValueError('OUTPUT_FIXTURE_ONLY_REQUEST_SHAPE_MISMATCH')
        if request['expected_identities']['build']!=build['package_sha256']:
            raise ValueError('OUTPUT_ROLE_IDENTITY_MISMATCH')
        descriptor=request['output_fixture']
        entry=next(x for x in fixture_catalog['fixtures'] if x['identity']==descriptor['fixture_id'])
        artifact=CAPTURE/'evidence/qualification/output-only-deployment-v2/source-candidates/archived-r3'/f"testdata/output-fixture/W{workload['row_count']}.arrow"
        if sha(artifact)!=entry['artifact_sha256'] or artifact.stat().st_size!=entry['artifact_bytes']:
            raise ValueError('LOCAL_FIXTURE_ARCHIVE_BYTES_MISMATCH')
        requests.append({'cell':cell,'request_id':'linux-fixture-request-'+workload['cell_id'],
                         'request':request,'fixture_local_path':f"testdata/output-fixture/W{workload['row_count']}.arrow",
                         'fixture_descriptor':descriptor})
    if len(requests)!=6 or {(x['cell']['row_count'],x['cell']['format']) for x in requests}!={(n,f) for n in (1000,10000,100000) for f in ('ipc','parquet')}:
        raise ValueError('EXPECTED_SIX_SIZE_FORMAT_CASES')
    plan={'schema_version':1,'status':'PREPARED_NOT_EXECUTED','scope':'LOCAL_AL2023_ACTUAL_BOOTSTRAP_FUNCTIONAL_FIXTURE_ONLY',
          'output_build_manifest_sha256':sha(MANIFEST),'output_package_sha256':build['package_sha256'],
          'output_bootstrap_sha256':build['bootstrap_sha256'],'telemetry_layer_sha256':build['telemetry_layer_sha256'],
          'source_candidate_manifest_sha256':build['source_candidate_manifest_sha256'],
          'source_freeze_sha256':build['source_freeze_sha256'],'canonical_helper_source_freeze_sha256':'8bf792cf019c0f6ef69cb3b11340da30e84771b37acf43e1ab9683db86ec800c',
          'canonical_helper_binary_sha256':'197369b9434606ae21c5221d56aa7a613d9122f45bd9ef048c6773e6e2702219',
          'canonical_telemetry_layer_sha256':'613d82e995075e5712363269d3f56a577908a34fa0ee6edb7a8dbbe7faa29db7',
          'main_worker_sha256':'8c5f42192fa57cb3315b9f027ca2a239bd6ae3eaf01c09c0f9ad3b2a2f6a20ea',
          'al2023_image_archive_sha256':'36074d65f9fc0e374385509d21ec732c3f56fe08aa38de5943e313ba32faf091',
          'al2023_image_config_digest':'sha256:612c98f126c2a95e77a016d56fed50a83055e11d636132ee6ebdd461f01b9617',
          'al2023_loaded_image_id':'sha256:cf372407df7d815064757de1f75ed003d020d5255f77b963f2da7583d00fdaaa',
          'cases':requests,'negative_cases':['wrong_bytes','corrupt_ipc_payload','wrong_row_count','schema_mismatch','logical_digest_mismatch'],
          'same_worker_helper_trace_isolation':{'planned_invocations':2,'case_ids':['Wipc-1000-m1769','Wparquet-1000-m1769']},
          'runtime_scope':{'network':'QEMU guest no NIC; in-guest loopback only','container_cgroup':'2GiB test ceiling if Docker executor is used; not a Lambda memory qualification',
                           'process_scope':'capture per-process /proc status and cgroup memory/pid readings; do not attribute QEMU host RSS to Lambda process',
                           'performance_claim':False,'lambda_deployed_execution':'NOT_EXERCISED','admission_eligible':False}}
    raw=json.dumps(plan,sort_keys=True,indent=2,separators=(',', ': '))+'\n'
    with PLAN.open('x',encoding='utf-8') as stream:
        stream.write(raw); stream.flush(); os.fsync(stream.fileno())
    controller.build_artifact_path=original_resolver
    sys.path[:]=original_path
    sys.modules.pop('controller',None)
    sys.modules.pop('output_fixture_contract',None)
    print(json.dumps({'status':plan['status'],'cases':len(requests),'plan_sha256':sha(PLAN),'output_package_sha256':build['package_sha256'],
                      'source_freeze_sha256':build['source_freeze_sha256'],'archive_status':fixture_catalog['status']},sort_keys=True))

if __name__=='__main__': main()
