#!/usr/bin/env python3
"""Prepare paired tiny-Q6 Parquet inputs; does not run the worker or campaign."""
import argparse, datetime, hashlib, json
from pathlib import Path

ROWS = 4096
EXPECTED_REVENUE = 12288.0

def sha(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('outdir', type=Path)
    args = ap.parse_args()
    out = args.outdir.resolve()
    out.mkdir(parents=True, exist_ok=False)
    try:
        import pyarrow as pa
        import pyarrow.parquet as pq
    except ImportError as e:
        raise SystemExit('pyarrow is required; install nothing automatically; preparation only') from e
    # Identical values and schema as source-snapshot/src/bin/remote_query_probe.rs.
    schema = pa.schema([
        pa.field('l_extendedprice', pa.float64(), nullable=False),
        pa.field('l_discount', pa.float64(), nullable=False),
        pa.field('l_quantity', pa.float64(), nullable=False),
        pa.field('l_shipdate', pa.date32(), nullable=False),
    ])
    rows = {
        'l_extendedprice': [100.0] * ROWS,
        'l_discount': [0.06 if i % 2 == 0 else 0.1 for i in range(ROWS)],
        'l_quantity': [10.0] * ROWS,
        'l_shipdate': [datetime.date(1994, 6, 1)] * ROWS,
    }
    table = pa.Table.from_pydict(rows, schema=schema)
    files = []
    for label, codec, pyarrow_codec in [('snappy', 'SNAPPY', 'snappy'), ('uncompressed', 'UNCOMPRESSED', None)]:
        path = out / f'lineitem-{label}.parquet'
        pq.write_table(table, path, compression=pyarrow_codec, use_dictionary=False,
                       row_group_size=128, write_batch_size=32, version='2.6')
        actual_codecs = {pq.read_metadata(path).row_group(rg).column(0).compression
                         for rg in range(pq.read_metadata(path).num_row_groups)}
        if actual_codecs != {codec}:
            raise SystemExit(f"Parquet footer codec mismatch for {label}: {sorted(actual_codecs)}")
        files.append({'variant': label, 'codec': codec, 'path': path.name,
                      'bytes': path.stat().st_size, 'sha256': sha(path)})
    arrow_tables = [pq.read_table(out / item['path']) for item in files]
    if not arrow_tables[0].equals(arrow_tables[1]):
        raise SystemExit('codec outputs do not decode to identical Arrow tables')
    try:
        import duckdb
    except ImportError as e:
        raise SystemExit('duckdb is required for the independent local Q6 reference; install nothing automatically') from e
    refs = []
    for item in files:
        con = duckdb.connect(':memory:')
        path_sql = str(out / item['path']).replace("'", "''")
        con.execute(f"CREATE VIEW lineitem AS SELECT * FROM read_parquet('{path_sql}')")
        value = con.execute("SELECT SUM(l_extendedprice*l_discount) AS revenue FROM lineitem WHERE l_shipdate >= DATE '1994-01-01' AND l_shipdate < DATE '1995-01-01' AND l_discount BETWEEN 0.05 AND 0.07 AND l_quantity < 24").fetchone()[0]
        con.close()
        if value != EXPECTED_REVENUE:
            raise SystemExit(f"independent DuckDB Q6 result mismatch: {item['variant']}: {value!r}")
        item['duckdb_reference_rows'] = 1
        item['duckdb_reference_revenue'] = value
        refs.append(value)
    if refs[0] != refs[1]:
        raise SystemExit('codec arms produced different independent Q6 values')
    manifest = {
        'schema_version': 1,
        'classification': 'LOCAL_DECODER_AB_FIXTURE_ONLY_NOT_CAMPAIGN_EVIDENCE',
        'logical_input': {'table': 'lineitem', 'rows': ROWS,
          'schema': [{'name': f.name, 'type': str(f.type), 'nullable': f.nullable} for f in schema],
          'values': {'l_extendedprice': '100.0 for all rows',
            'l_discount': '0.06 for even row index, 0.1 for odd row index',
            'l_quantity': '10.0 for all rows', 'l_shipdate': '1994-06-01 for all rows'},
          'query': 'Q6', 'reference_rows': 1, 'reference_revenue': EXPECTED_REVENUE},
        'writer': {'use_dictionary': False, 'row_group_size': 128,
          'data_page_size': 'PyArrow default', 'write_batch_size': 32, 'version': '2.6',
          'pyarrow_version': pa.__version__, 'arrow_decoded_tables_equal': True,
          'duckdb_version': duckdb.__version__, 'duckdb_q6_values_equal': True},
        'variants': files,
    }
    logical = json.dumps(manifest['logical_input'], sort_keys=True, separators=(',', ':')).encode()
    (out / 'canonical-logical-input.json').write_bytes(logical + b'\n')
    (out / 'logical-input.sha256').write_text(sha(out / 'canonical-logical-input.json') + '  canonical-logical-input.json\n')
    (out / 'input-hash-manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
    print(json.dumps({'status': 'FIXTURE_PREPARED', 'outdir': str(out), 'variants': files}, indent=2))

if __name__ == '__main__':
    main()
