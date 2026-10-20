"""Frozen auxiliary workload catalog; preparation does not run queries."""
import argparse
import hashlib
import itertools
import json
import base64
import datetime
import decimal
import struct
from pathlib import Path

SCALES = (1, 2, 5, 10)
MEMORIES = (1769, 3072, 6144, 10240)
PARTITIONS = (1, 2)
QUERIES = ('Q1', 'Q3', 'Q6', 'Q9', 'Q18')
TABLES = ('lineitem', 'orders', 'customer', 'part', 'partsupp', 'supplier', 'nation', 'region')

def digest(value):
    raw = value if isinstance(value, bytes) else json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()
    return hashlib.sha256(raw).hexdigest()

def catalog():
    definitions = [
        ('scan_narrow', 'SELECT l_orderkey FROM lineitem'),
        ('scan_wide', 'SELECT * FROM lineitem'),
        *[(f'filter_quantity_{n}', f'SELECT l_orderkey, l_quantity FROM lineitem WHERE l_quantity < {n}') for n in (1, 25, 50)],
        ('projection_simple', 'SELECT l_extendedprice * (1 - l_discount) AS revenue FROM lineitem'),
        ('projection_complex', "SELECT (l_extendedprice * (CAST('1.00' AS DECIMAL(3,2)) - l_discount)) * (CAST('1.00' AS DECIMAL(3,2)) + l_tax) + l_quantity * CAST('0.125' AS DECIMAL(4,3)) AS amount FROM lineitem"),
        ('group_few', 'SELECT l_returnflag, l_linestatus, SUM(l_quantity) AS qty FROM lineitem GROUP BY l_returnflag, l_linestatus'),
        ('group_many', 'SELECT l_orderkey, SUM(l_quantity) AS qty FROM lineitem GROUP BY l_orderkey'),
        ('join_small', "SELECT l.l_orderkey, l.l_linenumber, l.l_extendedprice FROM lineitem l JOIN orders o ON l.l_orderkey = o.o_orderkey WHERE o.o_orderdate < DATE '1992-02-01'"),
        ('join_large', "SELECT l.l_orderkey, l.l_linenumber, l.l_extendedprice FROM lineitem l JOIN orders o ON l.l_orderkey = o.o_orderkey WHERE o.o_orderdate < DATE '1998-01-01'"),
        ('sort_full', 'SELECT l_orderkey, l_linenumber, l_extendedprice FROM lineitem ORDER BY l_extendedprice DESC, l_orderkey, l_linenumber'),
        ('sort_topk', 'SELECT l_orderkey, l_linenumber, l_extendedprice FROM lineitem ORDER BY l_extendedprice DESC, l_orderkey, l_linenumber LIMIT 100'),
        ('physical_repartition', 'SELECT l_orderkey, l_linenumber, l_extendedprice FROM lineitem'),
    ]
    templates = []
    cells = []
    for i, (name, sql) in enumerate(definitions, 1):
        template_id = f'T{i:02d}'
        row = dict(template_id=template_id, name=name, sql=sql, sql_sha256=digest(sql.encode()),
                   tables=['lineitem', 'orders'] if name.startswith('join_') else ['lineitem'],
                   result_policy='ordered' if name.startswith('sort_') else 'unordered_multiset',
                   sink='streaming_validate', physical_override=None)
        if name == 'physical_repartition':
            row['physical_override'] = {'operator': 'RepartitionExec', 'partitioning': 'RoundRobinBatch',
                                        'partitions_source': 'target_partitions', 'must_observe_operator': True}
        templates.append(row)
        for sf, memory, partitions in itertools.product((1, 10), (1769, 10240), PARTITIONS):
            cells.append(dict(cell_id=f'{template_id}-sf{sf}-m{memory}-n{partitions}', template_id=template_id,
                              scale_factor=sf, memory_mb=memory, target_partitions=partitions))
    outputs = [dict(cell_id=f'W{fmt}-{count}-m{memory}', format=fmt, row_count=count, scale_factor=1,
                    memory_mb=memory, target_partitions=1,
                    fixture_sql=f'SELECT l_orderkey, l_linenumber, l_quantity, l_extendedprice, l_shipdate FROM lineitem ORDER BY l_orderkey, l_linenumber LIMIT {count}',
                    compression='snappy' if fmt == 'parquet' else 'none', separate_fixture_preparation=True)
               for count, fmt, memory in itertools.product((1000, 10000, 100000), ('ipc', 'parquet'), (1769, 10240))]
    return dict(schema_version=3, scope='auxiliary_only_not_main_confirmation',
                operator_templates=templates, operator_cells=cells, output_cells=outputs,
                counts={'operator_templates': 14, 'operator_cells': 112, 'output_cells': 12, 'total_cells': 124},
                controls={'conditioning': 2, 'retained': 3, 'attempt_cap_per_cell': 8},
                correctness={'integer_string_date_null': 'exact', 'float_atol': 1e-6, 'float_rtol': 1e-8,
                             'unordered': 'multiplicity-preserving matching; hashes are probabilistic screening only',
                             'float_hash': 'never rounded to claim numeric equality'})

