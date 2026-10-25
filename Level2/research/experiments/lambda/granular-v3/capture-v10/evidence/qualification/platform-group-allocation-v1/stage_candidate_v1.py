#!/usr/bin/env python3
"""Stage a noncanonical, hash-bound candidate for the local platform batch fixture."""
import argparse, hashlib, json, shutil
from pathlib import Path, PurePosixPath

ROOT=Path(__file__).resolve().parents[3]
HERE=Path(__file__).resolve().parent
FREEZE_SHA='8b178c97e102f3bbe6390e0a07987d7525b4bd4d7d8beb4958ad6a54a8761eb3'
MANIFEST_SHA='058aa84b25035fde26c1d0fd7881160712b81d3eb84ea7f23eeabe03b3814976'
LAUNCHER_SHA='13b78ffc7cca4c437eca8d863d86effc230761a7c8f14d1d5296ddccbb9875bb'
EXTENSION_SHA='5a6c9f40a8ae6466e74f60515051fe88843dde3ae4acede1b5072a269f6332b2'
HARNESS_SHA='4717d5fa6dc8cbf911990947a984a24c4ea7d5e832275bd2a5c938d36df497c0'
BASE_HARNESS_SHA='e3cf68514cc06121c3618376f48635fd0523a0f07adb11b81deb177289628984'
PARENT_SHA='5a0a0321726472b76b64b16ec20838cf5d7410a1fbcf863e8719bbfbb831c5d7'
PARENT_SEAL_SHA='1f76529994d8947ee269886c51c0345ba1fea486a948553b1550f31fed7e8021'

def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    return h.hexdigest()

def ref(path):
    p=Path(path)
    if p.is_symlink() or not p.is_file():raise ValueError(f'MISSING_OR_SYMLINK:{p}')
    return {'path':str(p.relative_to(ROOT)),'bytes':p.stat().st_size,'sha256':sha(p)}

def copy_bound(src, destination, expected):
    s=Path(src)
    if s.is_symlink() or not s.is_file() or sha(s)!=expected:raise ValueError(f'INPUT_HASH_MISMATCH:{s}')
    d=destination
    d.parent.mkdir(parents=True,exist_ok=True)
    shutil.copyfile(s,d)
    if sha(d)!=expected or d.stat().st_size!=s.stat().st_size:raise ValueError(f'COPY_VERIFY_FAILED:{d}')
    return {'path':d.relative_to(CANDIDATE).as_posix(),'bytes':d.stat().st_size,'sha256':expected}

