#!/usr/bin/env python3
"""Root-reviewed, bounded S3 preservation for the exact local NumPy closure.

Default and --verify-local modes make no AWS calls. --execute is intentionally
gated by the SHA-256 of a root-issued review and performs at most six
conditional single-part PUTs and six complete GETs, with one SDK attempt per
request. Any ambiguous failure is preserved for manual reconciliation.
"""
from __future__ import annotations

import argparse
import base64
import binascii
import hashlib
import importlib.util
import io
import json
import os
import posixpath
import re
import shutil
import stat
import tarfile
import time
import uuid
from pathlib import Path, PurePosixPath

CAP = Path(__file__).resolve().parents[2]
BASE = Path('Q/controller-numpy-closure-v2')
PACKAGE = BASE / 'package-v2'
PRESERVATION = BASE / 'preservation-v2-final'
REVIEW_REL = PRESERVATION / 'root-s3-preservation-review-v2.json'
TEMPLATE_REL = PRESERVATION / 'root-s3-preservation-review-template-v2.json'
PROOF_ROOT = PRESERVATION / 'runs'
ARCHIVE_NAME = 'numpy-2.4.4-closure-v2.tar.gz'
MANIFEST_NAME = 'member-manifest-v2.json'
DESCRIPTOR_NAME = 'package-descriptor-v2.json'
SOURCE_BUNDLE_NAME = 'build-and-test-source-v2.tar.gz'
AUDIT_NAME = 'preservation-audit-v2.json'
FORECAST_NAME = 'cost-forecast-v2.json'
OBJECT_NAMES = (ARCHIVE_NAME, MANIFEST_NAME, DESCRIPTOR_NAME, SOURCE_BUNDLE_NAME, AUDIT_NAME)
OBJECT_PATHS = {
    ARCHIVE_NAME: (PACKAGE / ARCHIVE_NAME).as_posix(),
    MANIFEST_NAME: (PACKAGE / MANIFEST_NAME).as_posix(),
    DESCRIPTOR_NAME: (PACKAGE / DESCRIPTOR_NAME).as_posix(),
    SOURCE_BUNDLE_NAME: (PRESERVATION / SOURCE_BUNDLE_NAME).as_posix(),
    AUDIT_NAME: (PRESERVATION / AUDIT_NAME).as_posix(),
}
BUCKET = 'harsh-lambda-full-v1-356764711652'
ACCOUNT = '356764711652'
PRINCIPAL_ARN = 'arn:aws:iam::356764711652:user/harsh'
PROFILE = 'edinburgh-shyam'
REGION = 'us-west-1'
KEY_BASE = 'campaigns/lambda-granular-v3-capture-r10/qualification/controller-numpy-closure-v1'
MAX_OBJECTS = 6
MAX_OBJECT_BYTES = 32 * 1024 * 1024
MAX_TOTAL_BYTES = 32 * 1024 * 1024
MAX_ARCHIVE_BYTES = 24 * 1024 * 1024
MAX_METADATA_BYTES = 4 * 1024 * 1024
MAX_RAW_BYTES = 128 * 1024 * 1024
MAX_MEMBERS = 4096
DEADLINE_SECONDS = 900
EXPECTED_BOTO3 = '1.43.103'
EXPECTED_BOTOCORE = '1.43.103'
FALSE_FLAGS = ('campaign_admission', 'deployment_authorized', 'lambda_invoked', 'query_invoked', 'reserve_access')
NON_SYSTEM_DYLIBS = {'libopenblas.0.dylib', 'libgfortran.5.dylib', 'libomp.dylib',
                     'libquadmath.0.dylib', 'libgcc_s.1.1.dylib'}
SYSTEM_DYLIBS = {'/usr/lib/libSystem.B.dylib', '/usr/lib/libc++.1.dylib'}


