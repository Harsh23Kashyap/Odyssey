#!/usr/bin/env python3
"""Prepare and verify immutable SF1 Arrow IPC fixtures offline.

This candidate invokes the already-built local-run binary against the verified
local SF1 input and frozen W* reference oracles. It does not call AWS or touch
campaign ledgers. Generated files and manifest are create-only.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_DATA = Path('/Users/harshkashyap/data/tpch-sf1')
DEFAULT_BINARY = ROOT / 'target/debug/local-run'
SIZES = (1000, 10000, 100000)
SQL = 'SELECT l_orderkey, l_linenumber, l_quantity, l_extendedprice, l_shipdate FROM lineitem ORDER BY l_orderkey, l_linenumber LIMIT {count}'


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def canonical_json(value) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False) + '\n').encode()


def no_symlink_components(path: Path) -> Path:
    path = Path(os.path.abspath(path))
    cursor = Path(path.anchor)
    for part in path.parts[1:]:
        cursor = cursor / part
        if cursor.is_symlink():
            raise ValueError(f'SYMLINK_PATH_COMPONENT:{cursor}')
    return path


def within(root: Path, relative: str) -> Path:
    rel = Path(relative)
    if rel.is_absolute() or '..' in rel.parts:
        raise ValueError('ARTIFACT_PATH_ESCAPE')
    base = no_symlink_components(root)
    path = no_symlink_components(base / rel)
    if not path.is_relative_to(base):
        raise ValueError('ARTIFACT_PATH_ESCAPE')
    return path


def atomic_create(path: Path, data: bytes) -> None:
    path = no_symlink_components(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    fd = os.open(path, flags, 0o444)
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
    except BaseException:
        path.unlink(missing_ok=True)
        raise


def file_identity(path: Path, expected_sha: str, expected_bytes: int | None = None) -> dict:
    path = no_symlink_components(path)
    if not path.is_file():
        raise ValueError(f'NOT_REGULAR_FILE:{path}')
    actual_sha = sha256(path)
    actual_bytes = path.stat().st_size
    if actual_sha != expected_sha:
        raise ValueError(f'SHA256_MISMATCH:{path}')
    if expected_bytes is not None and actual_bytes != expected_bytes:
        raise ValueError(f'BYTE_LENGTH_MISMATCH:{path}')
    return {'path': str(path.resolve()), 'bytes': actual_bytes, 'sha256': actual_sha}


def validate_manifest(manifest: dict, root: Path, project_root: Path = ROOT) -> None:
    if manifest.get('schema_version') != 1 or manifest.get('status') != 'OFFLINE_FIXTURES_CREATED_AND_VERIFIED':
        raise ValueError('MANIFEST_STATUS_OR_SCHEMA')
    expected = set(SIZES)
    entries = manifest.get('fixtures')
    if not isinstance(entries, list) or {e.get('row_count') for e in entries} != expected or len(entries) != 3:
        raise ValueError('EXACT_THREE_FIXTURES_REQUIRED')
    root = no_symlink_components(root)
    project_root = no_symlink_components(project_root)
    pins = manifest.get('source_pins', {})
    source_files = {
        'dataset_manifest': 'dataset_manifest_path',
        'workload_catalog': 'workload_catalog_path',
        'native_binary': 'native_binary_path',
        'generator': 'generator_path',
    }
    for key, path_key in source_files.items():
        digest_key = key + '_sha256'
        path = pins.get(path_key)
        if not isinstance(path, str) or not Path(path).is_absolute():
            raise ValueError(f'MISSING_SOURCE_PATH:{path_key}')
        if not isinstance(pins.get(digest_key), str) or len(pins[digest_key]) != 64:
            raise ValueError(f'MISSING_SOURCE_PIN:{digest_key}')
        if key in ('dataset_manifest','workload_catalog'):
            expected_source = project_root / 'config' / ('dataset-manifest.json' if key == 'dataset_manifest' else 'workloads.json')
            if Path(path) != expected_source:
                raise ValueError('SOURCE_PATH_IDENTITY_MISMATCH:' + key)
        if key == 'generator':
            path = str(Path(__file__).resolve())
            if pins[path_key] != path:
                raise ValueError('GENERATOR_PATH_CHANGED')
        file_identity(Path(path), pins[digest_key])
    if pins['dataset_manifest_path'] != str(Path(pins['dataset_manifest_path']).resolve()):
        raise ValueError('DATASET_MANIFEST_PATH_NOT_CANONICAL')
    if pins['workload_catalog_path'] != str(Path(pins['workload_catalog_path']).resolve()):
        raise ValueError('WORKLOAD_CATALOG_PATH_NOT_CANONICAL')
    if pins['dataset_manifest_sha256'] != sha256(Path(pins['dataset_manifest_path'])):
        raise ValueError('DATASET_MANIFEST_PIN_MISMATCH')
    if pins['workload_catalog_sha256'] != sha256(Path(pins['workload_catalog_path'])):
        raise ValueError('WORKLOAD_CATALOG_PIN_MISMATCH')
    dataset = json.loads(Path(pins['dataset_manifest_path']).read_bytes())
    workload = json.loads(Path(pins['workload_catalog_path']).read_bytes())
    lineitem = next((row for row in dataset['files'] if row['scale_factor'] == 1 and row['table'] == 'lineitem'), None)
    if lineitem is None:
        raise ValueError('SF1_LINEITEM_MANIFEST_ROW_MISSING')
    input_path = Path(lineitem['local_path'])
    input_identity = file_identity(input_path, lineitem['sha256'], lineitem['size_bytes'])
    if manifest.get('input_source_validation') != input_identity:
        raise ValueError('INPUT_SOURCE_IDENTITY_MISMATCH')
    if sha256(Path(pins['dataset_manifest_path'])) != pins['dataset_manifest_sha256']:
        raise ValueError('DATASET_MANIFEST_CHANGED')
    cell_by_count = {row['row_count']: row for row in workload['output_cells']
                     if row.get('format') == 'ipc' and row.get('memory_mb') == 1769}
    if set(cell_by_count) != expected:
        raise ValueError('WORKLOAD_OUTPUT_CELL_SET_MISMATCH')
    for entry in entries:
        n = entry['row_count']
        if entry.get('identity') != f'W{n}' or entry.get('format') != 'arrow_ipc_file':
            raise ValueError('FIXTURE_IDENTITY_OR_FORMAT')
        for name in ('artifact_sha256', 'reference_sha256', 'sql_sha256', 'logical_digest_sha256'):
            if not isinstance(entry.get(name), str) or len(entry[name]) != 64:
                raise ValueError(f'MISSING_FIXTURE_PIN:{name}')
        artifact_relative = Path(entry['artifact_path'])
        if artifact_relative.is_absolute() or '..' in artifact_relative.parts:
            raise ValueError('ARTIFACT_PATH_ESCAPE')
        artifact = within(root, str(artifact_relative))
        if root.resolve() not in artifact.resolve().parents:
            raise ValueError('ARTIFACT_PATH_ESCAPE')
        file_identity(artifact, entry['artifact_sha256'], entry['artifact_bytes'])
        if (entry.get('artifact_version') != 'sha256:' + entry['artifact_sha256']
                or entry.get('object_version_id') is not None):
            raise ValueError('ARTIFACT_VERSION_IDENTITY')
        if entry.get('source_input') != input_identity or entry.get('source_input_version_id') != lineitem.get('version_id'):
            raise ValueError('FIXTURE_SOURCE_INPUT_IDENTITY_MISMATCH')
        if entry.get('logical_digest') is None or entry['logical_digest'].get('rows') != n:
            raise ValueError('LOGICAL_DIGEST_ROW_COUNT')
        cell = cell_by_count[n]
        expected_sql = SQL.format(count=n)
        if cell.get('fixture_sql') != expected_sql or entry.get('sql') != expected_sql:
            raise ValueError('SQL_IDENTITY_MISMATCH')
        sql_sha = hashlib.sha256(expected_sql.encode()).hexdigest()
        if entry['sql_sha256'] != sql_sha:
            raise ValueError('SQL_HASH_MISMATCH')
        ref_path = Path(entry.get('reference_path', ''))
        expected_ref_path = (Path(project_root) / 'evidence/references/auxiliary' / f'W{n}.json').resolve()
        if ref_path.resolve() != expected_ref_path:
            raise ValueError('REFERENCE_PATH_IDENTITY_MISMATCH')
        file_identity(ref_path, entry['reference_sha256'])
        reference = json.loads(ref_path.read_bytes())
        if (reference.get('identity') != f'W{n}' or reference.get('scale_factor') != 1
                or reference.get('sql_sha256') != sql_sha
                or reference.get('input_manifest_sha256') != pins['dataset_manifest_sha256']
                or reference.get('inputs') != [{'table': 'lineitem', 'sha256': lineitem['sha256'], 'bytes': lineitem['size_bytes']}]
                or reference.get('native_types') != entry.get('native_types')):
            raise ValueError('REFERENCE_PROVENANCE_MISMATCH')
        oracle_digest = reference.get('digest')
        digest_fields = ('rows', 'schema', 'sum_sha256_mod_2_256',
                         'second_sum_sha256_mod_2_256', 'sorted_row_hashes_sha256',
                         'ordered_sha256')
        expected_names = ['l_orderkey','l_linenumber','l_quantity','l_extendedprice','l_shipdate']
        schema = entry.get('schema'); native_types = entry.get('native_types')
        if (not isinstance(schema,list) or [field.get('name') for field in schema] != expected_names
                or not isinstance(native_types,list) or len(native_types) != len(schema)
                or [field.get('family') for field in schema] != ['integer','integer','decimal','decimal','date']
                or native_types != ['BIGINT','INTEGER','DECIMAL(15,2)','DECIMAL(15,2)','DATE']):
            raise ValueError('FIXTURE_SCHEMA_OR_NATIVE_TYPE_CONTRACT')
        if (not isinstance(oracle_digest, dict) or oracle_digest.get('rows') != n
                or oracle_digest != entry['logical_digest']
                or entry.get('schema') != oracle_digest.get('schema')
                or entry['logical_digest_sha256'] != hashlib.sha256(canonical_json(oracle_digest)).hexdigest()):
            raise ValueError('LOGICAL_DIGEST_OR_SCHEMA_MISMATCH')


def prepare(output: Path, data_dir: Path, local_run: Path, manifest_path: Path,
            workload_path: Path, reference_dir: Path) -> dict:
    output = no_symlink_components(output)
    manifest_path = no_symlink_components(manifest_path)
    workload_path = no_symlink_components(workload_path)
    local_run = no_symlink_components(local_run)
    reference_dir = no_symlink_components(reference_dir)
    dataset = json.loads(manifest_path.read_text())
    source = next(row for row in dataset['files'] if row['scale_factor'] == 1 and row['table'] == 'lineitem')
    input_path = data_dir / 'lineitem.parquet'
    input_id = file_identity(input_path, source['sha256'], source['size_bytes'])
    if source['rows'] != 6001215:
        raise ValueError('UNEXPECTED_SF1_LINEITEM_ROW_COUNT')
    if not local_run.is_file() or local_run.is_symlink():
        raise ValueError('LOCAL_RUN_BINARY_REQUIRED')
    workload = json.loads(workload_path.read_text())
    output_cells = workload['output_cells']
    by_count = {row['row_count']: row for row in output_cells if row['format'] == 'ipc' and row['memory_mb'] == 1769}
    if set(by_count) != set(SIZES):
        raise ValueError('FROZEN_WORKLOAD_OUTPUT_CELL_SET_MISMATCH')
    output.mkdir(parents=True, exist_ok=True)
    if any(output.iterdir()):
        raise FileExistsError('OUTPUT_DIRECTORY_MUST_BE_EMPTY')
    artifacts = output / 'artifacts'
    work = output / 'work'
    artifacts.mkdir()
    entries = []
    for count in SIZES:
        cell = by_count[count]
        sql = SQL.format(count=count)
        if cell['fixture_sql'] != sql:
            raise ValueError(f'FROZEN_SQL_MISMATCH:{count}')
        ref_path = reference_dir / f'W{count}.json'
        reference = json.loads(ref_path.read_text())
        ref_sha = sha256(ref_path)
        sql_sha = hashlib.sha256(sql.encode()).hexdigest()
        if (reference.get('identity') != f'W{count}' or reference.get('sql_sha256') != sql_sha
                or reference.get('input_manifest_sha256') != sha256(manifest_path)
                or reference.get('inputs') != [{'table': 'lineitem', 'sha256': source['sha256'], 'bytes': source['size_bytes']}]
                or reference.get('digest', {}).get('rows') != count):
            raise ValueError(f'FROZEN_REFERENCE_MISMATCH:{count}')
        run_dir = work / f'W{count}'
        run_dir.mkdir(parents=True)
        command = [str(local_run), '--root', str(data_dir), '--manifest', str(manifest_path),
                   '--reference', str(ref_path), '--output', str(run_dir), '--scale', '1',
                   '--memory', '1769', '--partitions', '1', '--trace-off',
                   '--auxiliary-cell-id', cell['cell_id']]
        completed = subprocess.run(command, check=False, capture_output=True, text=True)
        if completed.returncode != 0:
            raise RuntimeError(f'LOCAL_RUN_FAILED:{count}:{completed.returncode}:{completed.stderr[-2000:]}')
        observation_path = run_dir / 'observation.json'
        observation = json.loads(observation_path.read_text())
        if (observation.get('query_success') is not True or observation.get('correctness_success') is not True
                or observation.get('environment') != 'LOCAL_NOT_LAMBDA'
                or observation.get('fixture_digest', {}).get('rows') != count):
            raise ValueError(f'LOCAL_OUTPUT_NOT_REFERENCE_VERIFIED:{count}')
        source_artifact = run_dir / 'auxiliary' / 'fixture.arrow'
        destination = artifacts / f'W{count}.arrow'
        if not source_artifact.is_file() or source_artifact.is_symlink():
            raise ValueError(f'LOCAL_ARROW_ARTIFACT_MISSING:{count}')
        atomic_create(destination, source_artifact.read_bytes())
        os.chmod(destination, 0o444)
        artifact = file_identity(destination, observation['artifact']['sha256'], observation['artifact']['bytes'])
        digest = observation.get('fixture_digest', {})
        oracle_digest = reference.get('digest', {})
        compared_digest_fields = ('rows', 'schema', 'sum_sha256_mod_2_256',
                                  'second_sum_sha256_mod_2_256', 'sorted_row_hashes_sha256',
                                  'ordered_sha256')
        if any(digest.get(field) != oracle_digest.get(field) for field in compared_digest_fields):
            raise ValueError(f'WORKER_DIGEST_REFERENCE_MISMATCH:{count}')
        entries.append({
            'identity': f'W{count}', 'row_count': count, 'format': 'arrow_ipc_file',
            'artifact_path': f'artifacts/W{count}.arrow', 'artifact_bytes': artifact['bytes'],
            'artifact_sha256': artifact['sha256'], 'artifact_version': 'sha256:' + artifact['sha256'],
            'object_version_id': None, 'reference_path': str(ref_path.resolve()),
            'reference_sha256': ref_sha, 'sql': sql, 'sql_sha256': sql_sha,
            'logical_digest': oracle_digest,
            'logical_digest_sha256': hashlib.sha256(canonical_json(reference['digest'])).hexdigest(),
            'schema': reference['digest']['schema'], 'native_types': reference['native_types'],
            'source_input': input_id, 'source_input_version_id': source.get('version_id'),
            'local_validation': 'LOCAL_NOT_LAMBDA_REFERENCE_AND_IPC_ROUNDTRIP_PASS',
            'local_validation_observation_sha256': sha256(observation_path),
        })
    output_manifest = {
        'schema_version': 1, 'status': 'OFFLINE_FIXTURES_CREATED_AND_VERIFIED',
        'scope': 'OFFLINE_PREPARATION_ONLY_NOT_LAMBDA_QUALIFICATION_OR_CAMPAIGN_ADMISSION',
        'source_pins': {
            'dataset_manifest_path': str(manifest_path.resolve()), 'dataset_manifest_sha256': sha256(manifest_path),
            'workload_catalog_path': str(workload_path.resolve()), 'workload_catalog_sha256': sha256(workload_path),
            'native_binary_path': str(local_run.resolve()), 'native_binary_sha256': sha256(local_run),
            'generator_path': str(Path(__file__).resolve()),
            'generator_sha256': sha256(Path(__file__).resolve()),
        },
        'fixtures': entries,
        'immutable_storage': {'status': 'NOT_ARCHIVED', 'object_version_ids': None,
                              'required_next_step': 'Archive these exact three byte strings under a versioned, immutable object prefix and record verified full-object reads before worker integration.'},
        'input_source_validation': input_id,
    }
    validate_manifest(output_manifest, output)
    atomic_create(output / 'manifest.json', canonical_json(output_manifest))
    return output_manifest


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--data-dir', type=Path, default=DEFAULT_DATA)
    parser.add_argument('--local-run', type=Path, default=DEFAULT_BINARY)
    parser.add_argument('--dataset-manifest', type=Path, default=ROOT / 'config/dataset-manifest.json')
    parser.add_argument('--workload-catalog', type=Path, default=ROOT / 'config/workloads.json')
    parser.add_argument('--references', type=Path, default=ROOT / 'evidence/references/auxiliary')
    args = parser.parse_args()
    manifest = prepare(args.output, args.data_dir, args.local_run, args.dataset_manifest,
                       args.workload_catalog, args.references)
    print(json.dumps({'status': manifest['status'], 'fixtures': len(manifest['fixtures']),
                      'output': str(args.output.resolve())}, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