CANDIDATE=None
def main():
    global CANDIDATE
    parser=argparse.ArgumentParser()
    parser.add_argument('--run-label',required=True,choices=('run-006',))
    run_label=parser.parse_args().run_label
    CANDIDATE=HERE/f'candidate-{run_label}'
    if CANDIDATE.exists() or CANDIDATE.is_symlink():raise SystemExit(f'{CANDIDATE.name} already exists; preserve it and choose a new version')
    freeze=ROOT/'evidence/source/freeze.json'; manifest_path=ROOT/'evidence/build/manifest.json'
    if sha(freeze)!=FREEZE_SHA or sha(manifest_path)!=MANIFEST_SHA:raise SystemExit('current freeze/build identity changed')
    manifest=json.loads(manifest_path.read_text())
    if (manifest.get('source_freeze_sha256')!=FREEZE_SHA or manifest.get('extension_deployment_status')!='PENDING_DEPLOYMENT'
            or manifest.get('extension_sha256')!=EXTENSION_SHA or manifest.get('launcher_sha256')!=LAUNCHER_SHA):
        raise SystemExit('build manifest binding/status mismatch')
    artifact_root=ROOT/Path(manifest['lambda_dir']).parent
    launcher=artifact_root/'telemetry-limit-launcher'
    extension=ROOT/Path(manifest['lambda_dir'])/'telemetry-extension/bootstrap'
    base=ROOT/'evidence/qualification/memory-probe/full-bootstrap-bounded-drain-v1/full-truststore-v1/template/harness/pressure_v4_protocol_fixture.py'
    harness=HERE/'platform_batch_export_fixture_v1.py'
    expected_inputs={launcher:LAUNCHER_SHA,extension:EXTENSION_SHA,base:BASE_HARNESS_SHA,harness:HARNESS_SHA,
      freeze:FREEZE_SHA,manifest_path:MANIFEST_SHA,
      ROOT/'python/actions.py':sha(ROOT/'python/actions.py'),
      ROOT/'python/helper_capture.py':sha(ROOT/'python/helper_capture.py'),
      ROOT/'python/exporter_memory_fixture.py':sha(ROOT/'python/exporter_memory_fixture.py'),
      ROOT/'python/telemetry_memory_fixture.py':sha(ROOT/'python/telemetry_memory_fixture.py'),
      ROOT/'evidence/qualification/platform-group-allocation-v1/run_platform_group_fixture_v1.sh':sha(ROOT/'evidence/qualification/platform-group-allocation-v1/run_platform_group_fixture_v1.sh')}
    CANDIDATE.mkdir(mode=0o700)
    rows=[]
    try:
        for src,expected in expected_inputs.items():
            original=Path(src)
            if original.is_symlink():raise ValueError(f'INPUT_SYMLINK:{original}')
            s=original.resolve(strict=True)
            if s.is_relative_to(ROOT/'python'):
                rel=Path('source/python')/s.name
            elif s==freeze.resolve():rel=Path('source/evidence/source/freeze.json')
            elif s==manifest_path.resolve():rel=Path('source/evidence/build/manifest.json')
            elif s==harness.resolve():rel=Path('supplemental/platform_batch_export_fixture_v1.py')
            elif s==base.resolve():rel=Path('supplemental/base-pressure_v4_protocol_fixture.py')
            elif s==ROOT/'evidence/qualification/platform-group-allocation-v1/run_platform_group_fixture_v1.sh':rel=Path('supplemental/run_platform_group_fixture_v1.sh')
            elif s==launcher.resolve():rel=Path('binaries/telemetry-limit-launcher')
            elif s==extension.resolve():rel=Path('binaries/telemetry-extension')
            else:raise ValueError(f'UNMAPPED_INPUT:{s}')
            rows.append(copy_bound(s,CANDIDATE/rel,expected))
        # Validate every path component and every copied byte before publishing the manifest.
        for row in rows:
            rel=PurePosixPath(row['path']); target=CANDIDATE
            if rel.is_absolute() or '..' in rel.parts:raise ValueError('UNSAFE_CANDIDATE_PATH')
            for part in rel.parts:
                target=target/part
                if target.is_symlink():raise ValueError(f'CANDIDATE_SYMLINK:{rel}')
            if not target.is_file() or target.stat().st_size!=row['bytes'] or sha(target)!=row['sha256']:
                raise ValueError(f'CANDIDATE_IDENTITY_MISMATCH:{rel}')
        candidate_manifest={'schema_version':1,'candidate_id':'platform-group-allocation-current-8b178c97-v6',
          'status':'STAGED_NOT_EXECUTED','classification':'NOT_CANONICAL_NOT_ADMISSION','admission_eligible':False,
          'source_freeze_sha256':FREEZE_SHA,'build_manifest_sha256':MANIFEST_SHA,
          'telemetry_extension_sha256':EXTENSION_SHA,'telemetry_limit_launcher_sha256':LAUNCHER_SHA,
          'base_harness_sha256':BASE_HARNESS_SHA,'derived_harness_sha256':HARNESS_SHA,
          'parent_disk_sha256':PARENT_SHA,'limits':{'helper_rust_allocator_bytes':31*1024*1024,
            'helper_address_space_bytes':40*1024*1024,'worker_heap_bytes':16*1024*1024,
            'combined_accounting_bytes':56*1024*1024},'files':sorted(rows,key=lambda r:r['path'])}
        payload=(json.dumps(candidate_manifest,indent=2,sort_keys=True)+'\n').encode()
        with (CANDIDATE/'candidate-manifest.json').open('xb') as f:f.write(payload);f.flush()
        staging={'schema_version':1,'status':'STAGED_NOT_EXECUTED','candidate_manifest_sha256':hashlib.sha256(payload).hexdigest(),
          'candidate_path':str(CANDIDATE.relative_to(ROOT)),'file_count':len(rows),
          'input_identities':[ref(p) for p in expected_inputs],
          'candidate_manifest':{'path':str((CANDIDATE/'candidate-manifest.json').relative_to(ROOT)),
                                'bytes':len(payload),'sha256':hashlib.sha256(payload).hexdigest()},
          'source_file_count':sum(r['path'].startswith('source/') for r in rows),
          'binaries_bound':{'launcher':LAUNCHER_SHA,'extension':EXTENSION_SHA},
          'canonical_or_production_mutation':False}
        out=HERE/f'candidate-{run_label}-staging-receipt.json'
        with out.open('xb') as f:f.write((json.dumps(staging,indent=2,sort_keys=True)+'\n').encode())
        print(json.dumps({'status':staging['status'],'candidate_manifest_sha256':staging['candidate_manifest_sha256'],
                          'candidate_path':staging['candidate_path'],'file_count':len(rows)},sort_keys=True))
    except BaseException:
        raise
if __name__=='__main__':main()