class Refusal(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def need(ok: bool, code: str) -> None:
    if not ok:
        raise Refusal(code)


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def canonical(obj: object) -> bytes:
    return (json.dumps(obj, sort_keys=True, separators=(',', ':'), allow_nan=False) + '\n').encode()


def strict_b64(value: object) -> bytes | None:
    if not isinstance(value, str):
        return None
    try:
        return base64.b64decode(value, validate=True)
    except (ValueError, binascii.Error):
        return None


def safe_rel(value: str) -> str:
    need(isinstance(value, str) and value and '\\' not in value and ':' not in value, 'PATH_TYPE')
    p = PurePosixPath(value)
    need(not p.is_absolute() and p.as_posix() == value and all(x not in ('', '.', '..') for x in p.parts), 'PATH_INVALID')
    need(not ({x.casefold() for x in p.parts} & {'reserve', 'sealed', 'sealed-reserve', 'confirmation', 'sealed-confirmation'}), 'PATH_RESERVED')
    return value


def read_local(rel: str, cap: int) -> bytes:
    rel = safe_rel(rel)
    path = CAP / rel
    cursor = CAP
    parts = PurePosixPath(rel).parts
    for idx, part in enumerate(parts):
        cursor = cursor / part
        st = cursor.lstat()
        need(not stat.S_ISLNK(st.st_mode) and (idx == len(parts) - 1 or stat.S_ISDIR(st.st_mode)), 'PATH_TYPE_OR_SYMLINK:' + rel)
    need(stat.S_ISREG(st.st_mode) and st.st_size <= cap, 'FILE_CAP_OR_TYPE:' + rel)
    body = path.read_bytes()
    after = path.stat()
    need(len(body) == st.st_size and (st.st_dev, st.st_ino, st.st_mtime_ns) == (after.st_dev, after.st_ino, after.st_mtime_ns), 'FILE_CHANGED:' + rel)
    return body


def ref(rel: str, cap: int) -> tuple[dict, bytes]:
    body = read_local(rel, cap)
    return {'path': rel, 'bytes': len(body), 'sha256': sha(body)}, body


def verify_tar_archive(raw: bytes, manifest: dict, expected_manifest_raw: bytes) -> tuple[int, list[dict]]:
    need(0 < len(raw) <= MAX_ARCHIVE_BYTES, 'ARCHIVE_SIZE')
    rows = manifest.get('members')
    need(isinstance(rows, list) and 0 < len(rows) <= MAX_MEMBERS, 'MANIFEST_MEMBER_COUNT')
    expected = {}
    raw_total = 0
    for row in rows:
        need(isinstance(row, dict) and row.get('type') in ('file', 'directory', 'symlink'), 'MANIFEST_ROW')
        path = safe_rel(row.get('path'))
        need(path not in expected and type(row.get('bytes')) is int and row['bytes'] >= 0, 'MANIFEST_DUPLICATE_OR_BYTES')
        if row['type'] == 'file':
            need(type(row.get('sha256')) is str and re.fullmatch(r'[0-9a-f]{64}', row['sha256']) is not None, 'MANIFEST_FILE_HASH')
            raw_total += row['bytes']
            need(raw_total <= MAX_RAW_BYTES, 'RAW_BYTES_CAP')
        if row['type'] == 'symlink':
            target = row.get('link_target')
            need(type(target) is str and target and not PurePosixPath(target).is_absolute() and '\\' not in target, 'SYMLINK_TARGET')
            resolved_link = posixpath.normpath(posixpath.join(posixpath.dirname(path), target))
            need(resolved_link not in ('..', '.') and not resolved_link.startswith('../'), 'SYMLINK_ESCAPES_ARCHIVE')
            resolved_meta = row.get('resolved_source_path')
            source_meta = row.get('source_path')
            need(isinstance(source_meta, str) and isinstance(resolved_meta, str), 'SYMLINK_PROVENANCE')
        expected[path] = row
    seen = set()
    actual = []
    try:
        with tarfile.open(fileobj=io.BytesIO(raw), mode='r:gz') as tf:
            infos = tf.getmembers()
            need(len(infos) == len(expected) + 1, 'ARCHIVE_MEMBER_COUNT')
            for info in infos:
                name = safe_rel(info.name)
                need(name not in seen, 'ARCHIVE_DUPLICATE_MEMBER')
                seen.add(name)
                if name == 'closure-member-manifest.json':
                    stream = tf.extractfile(info)
                    need(info.isfile() and stream is not None and stream.read() == expected_manifest_raw, 'EMBEDDED_MANIFEST_MISMATCH')
                    continue
                row = expected.get(name)
                need(row is not None, 'ARCHIVE_UNLISTED_MEMBER')
                if row['type'] == 'directory':
                    need(info.isdir() and info.mode == row['mode'], 'ARCHIVE_DIRECTORY_TYPE')
                elif row['type'] == 'symlink':
                    need(info.issym() and info.linkname == row['link_target'], 'ARCHIVE_SYMLINK_MISMATCH')
                else:
                    need(info.isfile() and info.size == row['bytes'] and info.mode == row['mode'], 'ARCHIVE_FILE_METADATA')
                    stream = tf.extractfile(info)
                    need(stream is not None, 'ARCHIVE_FILE_STREAM')
                    h = hashlib.sha256()
                    count = 0
                    while True:
                        chunk = stream.read(64 * 1024)
                        if not chunk:
                            break
                        count += len(chunk)
                        h.update(chunk)
                    need(count == row['bytes'] and h.hexdigest() == row['sha256'], 'ARCHIVE_FILE_BODY')
                actual.append({'path': name, 'type': row['type'], 'bytes': row['bytes'], 'sha256': row.get('sha256')})
    except (tarfile.TarError, OSError, EOFError):
        raise Refusal('ARCHIVE_INVALID') from None
    need(seen == set(expected) | {'closure-member-manifest.json'}, 'ARCHIVE_MEMBER_SET')
    need(manifest.get('member_count') == len(rows) and manifest.get('raw_bytes') == raw_total, 'MANIFEST_COUNTS')
    return raw_total, actual


def verify_sources_bundle(raw: bytes, builder_raw: bytes, test_raw: bytes, uploader_raw: bytes) -> None:
    expected = {'build_numpy_closure.py': builder_raw,
                'test_build_numpy_closure.py': test_raw,
                'preserve_numpy_closure_v2.py': uploader_raw}
    seen = set()
    try:
        with tarfile.open(fileobj=io.BytesIO(raw), mode='r:gz') as tf:
            infos = tf.getmembers()
            need(len(infos) == len(expected), 'SOURCE_BUNDLE_COUNT')
            for info in infos:
                name = safe_rel(info.name)
                need(name in expected and name not in seen and info.isfile(), 'SOURCE_BUNDLE_MEMBER')
                stream = tf.extractfile(info)
                need(stream is not None and stream.read() == expected[name], 'SOURCE_BUNDLE_BODY')
                seen.add(name)
    except (tarfile.TarError, OSError, EOFError):
        raise Refusal('SOURCE_BUNDLE_INVALID') from None
    need(seen == set(expected), 'SOURCE_BUNDLE_SET')


def verify_source_provenance(manifest: dict) -> None:
    rows = manifest.get('members', [])
    by_path = {row['path']: row for row in rows}
    for row in rows:
        source = Path(row.get('source_path', ''))
        need(source.is_absolute() and source.exists(), 'SOURCE_PROVENANCE_MISSING:' + row['path'])
        if row['type'] == 'symlink':
            need(source.is_symlink() and os.readlink(source) == row['link_target'], 'SOURCE_SYMLINK_PROVENANCE:' + row['path'])
            resolved = source.resolve(strict=True)
            need(str(resolved) == row['resolved_source_path'] and resolved.is_relative_to(Path('/opt/homebrew')),
                 'SOURCE_SYMLINK_RESOLUTION:' + row['path'])
        elif row['type'] == 'file':
            resolved = source.resolve(strict=True)
            need(resolved.is_relative_to(Path('/opt/homebrew')) and resolved.is_file(), 'SOURCE_FILE_ORIGIN:' + row['path'])
            raw = resolved.read_bytes()
            need(len(raw) == row['bytes'] and sha(raw) == row['sha256'], 'SOURCE_FILE_HASH:' + row['path'])
        elif row['type'] == 'directory':
            resolved = source.resolve(strict=True)
            need(resolved.is_dir() and resolved.is_relative_to(Path('/opt/homebrew')), 'SOURCE_DIRECTORY_ORIGIN:' + row['path'])
    loader_rows = manifest.get('dynamic_loader_audit')
    need(isinstance(loader_rows, list) and loader_rows, 'LOADER_AUDIT_MISSING')
    observed_non_system, observed_system = set(), set()
    for binary in loader_rows:
        binary_row = by_path.get(binary.get('archive_path'))
        need(binary_row and binary_row.get('sha256') == binary.get('sha256'), 'LOADER_BINARY_REF')
        for dep in binary.get('load_commands', []):
            if dep.get('status') == 'EXTERNAL_MACOS_SYSTEM_LIBRARY':
                observed_system.add(dep.get('install_name'))
                continue
            resolved = Path(dep.get('resolved_source_path', ''))
            install_name = dep.get('install_name')
            need(isinstance(install_name, str) and Path(install_name).name in NON_SYSTEM_DYLIBS
                 and resolved.is_absolute(), 'LOADER_DEPENDENCY_NAME')
            dep_row = by_path.get(dep.get('archive_path'))
            need(dep_row is not None and dep_row.get('type') == 'file'
                 and dep_row.get('bytes') == dep.get('bytes')
                 and dep_row.get('sha256') == dep.get('sha256'), 'LOADER_DEPENDENCY_REF')
            observed_non_system.add(Path(install_name).name)
    need(observed_non_system == NON_SYSTEM_DYLIBS, 'NON_SYSTEM_DYLIB_SET')
    need(observed_system == SYSTEM_DYLIBS and set(manifest.get('system_library_boundary', [])) == SYSTEM_DYLIBS,
         'SYSTEM_DYLIB_BOUNDARY')


def load_candidate() -> dict:
    refs = {}
    data = {}
    caps = {
        ARCHIVE_NAME: MAX_ARCHIVE_BYTES,
        MANIFEST_NAME: MAX_METADATA_BYTES,
        DESCRIPTOR_NAME: MAX_METADATA_BYTES,
        SOURCE_BUNDLE_NAME: MAX_METADATA_BYTES,
        AUDIT_NAME: MAX_METADATA_BYTES,
        FORECAST_NAME: MAX_METADATA_BYTES,
        'root-s3-preservation-review-template-v2.json': MAX_METADATA_BYTES,
        'build_numpy_closure.py': MAX_METADATA_BYTES,
        'test_build_numpy_closure.py': MAX_METADATA_BYTES,
        'preserve_numpy_closure_v2.py': MAX_METADATA_BYTES,
        'Q/controller-runtime-v1/result-v1.json': MAX_METADATA_BYTES,
    }
    for name in OBJECT_NAMES:
        path = OBJECT_PATHS[name]
        refs[name], data[name] = ref(path, caps[name])
    original_refs = {}
    original_raw = {}
    for name, path in ((ARCHIVE_NAME, PACKAGE / ARCHIVE_NAME),
                       (MANIFEST_NAME, PACKAGE / MANIFEST_NAME),
                       (DESCRIPTOR_NAME, PACKAGE / DESCRIPTOR_NAME)):
        original_refs[name], original_raw[name] = ref(path.as_posix(), caps[name])
    builder_ref, builder_raw = ref((BASE / 'build_numpy_closure.py').as_posix(), MAX_METADATA_BYTES)
    test_ref, test_raw = ref((BASE / 'test_build_numpy_closure.py').as_posix(), MAX_METADATA_BYTES)
    uploader_ref, uploader_raw = ref((BASE / 'preserve_numpy_closure_v2.py').as_posix(), MAX_METADATA_BYTES)
    runtime_ref, runtime_raw = ref('Q/controller-runtime-v1/result-v1.json', MAX_METADATA_BYTES)
    descriptor = json.loads(data[DESCRIPTOR_NAME])
    manifest = json.loads(data[MANIFEST_NAME])
    audit = json.loads(data[AUDIT_NAME])
    forecast = json.loads(read_local((PRESERVATION / FORECAST_NAME).as_posix(), MAX_METADATA_BYTES))
    need(descriptor.get('schema') == 'controller-numpy-byte-closure-descriptor-v2'
         and descriptor.get('status') == 'LOCAL_NUMPY_BYTES_AND_NON_SYSTEM_DYLIBS_VERIFIED_NOT_REMOTE', 'DESCRIPTOR_STATUS')
    need(descriptor.get('archive') == original_refs[ARCHIVE_NAME], 'DESCRIPTOR_ARCHIVE_REF')
    need(descriptor.get('manifest') == original_refs[MANIFEST_NAME], 'DESCRIPTOR_MANIFEST_REF')
    need(descriptor.get('builder') == builder_ref, 'DESCRIPTOR_BUILDER_REF')
    need(descriptor.get('controller_runtime_result_ref') == runtime_ref, 'DESCRIPTOR_RUNTIME_REF')
    need(json.loads(runtime_raw).get('packages', {}).get('numpy', {}).get('version') == '2.4.4', 'NUMPY_RUNTIME_VERSION')
    need(manifest.get('schema') == 'controller-numpy-byte-closure-manifest-v2' and manifest.get('status') == 'NUMPY_2_4_4_EXACT_FILES_AND_IMPORT_SYMLINKS_AUDITED_NOT_REMOTE', 'MANIFEST_STATUS')
    need(manifest.get('numpy_version') == '2.4.4' and manifest.get('numpy.libs_present') is False, 'NUMPY_MANIFEST_VERSION_OR_LIBS')
    need(audit.get('schema') == 'controller-numpy-closure-preservation-audit-v2' and audit.get('status') == 'LOCAL_PACKAGE_ARCHIVE_AND_SOURCE_AUDIT_VERIFIED_NOT_REMOTE', 'AUDIT_STATUS')
    need(audit.get('package_archive_ref') == original_refs[ARCHIVE_NAME]
         and audit.get('member_manifest_ref') == original_refs[MANIFEST_NAME]
         and audit.get('package_descriptor_ref') == original_refs[DESCRIPTOR_NAME]
         and audit.get('builder_ref') == builder_ref
         and audit.get('focused_test_source_ref') == test_ref
         and audit.get('preservation_uploader_source_ref') == uploader_ref
         and audit.get('source_evidence_bundle_ref') == refs[SOURCE_BUNDLE_NAME]
         and audit.get('controller_runtime_result_ref') == runtime_ref, 'AUDIT_REFERENCE_JOIN')
    need(strict_b64(audit.get('controller_runtime_result_raw_base64')) == runtime_raw,
         'AUDIT_RUNTIME_BYTES')
    need(all(audit.get(flag) is False for flag in FALSE_FLAGS), 'AUDIT_AUTHORITY_FLAGS')
    _, test_terminal_raw = ref(audit['focused_test_terminal_ref']['path'], MAX_METADATA_BYTES)
    terminal_ref = audit['focused_test_terminal_ref']
    need({'path': terminal_ref['path'], 'bytes': len(test_terminal_raw), 'sha256': sha(test_terminal_raw)} == terminal_ref, 'TEST_TERMINAL_HASH')
    terminal = json.loads(test_terminal_raw)
    need(strict_b64(audit.get('focused_test_terminal_raw_base64')) == test_terminal_raw,
         'AUDIT_TEST_TERMINAL_BYTES')
    need(terminal.get('status') == 'SUCCEEDED' and terminal.get('exit_code') == 0
         and terminal.get('action_id') == audit.get('test_action_id'), 'TEST_TERMINAL_STATUS')
    bundle = data[SOURCE_BUNDLE_NAME]
    verify_sources_bundle(bundle, builder_raw, test_raw, uploader_raw)
    raw_total, actual = verify_tar_archive(data[ARCHIVE_NAME], manifest, data[MANIFEST_NAME])
    verify_source_provenance(manifest)
    need(data[ARCHIVE_NAME] == original_raw[ARCHIVE_NAME]
         and data[MANIFEST_NAME] == original_raw[MANIFEST_NAME]
         and data[DESCRIPTOR_NAME] == original_raw[DESCRIPTOR_NAME], 'PACKAGE_COPY_DRIFT')
    need(raw_total == descriptor.get('raw_bytes') and len(actual) == descriptor.get('member_count'), 'PACKAGE_AUDIT_COUNT_JOIN')
    need(type(forecast.get('conservative_upper_bound_usd')) in (int, float)
         and forecast['conservative_upper_bound_usd'] <= 0.01 and forecast.get('cloud_calls_performed') is False, 'FORECAST_BOUND')
    objects = []
    for name in OBJECT_NAMES:
        item = {'object_name': name, **refs[name]}
        objects.append(item)
    total = sum(row['bytes'] for row in objects)
    need(len(objects) + 1 == MAX_OBJECTS and total <= MAX_TOTAL_BYTES, 'OBJECT_COUNT_OR_TOTAL_BYTES')
    return {'refs': refs, 'objects': objects, 'total_bytes': total, 'archive_sha256': refs[ARCHIVE_NAME]['sha256'],
            'source_bundle_sha256': refs[SOURCE_BUNDLE_NAME]['sha256'], 'manifest': manifest, 'descriptor': descriptor,
            'audit': audit, 'forecast': forecast, 'builder_ref': builder_ref, 'test_ref': test_ref,
            'uploader_ref': uploader_ref, 'runtime_ref': runtime_ref}


def validate_review(review: dict, review_raw: bytes, candidate: dict, expected_sha: str) -> None:
    need(sha(review_raw) == expected_sha, 'ROOT_REVIEW_SHA_MISMATCH')
    need(review.get('schema') == 'controller-numpy-closure-s3-preservation-review-v2'
         and review.get('schema_version') == 2
         and review.get('status') == 'ROOT_APPROVED_NUMPY_CLOSURE_S3_PRESERVATION_ONLY'
         and review.get('reviewed_by') == 'root', 'ROOT_REVIEW_STATUS')
    for flag in FALSE_FLAGS:
        need(review.get(flag) is False, 'ROOT_REVIEW_FLAG:' + flag)
    need(review.get('bucket') == BUCKET and review.get('account') == ACCOUNT
         and review.get('principal_arn') == PRINCIPAL_ARN and review.get('profile') == PROFILE
         and review.get('region') == REGION, 'ROOT_REVIEW_AWS_SCOPE')
    expected_prefix = f'{KEY_BASE}/{candidate["archive_sha256"]}/'
    need(review.get('key_prefix') == expected_prefix and review.get('archive_sha256') == candidate['archive_sha256'], 'ROOT_REVIEW_KEY_PREFIX')
    need(review.get('authorized_object_refs') == candidate['objects'], 'ROOT_REVIEW_OBJECT_SET')
    need(review.get('uploader_ref') == candidate['uploader_ref'], 'ROOT_REVIEW_UPLOADER_REF')
    forecast_ref, forecast_raw = ref((PRESERVATION / FORECAST_NAME).as_posix(), MAX_METADATA_BYTES)
    audit_ref = candidate['refs'][AUDIT_NAME]
    need(review.get('cost_forecast_ref') == forecast_ref and review.get('local_audit_ref') == audit_ref, 'ROOT_REVIEW_AUDIT_FORECAST')
    limits = review.get('limits', {})
    need(limits == {'max_objects': MAX_OBJECTS, 'max_object_bytes': MAX_TOTAL_BYTES,
                    'max_sdk_attempts': 1, 'deadline_seconds': DEADLINE_SECONDS}, 'ROOT_REVIEW_LIMITS')
    need(candidate['total_bytes'] + len(review_raw) <= MAX_TOTAL_BYTES
         and len(review_raw) <= MAX_METADATA_BYTES
         and len(candidate['objects']) + 1 == MAX_OBJECTS, 'REVIEWED_OBJECT_BOUNDS')


def durable_json(path: Path, value: dict) -> None:
    raw = canonical(value)
    tmp = path.with_name(path.name + '.tmp')
    with tmp.open('xb') as f:
        f.write(raw)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)
    fd = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def sanitize_aws_error(exc: BaseException) -> dict:
    if isinstance(exc, Refusal):
        return {'error_class': type(exc).__name__, 'error_code': exc.code[:120],
                'http_status': None, 'request_id': None}
    code, status, request_id = type(exc).__name__, None, None
    response = getattr(exc, 'response', None)
    if isinstance(response, dict):
        err = response.get('Error', {})
        meta = response.get('ResponseMetadata', {})
        if isinstance(err, dict) and isinstance(err.get('Code'), str):
            code = err['Code'][:80]
        if isinstance(meta.get('HTTPStatusCode'), int):
            status = meta['HTTPStatusCode']
        if isinstance(meta.get('RequestId'), str):
            request_id = meta['RequestId'][:128]
    return {'error_class': type(exc).__name__, 'error_code': code, 'http_status': status, 'request_id': request_id}


