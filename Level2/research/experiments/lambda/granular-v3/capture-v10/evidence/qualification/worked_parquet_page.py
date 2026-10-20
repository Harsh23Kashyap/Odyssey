"""Build a factual page walkthrough from the already captured local Q6 trace."""
import hashlib
import json
from pathlib import Path
import sys
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'python'))
from actions import atomic_create_json, digest
from trace_reader import events, inspect

RAW = ROOT / 'evidence/qualification/memory-probe/full-bootstrap-x86-v9-serial-prepared/output-share/full-bootstrap-eec81650-c577-4c6f-a727-d4643f204a9d.tar.gz'
EXPECTED = '25946ce8db2136bccbaa24314dcbc3bda9bcd837b06e308bdbdafd86fac59344'
OUT = ROOT / 'evidence/documentation/worked-parquet-page-v1.json'

def main():
    assert digest(RAW) == EXPECTED
    with tarfile.open(RAW) as archive, tempfile.TemporaryDirectory(prefix='edinburgh-page-example-') as temporary:
        members = {m.name: m for m in archive.getmembers()}
        def read(name):
            item = members[name]
            assert item.isfile() and item.size <= 16 * 1024**2
            return archive.extractfile(item).read()
        rows = json.loads(read('./s3-events.json'))
        prefix = 'campaigns/lambda-granular-v3-capture-r10/stress/Q6-sf1-m1769-n2/fixture-full-bootstrap-q6-sf1-v9-001/trace/'
        objects = {r['key'][len(prefix):]: r for r in rows
                   if r.get('method') == 'PUT' and r.get('status') == 200 and r.get('key', '').startswith(prefix)}
        def body(row):
            relative = './s3-objects/' + Path(row['path']).name
            data = read(relative)
            assert len(data) == row['bytes'] and hashlib.sha256(data).hexdigest() == row['sha256']
            return data
        index = json.loads(body(objects['trace-index.json']))
        directory = Path(temporary)
        (directory / 'trace-index.json').write_text(json.dumps(index))
        for chunk in index['chunks']:
            filename = chunk['filename']
            assert Path(filename).name == filename
            data = body(objects[filename])
            assert hashlib.sha256(data).hexdigest() == chunk['sha256']
            (directory / filename).write_bytes(data)
        audit = inspect(directory)
        assert audit['complete'] and not audit['errors']
        pages = {}
        event_count = 0
        for event in events(directory, index):
            event_count += 1
            if event.get('page_id') is None or not event['boundary'].startswith('parquet.'):
                continue
            page = pages.setdefault(event['page_id'], [])
            page.append(event)
        candidates = []
        for page_id, records in pages.items():
            names = {r['boundary'] for r in records}
            needed = {'parquet.page.sizes', 'parquet.codec.bytes', 'parquet.codec.decompress', 'parquet.values.requested_produced', 'parquet.values.decode'}
            if needed <= names:
                candidates.append((min(r['sequence'] for r in records), page_id, records))
        assert candidates, 'NO_COMPLETE_PAGE_CODEC_AND_VALUE_DECODE_ASSOCIATION'
        _, page_id, records = min(candidates)
        records.sort(key=lambda r: r['sequence'])
        def counters(name):
            return [{'sequence': r['sequence'], 'value_a': r['value_a'], 'value_b': r['value_b']} for r in records if r['boundary'] == name and r['kind'] == 4]
        def spans(name):
            return [{'span_id': r['span_id'], 'end_offset_ns': r['offset_ns'], 'duration_ns': r['duration_ns'],
                     'partition_id': r['partition_id'], 'thread_id': r['thread_id'], 'outcome': r['outcome']}
                    for r in records if r['boundary'] == name and r['kind'] == 2]
        manifest = json.loads((ROOT / 'config/dataset-manifest.json').read_text())
        file = next(r for r in manifest['files'] if r['scale_factor'] == 1 and r['table'] == 'lineitem')
        assert file['sha256'] == 'fb17456ab8b1da1c2c6563f72b7253fac9aa9a5de226bd79b41a2c5fe782c151'
        result = {
            'schema_version': 1, 'status': 'ACTUAL_LOCAL_TRACE_PAGE_WALKTHROUGH',
            'source_raw_archive_sha256': EXPECTED, 'trace_index_sha256': objects['trace-index.json']['sha256'],
            'dataset_manifest_sha256': digest(ROOT / 'config/dataset-manifest.json'),
            'script_sha256': digest(Path(__file__)), 'trace_events_verified': event_count,
            'trace_integrity': audit, 'input_file': file, 'page_id': page_id,
            'identities': {key: records[0][key] for key in ('file_id', 'row_group_id', 'column_id', 'page_id')},
            'page_reader_ordinal': counters('parquet.page.reader_ordinal'),
            'page_native_type': counters('parquet.page.native_type'),
            'page_offsets': counters('parquet.page.offsets'),
            'page_sizes_compressed_uncompressed': counters('parquet.page.sizes'),
            'codec_input_output_bytes': counters('parquet.codec.bytes'),
            'codec_spans': spans('parquet.codec.decompress'),
            'value_decode_spans': spans('parquet.values.decode'),
            'values_requested_produced': counters('parquet.values.requested_produced'),
            'source_definitions': [
                'vendor/parquet-56.2.1/src/file/serialized_reader.rs:402',
                'vendor/parquet-56.2.1/src/file/serialized_reader.rs:892',
                'vendor/parquet-56.2.1/src/column/reader.rs:287',
            ],
            'interpretation': [
                'Page sizes are page-header payload sizes. Codec input/output sizes may differ for DataPageV2 level prefixes.',
                'Codec output is uncompressed encoded page bytes; value decoding subsequently interprets those bytes. It is not a SQL result buffer.',
                'Value-decoder calls can consume a page in several batches. Requested/produced counts are actual successful calls associated with this page identity.',
                'Durations are local emulated functional observations, not AWS Lambda performance or model-fitting data.',
                'Page/operator spans can overlap. Do not add these work sums to handler or query wall time.',
            ],
        }
        atomic_create_json(OUT, result)
        print(json.dumps({'output': str(OUT), 'page_id': page_id,
                          'codec_bytes': result['codec_input_output_bytes'], 'codec_spans': result['codec_spans'],
                          'value_calls': len(result['values_requested_produced']),
                          'values_produced': sum(r['value_b'] for r in result['values_requested_produced'])}))

if __name__ == '__main__':
    main()
