"""Read and preserve historical evidence; no inferred timers become observations."""
from __future__ import annotations
import collections
import json
import os
from pathlib import Path
import shutil
import uuid
from actions import atomic_create, atomic_create_json, digest

LEDGERS = ('calibration', 'confirmation', 'coverage', 'discovery', 'readiness-coverage', 'readiness')


def copy_immutable(source, target):
    source, target = Path(source), Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    expected = digest(source)
    if target.exists():
        if digest(target) != expected:
            raise ValueError('HISTORICAL_COPY_CONFLICT')
        return expected
    temporary = target.with_name('.' + target.name + uuid.uuid4().hex)
    try:
        with source.open('rb') as inp, temporary.open('xb') as out:
            shutil.copyfileobj(inp, out, 1024 * 1024)
            out.flush()
            os.fsync(out.fileno())
        if digest(temporary) != expected or digest(source) != expected:
            raise ValueError('HISTORICAL_SOURCE_CHANGED_DURING_COPY')
        os.link(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)
    return expected


def metric_unit(metric):
    """Use original unit when available; a name is not evidence of an arbitrary unit."""
    if metric.get('unit'):
        return metric['unit'], 'ORIGINAL'
    name = metric.get('name', '')
    if name in ('start_timestamp', 'end_timestamp'):
        return 'unix_epoch_ns', 'PINNED_DATAFUSION_TIMESTAMP'
    if name in ('elapsed_compute', 'build_time', 'join_time', 'fetch_time', 'send_time', 'repartition_time',
                'time_elapsed_opening', 'time_elapsed_processing', 'time_elapsed_scanning_total',
                'time_elapsed_scanning_until_data', 'metadata_load_time', 'statistics_eval_time',
                'bloom_filter_eval_time', 'page_index_eval_time', 'pushdown_eval_time'):
        return 'ns', 'PINNED_DATAFUSION_TIME'
    if name in ('spill_bytes', 'bytes_scanned', 'peak_mem_used', 'build_mem_used', 'mem_used'):
        return 'bytes', 'PINNED_DATAFUSION_SIZE'
    if name in ('output_rows', 'input_rows', 'build_input_rows', 'probe_input_rows', 'spill_rows'):
        return 'rows', 'PINNED_DATAFUSION_COUNT'
    return 'UNKNOWN', 'NOT_INFERRED'


def import_historical(root, source):
    root, source = Path(root).resolve(), Path(source).resolve()
    output = root / 'evidence/historical/v2'
    if (output / 'index.json').exists():
        index = json.loads((output / 'index.json').read_text())
        for item in index['ledgers']:
            if digest(root / item['path']) != item['sha256']:
                raise ValueError('HISTORICAL_IMPORT_CORRUPTED')
        return {'status': 'ALREADY_IMPORTED', 'artifact_paths': [output / 'index.json']}
    long_path = output / 'operator-metrics.jsonl'
    long_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = long_path.with_name('.metrics-' + uuid.uuid4().hex)
    ledgers, counts = [], collections.Counter()
    try:
        with temporary.open('x') as metrics:
            for name in LEDGERS:
                src = source / 'evidence/raw' / (name + '.jsonl')
                target = output / 'raw' / src.name
                sha = copy_immutable(src, target)
                rows = observations = 0
                with target.open() as records:
                    for line_number, line in enumerate(records, 1):
                        record = json.loads(line)
                        rows += 1
                        counts[record.get('record_type', 'UNKNOWN')] += 1
                        obs = record.get('observation')
                        if not isinstance(obs, dict):
                            continue
                        observations += 1
                        payload = obs.get('payload') or {}
                        nodes = payload.get('operator_metrics') or obs.get('operator_metrics') or []
                        for node in nodes:
                            for metric in node.get('metrics', []):
                                unit, evidence = metric_unit(metric)
                                row = {'source_path': str(target.relative_to(root)), 'source_sha256': sha,
                                       'line': line_number, 'block': name, 'attempt_id': obs.get('attempt_id', record.get('attempt_id')),
                                       'request_id': obs.get('request_id'), 'node_id': node.get('node_id'),
                                       'parent_id': node.get('parent_id'), 'operator_name': node.get('name'),
                                       'metric': metric, 'unit': unit, 'unit_basis': evidence,
                                       'semantics': 'overlapping_operator_observation_not_disjoint_wall_time'}
                                metrics.write(json.dumps(row, separators=(',', ':')) + '\n')
                                counts['METRICS'] += 1
                ledgers.append({'path': str(target.relative_to(root)), 'original_path': str(src),
                                'sha256': sha, 'bytes': target.stat().st_size, 'rows': rows, 'observations': observations})
            metrics.flush()
            os.fsync(metrics.fileno())
        os.link(temporary, long_path)
    finally:
        temporary.unlink(missing_ok=True)
    # Preserve metadata and every actively edited source byte. Original hashes may be missing.
    freeze = source / 'evidence/source-freeze.json'
    copy_immutable(freeze, output / 'source-freeze-original.json')
    source_rows = []
    frozen = json.loads(freeze.read_text())
    for row in frozen['artifacts']:
        if not row['path'].startswith(('src/', 'python/')) and row['path'] not in ('Cargo.toml', 'Cargo.lock'):
            continue
        current = source / row['path']
        actual = digest(current) if current.is_file() else None
        preserved = None
        if actual:
            preserved = output / 'source-objects' / actual
            copy_immutable(current, preserved)
        match = current if actual == row['sha256'] else None
        if match is None:
            # Bounded local recovery: source archive/admin snapshots, matching size before hashing.
            for base in (source / 'evidence/admin', source / 'evidence/baseline', source / 'evidence/build'):
                for candidate in base.rglob('*') if base.exists() else []:
                    if candidate.is_file() and candidate.stat().st_size == row['bytes'] and digest(candidate) == row['sha256']:
                        match = candidate
                        break
                if match:
                    break
        if match:
            copy_immutable(match, output / 'source-objects' / row['sha256'])
        source_rows.append({'path': row['path'], 'expected_sha256': row['sha256'], 'current_sha256': actual,
                            'current_preserved_path': str(preserved.relative_to(root)) if preserved else None,
                            'original_recovered': bool(match), 'recovery_source': str(match) if match else None,
                            'status': 'MATCH' if actual == row['sha256'] else 'DRIFT_PRESERVED' if actual else 'MISSING'})
    for relative in ('evidence/FINAL-ARCHIVE-MANIFEST.json', 'evidence/models/frozen.json',
                     'evidence/report/confirmation-report.json', 'evidence/deployment.json'):
        path = source / relative
        if path.is_file():
            copy_immutable(path, output / 'metadata' / Path(relative).name)
    index = {'schema_version': 3, 'source_root': str(source), 'ledgers': ledgers,
             'record_counts': dict(counts), 'operator_metrics': {'path': str(long_path.relative_to(root)), 'sha256': digest(long_path)},
             'source_recovery': source_rows,
             'source_reproducibility': 'COMPLETE' if all(row['original_recovered'] for row in source_rows) else 'PARTIAL',
             'decode_status': 'NOT_INSTRUMENTED_IN_HISTORICAL_CAMPAIGN',
             'interpretation': 'Copied raw evidence and unknown metrics unchanged; no historical timing was manufactured.'}
    atomic_create_json(output / 'index.json', index)
    return {'status': 'IMPORTED', 'record_counts': dict(counts), 'source_reproducibility': index['source_reproducibility'],
            'artifact_paths': [output / 'index.json', long_path]}