def operator_presence(template_id, nodes):
    expected = {'T01': ['DataSourceExec'], 'T02':['DataSourceExec'],
        **{f'T{i:02d}':['DataSourceExec','FilterExec'] for i in (3,4,5)},
        **{f'T{i:02d}':['DataSourceExec','ProjectionExec'] for i in (6,7)},
        **{f'T{i:02d}':['DataSourceExec','AggregateExec'] for i in (8,9)},
        **{f'T{i:02d}':['DataSourceExec','HashJoinExec','FilterExec'] for i in (10,11)},
        'T12':['DataSourceExec','SortExec'],'T13':['DataSourceExec','SortExec(TopK)'],
        'T14':['DataSourceExec','RepartitionExec']}[template_id]
    entries=[]
    for name in expected:
        ids=[n['node_id'] for n in nodes if n['name']==name]
        entries.append({'operator':name,'status':'PRESENT_IN_PLAN' if ids else 'NOT_PRESENT_IN_PLAN','node_ids':ids})
    return {'protocol':'aux-operator-presence-v1','template_id':template_id,
        'all_expected_present':all(x['status']=='PRESENT_IN_PLAN' for x in entries),'operators':entries,
        'absence_semantics':'Optimizer removal/fusion is explicit absence, not zero operator duration; query correctness is checked separately.'}


def prepare(output):
    result = catalog()
    result['catalog_sha256'] = digest(result)
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    encoded = json.dumps(result, indent=2, allow_nan=False) + '\n'
    if output.exists():
        if output.read_text() != encoded:
            raise ValueError('refusing to overwrite a different workload catalog')
        return result
    from actions import atomic_create
    atomic_create(output,encoded.encode())
    return result

def metadata_value(value):
    """Preserve typed metadata, including binary map keys, without string coercion."""
    if isinstance(value,bytes):
        return {'type':'binary','encoding':'base64','value':base64.b64encode(value).decode()}
    if isinstance(value,decimal.Decimal):
        return {'type':'decimal','value':str(value)}
    if isinstance(value,(datetime.date,datetime.datetime)):
        return {'type':type(value).__name__,'value':value.isoformat()}
    if isinstance(value,dict):
        if all(isinstance(k,str) for k in value):
            return {k:metadata_value(v) for k,v in value.items()}
        return {'type':'map','entries':[[metadata_value(k),metadata_value(v)] for k,v in value.items()]}
    if isinstance(value,(list,tuple)):
        return [metadata_value(v) for v in value]
    return value

