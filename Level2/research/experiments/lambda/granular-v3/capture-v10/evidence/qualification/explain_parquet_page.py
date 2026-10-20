"""Join the verified page example to its recorded column metadata."""
import json
from pathlib import Path
import sys
import tarfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'python'))
from actions import atomic_create_json, digest

def main():
    previous = ROOT / 'evidence/documentation/worked-parquet-page-v1.json'
    record = json.loads(previous.read_text())
    archive = ROOT / 'evidence/qualification/memory-probe/full-bootstrap-x86-v9-serial-prepared/output-share/full-bootstrap-eec81650-c577-4c6f-a727-d4643f204a9d.tar.gz'
    assert digest(archive) == record['source_raw_archive_sha256']
    with tarfile.open(archive) as source:
        rows = json.load(source.extractfile('./s3-events.json'))
        row = next(r for r in rows if r.get('status') == 200 and r.get('key', '').endswith('/trace/trace-index.json'))
        payload = source.extractfile('./s3-objects/' + Path(row['path']).name).read()
        import hashlib
        assert len(payload) == row['bytes'] and hashlib.sha256(payload).hexdigest() == record['trace_index_sha256'] == row['sha256']
        index = json.loads(payload)
    ids = record['identities']
    key = f"parquet/column/Some({ids['file_id']})/{ids['column_id']}"
    record['recorded_column_metadata_key'] = key
    record['recorded_column_metadata'] = index['metadata'][key]
    record['previous_analysis_sha256'] = digest(previous)
    record['metadata_join_script_sha256'] = digest(Path(__file__))
    record['interpretation'].append('This page has a compressed payload five bytes larger than its uncompressed payload. Compression is not guaranteed to reduce every individual page; the bytes shown are measurements, not an assumed compression ratio.')
    output = ROOT / 'evidence/documentation/worked-parquet-page-v2.json'
    atomic_create_json(output, record)
    print(json.dumps({'output': str(output), 'column': record['recorded_column_metadata'], 'page_id': record['page_id']}))

if __name__ == '__main__':
    main()
