#!/usr/bin/env python3
"""Create a small reviewable S3-preservation evidence bundle, without AWS."""
from __future__ import annotations

import argparse
import base64
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import stat
import tarfile
import tempfile

CAP = Path(__file__).resolve().parents[2]
BASE = Path('Q/controller-numpy-closure-v2')
PACKAGE = BASE / 'package-v2'
OUT = BASE / 'preservation-v2-final'
BUILDER = BASE / 'build_numpy_closure.py'
TEST = BASE / 'test_build_numpy_closure.py'
UPLOADER = BASE / 'preserve_numpy_closure_v2.py'
RUNTIME_RESULT = Path('Q/controller-runtime-v1/result-v1.json')
TEST_ACTION_ID = 'e78fb7843a01494f82317190e60cccb3'
ARCHIVE_NAME = 'numpy-2.4.4-closure-v2.tar.gz'
MANIFEST_NAME = 'member-manifest-v2.json'
DESCRIPTOR_NAME = 'package-descriptor-v2.json'
SOURCE_BUNDLE_NAME = 'build-and-test-source-v2.tar.gz'
AUDIT_NAME = 'preservation-audit-v2.json'
MAX_OBJECTS = 6
MAX_TOTAL_BYTES = 32 * 1024 * 1024
FREE_FLOOR = 48 * 1024**3
FREE_MARGIN = 64 * 1024**2


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical(value: object) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False) + '\n').encode()


def ref(path: Path) -> tuple[dict, bytes]:
    full = CAP / path
    if full.is_symlink() or not full.is_file():
        raise ValueError('EXPECTED_REGULAR_FILE:' + path.as_posix())
    raw = full.read_bytes()
    return {'path': path.as_posix(), 'bytes': len(raw), 'sha256': digest(raw)}, raw