def execute(review_raw: bytes, review_sha: str, review: dict, candidate: dict) -> dict:
    run_id = str(uuid.uuid4())
    run_rel = PROOF_ROOT / run_id
    run_dir = CAP / run_rel
    need(not run_dir.exists(), 'RUN_OUTPUT_ALREADY_EXISTS')
    run_dir.mkdir(parents=True)
    state = {
        'schema': 'controller-numpy-closure-s3-preservation-run-v1',
        'action_id': run_id,
        'status': 'STARTED',
        'started_utc': __import__('datetime').datetime.now(__import__('datetime').timezone.utc).isoformat(),
        'aws_called': False,
        'aws_scope': {'account': ACCOUNT, 'principal_arn': PRINCIPAL_ARN, 'profile': PROFILE, 'region': REGION, 'bucket': BUCKET},
        'root_review_ref': {'path': REVIEW_REL.as_posix(), 'bytes': len(review_raw), 'sha256': review_sha},
        'reviewed_key_prefix': review['key_prefix'],
        'key_uuid': run_id,
        'object_count_limit': MAX_OBJECTS,
        'object_bytes_limit': MAX_TOTAL_BYTES,
        'deadline_seconds': DEADLINE_SECONDS,
        'deadline_monotonic_started': time.monotonic(),
        'operations': [],
        'objects': [],
        'request_counts': {'sts_get_caller_identity': 0, 'conditional_put': 0, 'complete_get': 0},
        'campaign_admission': False, 'deployment_authorized': False,
        'lambda_invoked': False, 'query_invoked': False, 'reserve_access': False,
    }
    durable_json(run_dir / 'started.json', {k: v for k, v in state.items() if k != 'deadline_monotonic_started'})

    def save() -> None:
        durable_json(run_dir / 'progress.json', {k: v for k, v in state.items() if k != 'deadline_monotonic_started'})

    def remaining() -> None:
        need(time.monotonic() - state['deadline_monotonic_started'] <= DEADLINE_SECONDS, 'DEADLINE_EXCEEDED')

    try:
        os.environ['AWS_EC2_METADATA_DISABLED'] = 'true'
        import boto3
        import botocore
        from botocore.config import Config
        need(boto3.__version__ == EXPECTED_BOTO3 and botocore.__version__ == EXPECTED_BOTOCORE, 'AWS_SDK_VERSION_MISMATCH')
        config = Config(connect_timeout=10, read_timeout=60,
                        retries={'total_max_attempts': 1, 'mode': 'standard'},
                        user_agent_extra='codex-numpy-closure-preservation-v1')
        session = boto3.Session(profile_name=PROFILE, region_name=REGION)
        state['aws_called'] = True
        state['status'] = 'AWS_CALL_STARTED'
        state['operations'].append({'operation': 'sts:GetCallerIdentity', 'state': 'STARTED'})
        state['request_counts']['sts_get_caller_identity'] += 1
        save()
        remaining()
        sts = session.client('sts', region_name=REGION, config=config)
        identity = sts.get_caller_identity()
        need(identity.get('Account') == ACCOUNT and identity.get('Arn') == PRINCIPAL_ARN, 'CALLER_IDENTITY_MISMATCH')
        state['caller_identity'] = {'account': identity['Account'], 'arn': identity['Arn'],
                                    'request_id': identity.get('ResponseMetadata', {}).get('RequestId'),
                                    'http_status': identity.get('ResponseMetadata', {}).get('HTTPStatusCode')}
        need(state['caller_identity']['http_status'] == 200 and bool(state['caller_identity']['request_id']), 'STS_RESPONSE_SHAPE')
        state['operations'][-1]['state'] = 'SUCCEEDED'
        save()
        s3 = session.client('s3', region_name=REGION, config=config)
        payloads = [(row['object_name'], row['bytes'], row['sha256'], read_local(row['path'], MAX_OBJECT_BYTES))
                    for row in candidate['objects']]
        review_path = REVIEW_REL.as_posix()
        payloads.append(('root-s3-preservation-review-v2.json', len(review_raw), review_sha, review_raw))
        put_responses = {}
        get_responses = {}
        for name, expected_bytes, expected_sha, body in payloads:
            remaining()
            need(len(body) == expected_bytes and sha(body) == expected_sha, 'LOCAL_OBJECT_CHANGED:' + name)
            key = review['key_prefix'] + run_id + '/' + name
            obj = {'object_name': name, 'key': key, 'bytes': len(body), 'sha256': expected_sha,
                   'conditional_put_attempts': 0, 'complete_get_attempts': 0}
            state['objects'].append(obj)
            op = {'operation': 's3:PutObject', 'object_name': name, 'key': key, 'state': 'STARTED',
                  'conditional': True, 'if_none_match': '*'}
            state['operations'].append(op)
            obj['conditional_put_attempts'] = 1
            state['request_counts']['conditional_put'] += 1
            save()
            put = s3.put_object(Bucket=BUCKET, Key=key, ExpectedBucketOwner=ACCOUNT,
                                Body=body, ContentLength=len(body), IfNoneMatch='*',
                                ChecksumSHA256=base64.b64encode(bytes.fromhex(expected_sha)).decode('ascii'),
                                Metadata={'sha256': expected_sha})
            meta = put.get('ResponseMetadata', {})
            need(meta.get('HTTPStatusCode') == 200 and bool(meta.get('RequestId')), 'PUT_RESPONSE_SHAPE')
            etag = put.get('ETag')
            need(isinstance(etag, str) and etag, 'PUT_ETAG_MISSING')
            obj['etag'] = etag
            obj['version_id'] = put.get('VersionId')
            obj['put_request_id'] = meta['RequestId']
            obj['put_http_status'] = meta['HTTPStatusCode']
            put_responses[key] = put
            op.update({'state': 'SUCCEEDED', 'http_status': meta['HTTPStatusCode'], 'request_id': meta['RequestId'],
                       'etag': etag, 'version_id': put.get('VersionId')})
            save()

            remaining()
            get_op = {'operation': 's3:GetObject', 'object_name': name, 'key': key, 'state': 'STARTED',
                      'full_object': True, 'if_match': etag, 'version_id': obj['version_id']}
            state['operations'].append(get_op)
            obj['complete_get_attempts'] = 1
            state['request_counts']['complete_get'] += 1
            save()
            params = {'Bucket': BUCKET, 'Key': key, 'ExpectedBucketOwner': ACCOUNT, 'IfMatch': etag}
            if obj['version_id'] is not None:
                params['VersionId'] = obj['version_id']
            response = s3.get_object(**params)
            get_meta = response.get('ResponseMetadata', {})
            stream = response.get('Body')
            need(get_meta.get('HTTPStatusCode') == 200 and bool(get_meta.get('RequestId')), 'GET_RESPONSE_SHAPE')
            need(response.get('ContentLength') == len(body), 'GET_CONTENT_LENGTH')
            get_version = response.get('VersionId')
            need(obj['version_id'] is None or get_version == obj['version_id'], 'GET_VERSION_ID_MISMATCH')
            h = hashlib.sha256()
            got = 0
            while True:
                remaining()
                chunk = stream.read(64 * 1024)
                if not chunk:
                    break
                got += len(chunk)
                need(got <= len(body), 'GET_BODY_OVERRUN')
                h.update(chunk)
            need(got == len(body) and h.hexdigest() == expected_sha, 'GET_BODY_SHA_MISMATCH')
            obj.update({'get_bytes': got, 'get_sha256': h.hexdigest(), 'get_version_id': get_version,
                        'get_request_id': get_meta['RequestId'], 'get_http_status': get_meta['HTTPStatusCode'],
                        'full_get_sha256_verified': True})
            get_op.update({'state': 'SUCCEEDED', 'http_status': get_meta['HTTPStatusCode'], 'request_id': get_meta['RequestId'],
                           'bytes': got, 'sha256': h.hexdigest(), 'version_id': get_version,
                           'full_get_sha256_verified': True})
            get_responses[key] = {'get_meta': get_meta, 'version_id': get_version}
            save()
        need(state['request_counts']['conditional_put'] == MAX_OBJECTS
             and state['request_counts']['complete_get'] == MAX_OBJECTS, 'REQUEST_COUNT_BOUNDS')
        state['status'] = 'NUMPY_CLOSURE_S3_FULL_GET_VERIFIED_NOT_ADMISSION'
        state['completed_utc'] = __import__('datetime').datetime.now(__import__('datetime').timezone.utc).isoformat()
        save()
        durable_json(run_dir / 'terminal.json', {k: v for k, v in state.items() if k != 'deadline_monotonic_started'})
        return state
    except BaseException as exc:
        state['status'] = 'FAILED_MANUAL_RECONCILIATION_REQUIRED'
        state['failure'] = sanitize_aws_error(exc)
        state['completed_utc'] = __import__('datetime').datetime.now(__import__('datetime').timezone.utc).isoformat()
        try:
            save()
            durable_json(run_dir / 'terminal.json', {k: v for k, v in state.items() if k != 'deadline_monotonic_started'})
        except BaseException:
            pass
        return state