def parquet_catalog(manifest_path,output):
    """Archive all exposed footer metadata plus original serialized footers.

    No workload query is collected. DuckDB metadata functions expose physical
    types and raw values; unsupported page-index structures remain explicitly
    unavailable through this API and recoverable from the preserved footer.
    """
    import duckdb
    from actions import atomic_create,atomic_create_json,digest as file_digest
    manifest_path,output=Path(manifest_path),Path(output)
    manifest=json.loads(manifest_path.read_text());output.mkdir(parents=True,exist_ok=True)
    ledger=[]
    db=duckdb.connect()
    try:
        for item in manifest['files']:
            path=Path(item['local_path']);size=path.stat().st_size
            if size != item['size_bytes'] or file_digest(path) != item['sha256']:
                raise ValueError('frozen Parquet input identity mismatch: '+str(path))
            name=f"{item['table']}-SF{item['scale_factor']}"
            extracted={}
            for function in ('parquet_file_metadata','parquet_schema','parquet_metadata','parquet_kv_metadata'):
                cursor=db.execute(f'SELECT * FROM {function}(?)',[str(path)])
                columns=[d[0] for d in cursor.description]
                extracted[function]={'columns':[{'name':d[0],'duckdb_type':str(d[1])} for d in cursor.description],
                                     'rows':[dict(zip(columns,map(metadata_value,row))) for row in cursor.fetchall()]}
            with path.open('rb') as handle:
                magic=handle.read(4);handle.seek(-8,2);trailer=handle.read(8)
                if magic != b'PAR1' or trailer[4:] != b'PAR1':
                    raise ValueError('unsupported or invalid Parquet magic')
                footer_length=struct.unpack('<I',trailer[:4])[0]
                if footer_length > size-12:
                    raise ValueError('invalid footer length')
                footer_start=size-8-footer_length;handle.seek(footer_start);footer=handle.read(footer_length)
                if len(footer) != footer_length:
                    raise ValueError('truncated Parquet footer')
            footer_path=output/(name+'.footer.bin');atomic_create(footer_path,footer)
            record={'schema_version':3,'source':'actual_frozen_Parquet_footer_metadata','query_executed':False,
                'input':item,'input_manifest_sha256':file_digest(manifest_path),'metadata_engine':{'name':'DuckDB','version':duckdb.__version__},
                'raw_metadata':extracted,'serialized_footer':{'path':str(footer_path.resolve()),'sha256':file_digest(footer_path),
                    'offset_bytes':footer_start,'length_bytes':footer_length,'format':'Parquet FileMetaData compact Thrift; exact original bytes'},
                'availability':{'row_group_column_chunk_metadata':'EXPOSED_AND_ARCHIVED','column_offset_index_structures':'NOT_EXPOSED_BY_THIS_DUCKDB_API',
                    'column_page_index_structures':'NOT_EXPOSED_BY_THIS_DUCKDB_API','page_bodies':'NOT_READ_BY_METADATA_CAPTURE',
                    'null_field':'NOT_REPORTED_IN_EXTRACTED_METADATA; not substituted with zero',
                    'statistics':'retain returned strings together with physical/logical types and exactness flags; original footer retained'},
                'units':{'offsets_and_sizes':'bytes','num_rows_num_values_null_count_distinct_count':'counts',
                         'compression_encodings':'native codec/encoding identifiers','column_order':'native metadata'}}
            destination=output/(name+'.json');atomic_create_json(destination,record)
            ledger.append({'table':item['table'],'scale_factor':item['scale_factor'],'path':str(destination.resolve()),
                           'sha256':file_digest(destination),'footer_path':str(footer_path.resolve()),'footer_sha256':file_digest(footer_path),
                           'column_chunks':len(extracted['parquet_metadata']['rows'])})
            print(json.dumps({'status':'PARQUET_METADATA_ARCHIVED',**ledger[-1]}),flush=True)
    finally:
        db.close()
    result={'schema_version':3,'status':'ACTUAL_METADATA_ARCHIVED','count':len(ledger),'entries':ledger,
            'input_manifest_sha256':file_digest(manifest_path),'query_executed':False}
    atomic_create_json(output/'catalog.json',result)
    return result

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['prepare','metadata'])
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--manifest',type=Path)
    args = parser.parse_args()
    if args.command == 'metadata':
        if not args.manifest:
            parser.error('metadata requires manifest')
        result=parquet_catalog(args.manifest,args.output)
        print(json.dumps({'status':result['status'],'count':result['count']}))
    else:
        result = prepare(args.output)
        print(json.dumps({'status': 'PREPARED_NOT_EXECUTED', 'catalog_sha256': result['catalog_sha256'], **result['counts']}))

if __name__ == '__main__':
    main()