def tar_sources(builder: bytes, test: bytes, uploader: bytes) -> bytes:
    buffer = io.BytesIO()
    with gzip.GzipFile(filename='', mode='wb', fileobj=buffer, mtime=0, compresslevel=9) as gz:
        with tarfile.open(fileobj=gz, mode='w|', format=tarfile.PAX_FORMAT) as tf:
            for name, body in [('build_numpy_closure.py', builder),
                               ('test_build_numpy_closure.py', test),
                               ('preserve_numpy_closure_v2.py', uploader)]:
                info = tarfile.TarInfo(name)
                info.uid = info.gid = 0
                info.uname = info.gname = ''
                info.mtime = 0
                info.mode = 0o644
                info.size = len(body)
                tf.addfile(info, io.BytesIO(body))
    return buffer.getvalue()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--output-dir', default=str(CAP / OUT))
    args = ap.parse_args()
    out = Path(args.output_dir).resolve()
    if not out.is_relative_to(CAP) or out.exists():
        raise ValueError('OUTPUT_PATH_OR_EXISTENCE')
    package_desc_ref, desc_raw = ref(PACKAGE / DESCRIPTOR_NAME)
    manifest_ref, manifest_raw = ref(PACKAGE / MANIFEST_NAME)
    archive_ref, archive_raw = ref(PACKAGE / ARCHIVE_NAME)
    builder_ref, builder_raw = ref(BUILDER)
    test_ref, test_raw = ref(TEST)
    uploader_ref, uploader_raw = ref(UPLOADER)
    runtime_ref, runtime_raw = ref(RUNTIME_RESULT)
    test_terminal_rel = Path('evidence/actions') / TEST_ACTION_ID / 'terminal.json'
    test_terminal_ref, test_terminal_raw = ref(test_terminal_rel)
    descriptor = json.loads(desc_raw)
    manifest = json.loads(manifest_raw)
    runtime = json.loads(runtime_raw)
    terminal = json.loads(test_terminal_raw)
    if descriptor.get('schema') != 'controller-numpy-byte-closure-descriptor-v2' or descriptor.get('status') != 'LOCAL_NUMPY_BYTES_AND_NON_SYSTEM_DYLIBS_VERIFIED_NOT_REMOTE':
        raise ValueError('DESCRIPTOR_STATE')
    if manifest.get('schema') != 'controller-numpy-byte-closure-manifest-v2' or manifest.get('status') != 'NUMPY_2_4_4_EXACT_FILES_AND_IMPORT_SYMLINKS_AUDITED_NOT_REMOTE':
        raise ValueError('MANIFEST_STATE')
    if descriptor.get('archive', {}).get('sha256') != archive_ref['sha256']:
        raise ValueError('DESCRIPTOR_ARCHIVE_MISMATCH')
    if descriptor.get('manifest', {}).get('sha256') != manifest_ref['sha256']:
        raise ValueError('DESCRIPTOR_MANIFEST_MISMATCH')
    if descriptor.get('builder', {}).get('sha256') != builder_ref['sha256']:
        raise ValueError('DESCRIPTOR_BUILDER_MISMATCH')
    if descriptor.get('controller_runtime_result_ref') != runtime_ref:
        raise ValueError('DESCRIPTOR_RUNTIME_REF_MISMATCH')
    if runtime.get('status') != 'PINNED_COMPLETE_CONTROLLER_IMPORTS_VERIFIED' or runtime.get('packages', {}).get('numpy', {}).get('version') != '2.4.4':
        raise ValueError('RUNTIME_RESULT_STATE')
    if terminal.get('action_id') != TEST_ACTION_ID or terminal.get('status') != 'SUCCEEDED' or terminal.get('exit_code') != 0:
        raise ValueError('TEST_TERMINAL_NOT_SUCCESS')
    if manifest.get('member_count') != descriptor.get('member_count') or manifest.get('raw_bytes') != descriptor.get('raw_bytes'):
        raise ValueError('MANIFEST_DESCRIPTOR_COUNTS')

    source_bundle = tar_sources(builder_raw, test_raw, uploader_raw)
    source_path = out / SOURCE_BUNDLE_NAME
    source_bundle_ref = {'path': (OUT / SOURCE_BUNDLE_NAME).as_posix(),
                         'bytes': len(source_bundle), 'sha256': digest(source_bundle)}
    audit = {
        'schema': 'controller-numpy-closure-preservation-audit-v2',
        'status': 'LOCAL_PACKAGE_ARCHIVE_AND_SOURCE_AUDIT_VERIFIED_NOT_REMOTE',
        'package_archive_ref': archive_ref,
        'member_manifest_ref': manifest_ref,
        'package_descriptor_ref': package_desc_ref,
        'builder_ref': builder_ref,
        'focused_test_source_ref': test_ref,
        'preservation_uploader_source_ref': uploader_ref,
        'source_evidence_bundle_ref': source_bundle_ref,
        'focused_test_terminal_ref': test_terminal_ref,
        'controller_runtime_result_ref': runtime_ref,
        'controller_runtime_result_raw_base64': base64.b64encode(runtime_raw).decode('ascii'),
        'focused_test_terminal_raw_base64': base64.b64encode(test_terminal_raw).decode('ascii'),
        'test_action_id': TEST_ACTION_ID,
        'test_status': terminal['status'],
        'numpy_version': '2.4.4',
        'member_count': manifest['member_count'],
        'raw_bytes': manifest['raw_bytes'],
        'remote_preservation': False,
        'campaign_admission': False,
        'deployment_authorized': False,
        'lambda_invoked': False,
        'query_invoked': False,
        'reserve_access': False,
    }
    audit_raw = canonical(audit)
    rows = [
        {'object_name': ARCHIVE_NAME, **archive_ref},
        {'object_name': MANIFEST_NAME, **manifest_ref},
        {'object_name': DESCRIPTOR_NAME, **package_desc_ref},
        {'object_name': SOURCE_BUNDLE_NAME, **source_bundle_ref},
        {'object_name': AUDIT_NAME, 'path': (OUT / AUDIT_NAME).as_posix(), 'bytes': len(audit_raw), 'sha256': digest(audit_raw)},
    ]
    if len(rows) + 1 > MAX_OBJECTS or sum(r['bytes'] for r in rows) > MAX_TOTAL_BYTES:
        raise ValueError('PRESERVATION_OBJECT_BOUNDS')
    free = shutil.disk_usage(CAP).free
    required = FREE_FLOOR + FREE_MARGIN + len(source_bundle) + len(audit_raw) + 2 * 1024 * 1024
    if free < required:
        raise ValueError(f'PRESERVATION_PREPARATION_HEADROOM:{free}<{required}')
    out.mkdir(parents=True)
    source_path.write_bytes(source_bundle)
    (out / AUDIT_NAME).write_bytes(audit_raw)
    forecast = {
        'schema': 'controller-numpy-closure-preservation-cost-forecast-v2',
        'status': 'BOUNDED_SIX_OBJECT_COST_FORECAST_NOT_LIVE_PRICE_LOOKUP',
        'currency': 'USD',
        'object_count_max': MAX_OBJECTS,
        'object_bytes_max': MAX_TOTAL_BYTES,
        'estimated_cost_usd': 0.01,
        'conservative_upper_bound_usd': 0.01,
        'cloud_calls_performed': False,
        'assumptions': [
            'Conservative ceiling based on archived November 6, 2026 AWS pricing evidence; not a live tariff lookup.',
            'At most six conditional PUTs and six complete GETs, plus one STS caller-identity call; no SDK retries.',
            'Includes one month of storage for at most 32 MiB; later retention accrues separately.',
            'No free-tier discount assumed; taxes and later restore/data-transfer use are outside this small preservation action.',
        ],
        'archived_price_source_ref': {
            'path': 'evidence/sources/pricing/refresh-20261106-r1/AmazonS3-cb840c8f7c09fc7c0097af32436bdea6980b1bf90e456e8294ad94c1ed1c1585.json',
            'bytes': 519668,
            'sha256': 'cb840c8f7c09fc7c0097af32436bdea6980b1bf90e456e8294ad94c1ed1c1585',
        },
    }
    forecast_raw = canonical(forecast)
    (out / 'cost-forecast-v2.json').write_bytes(forecast_raw)
    helper_ref = uploader_ref
    archive_sha = archive_ref['sha256']
    review_template = {
        'schema': 'controller-numpy-closure-s3-preservation-review-v2',
        'schema_version': 2,
        'status': 'DRAFT_NOT_APPROVED',
        'reviewed_by': None,
        'bucket': 'harsh-lambda-full-v1-356764711652',
        'account': '356764711652',
        'principal_arn': 'arn:aws:iam::356764711652:user/harsh',
        'profile': 'edinburgh-shyam',
        'region': 'us-west-1',
        'key_prefix': f'campaigns/lambda-granular-v3-capture-r10/qualification/controller-numpy-closure-v1/{archive_sha}/',
        'archive_sha256': archive_sha,
        'authorized_object_refs': rows,
        'uploader_ref': helper_ref,
        'cost_forecast_ref': {'path': str((out / 'cost-forecast-v2.json').relative_to(CAP)), 'bytes': len(forecast_raw), 'sha256': digest(forecast_raw)},
        'local_audit_ref': {'path': str((out / AUDIT_NAME).relative_to(CAP)), 'bytes': len(audit_raw), 'sha256': digest(audit_raw)},
        'limits': {'max_objects': MAX_OBJECTS, 'max_object_bytes': 32 * 1024 * 1024, 'max_sdk_attempts': 1, 'deadline_seconds': 900},
        'scope': 'Preserve exact local NumPy 2.4.4 archive and audit bytes only; no campaign admission, deployment, or Lambda invocation.',
        'campaign_admission': False,
        'deployment_authorized': False,
        'lambda_invoked': False,
        'query_invoked': False,
        'reserve_access': False,
    }
    (out / 'root-s3-preservation-review-template-v2.json').write_bytes(canonical(review_template))
    print(json.dumps({'status': 'LOCAL_PRESERVATION_CANDIDATE_PREPARED_NOT_APPROVED',
                      'archive_sha256': archive_sha, 'archive_bytes': archive_ref['bytes'],
                      'member_count': manifest['member_count'], 'raw_bytes': manifest['raw_bytes'],
                      'object_count_with_review': len(rows) + 1, 'object_bytes_before_review': sum(r['bytes'] for r in rows),
                      'output_dir': str(out.relative_to(CAP))}, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