def main() -> int:
    ap = argparse.ArgumentParser()
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument('--verify-local', action='store_true')
    mode.add_argument('--execute', action='store_true')
    ap.add_argument('--root-review-sha256')
    args = ap.parse_args()
    candidate = load_candidate()
    if not args.execute:
        print(json.dumps({'status': 'LOCAL_NUMPY_CLOSURE_PRESERVATION_PREFLIGHT_PASSED_NOT_REMOTE',
                          'objects_before_review': len(candidate['objects']), 'objects_with_review': len(candidate['objects']) + 1,
                          'object_bytes_before_review': candidate['total_bytes'], 'archive_sha256': candidate['archive_sha256'],
                          'uploader_sha256': candidate['uploader_ref']['sha256'], 'aws_called': False,
                          'campaign_admission': False, 'deployment_authorized': False, 'lambda_invoked': False}, sort_keys=True))
        return 0
    need(args.root_review_sha256 is not None and re.fullmatch(r'[0-9a-f]{64}', args.root_review_sha256) is not None, 'ROOT_REVIEW_SHA_REQUIRED')
    review_raw = read_local(REVIEW_REL.as_posix(), MAX_METADATA_BYTES)
    review = json.loads(review_raw)
    validate_review(review, review_raw, candidate, args.root_review_sha256)
    result = execute(review_raw, args.root_review_sha256, review, candidate)
    print(json.dumps({k: result.get(k) for k in ('status', 'action_id', 'aws_called', 'request_counts', 'campaign_admission', 'deployment_authorized', 'lambda_invoked', 'query_invoked', 'reserve_access')}, sort_keys=True))
    return 0 if result['status'] == 'NUMPY_CLOSURE_S3_FULL_GET_VERIFIED_NOT_ADMISSION' else 2


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except Refusal as exc:
        print(json.dumps({'status': 'REFUSED', 'reason': exc.code, 'aws_called': False}, sort_keys=True))
        raise SystemExit(2)
