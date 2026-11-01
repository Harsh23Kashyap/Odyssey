"""Independent DuckDB references for all twenty main query/scale combinations."""
import argparse
import datetime as dt
import decimal
import hashlib
import heapq
import json
import math
import re
import time
import tempfile
from pathlib import Path
from workloads import QUERIES, SCALES, TABLES, digest, catalog

ATOL, RTOL = 1e-6, 1e-8
ORDER = {'Q1': [('l_returnflag', 'asc'), ('l_linestatus', 'asc')],
         'Q3': [('revenue', 'desc'), ('o_orderdate', 'asc')],
         'Q6': [], 'Q9': [('nation', 'asc'), ('o_year', 'desc')],
         'Q18': [('o_totalprice', 'desc'), ('o_orderdate', 'asc')]}
LIMITS = {'Q3': 10, 'Q18': 100}

def scalar(value):
    if isinstance(value, (dt.date, dt.datetime)):
        return value.isoformat()
    if isinstance(value, decimal.Decimal):
        # Preserve Parquet decimal values without a conversion through float.
        return {'decimal': str(value)}
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError('nonfinite reference value')
    return value

def compare_value(actual, expected):
    expected_decimal = isinstance(expected,decimal.Decimal) or isinstance(expected,dict) and set(expected)=={'decimal'}
    if isinstance(actual, dict) and set(actual) == {'decimal'}:
        actual = decimal.Decimal(actual['decimal'])
    if isinstance(expected, dict) and set(expected) == {'decimal'}:
        expected = decimal.Decimal(expected['decimal'])
    if actual is None or expected is None:
        return actual is expected
    if isinstance(actual, bool) or isinstance(expected, bool):
        return type(actual) is type(expected) and actual == expected
    if isinstance(actual, int) and isinstance(expected, int):
        return actual == expected
    if isinstance(expected, int):
        # An integral oracle column keeps exact equality even when an engine
        # represents the observed value as a Decimal or floating number.
        if isinstance(actual, decimal.Decimal):
            return actual.is_finite() and actual == expected
        return isinstance(actual, float) and math.isfinite(actual) and actual == expected
    if expected_decimal:
        # Arrow JSON emits Decimal128 as a typed-schema string. Only the
        # expected decimal marker authorizes this conversion; ordinary strings
        # retain exact string equality and are never treated as numbers.
        if not isinstance(actual,(str,int,float,decimal.Decimal)):
            return False
        try:
            value=decimal.Decimal(str(actual))
            return value.is_finite() and expected.is_finite() and value==expected
        except decimal.InvalidOperation:
            return False
    if isinstance(actual, (float, decimal.Decimal)) or isinstance(expected, (float, decimal.Decimal)):
        if not isinstance(actual, (int, float, decimal.Decimal)) or not isinstance(expected, (int, float, decimal.Decimal)):
            return False
        a, b = decimal.Decimal(str(actual)), decimal.Decimal(str(expected))
        return a.is_finite() and b.is_finite() and abs(a-b) <= decimal.Decimal(str(ATOL)) + decimal.Decimal(str(RTOL))*abs(b)
    return scalar(actual) == scalar(expected)

def row_equal(actual, expected, columns):
    return set(actual) == set(expected) == set(columns) and all(compare_value(actual[c], expected[c]) for c in columns)

def multiset_matches(actual, expected, columns, allow_subset=False):
    """Bipartite matching preserves duplicate multiplicities under tolerance."""
    if (len(actual) != len(expected) and not allow_subset) or len(actual) > len(expected):
        return False
    edges = [[j for j, row in enumerate(expected) if row_equal(a, row, columns)] for a in actual]
    matched = {}
    def augment(i, visited):
        for j in edges[i]:
            if j in visited:
                continue
            visited.add(j)
            if j not in matched or augment(matched[j], visited):
                matched[j] = i
                return True
        return False
    return all(augment(i, set()) for i in range(len(actual)))

def order_groups(rows, keys, limit=None):
    groups = []
    position = 0
    while position < len(rows) and (limit is None or position < limit):
        end = position + 1
        # SQL tie groups use exact independent-engine order key equality, not
        # rounded floats. Numerical tolerance is used only comparing engines.
        while end < len(rows) and all(rows[end][key] == rows[position][key] for key, _ in keys):
            end += 1
        required = end-position if limit is None else min(end, limit)-position
        groups.append({'start': position, 'required_count': required, 'rows': rows[position:end],
                       'boundary_tie': required < end-position})
        position = end
    return groups

def compare_results(actual, expected):
    columns = expected['columns']
    if actual['columns'] != columns or len(actual['rows']) != expected['row_count']:
        return {'status': 'FAIL', 'reason': 'COLUMNS_OR_ROW_COUNT'}
    policy = expected['order_policy']
    if policy['kind'] == 'unordered_multiset':
        valid = multiset_matches(actual['rows'], expected['rows'], columns)
    else:
        valid = True
        for group in expected['tie_groups']:
            start, count = group['start'], group['required_count']
            selected = actual['rows'][start:start+count]
            if not multiset_matches(selected, group['rows'], columns, allow_subset=group['boundary_tie']):
                valid = False
                break
    return {'status': 'PASS' if valid else 'FAIL', 'reason': 'NUMERIC_AND_MULTIPLICITY_COMPARISON',
            'absolute_tolerance': ATOL, 'relative_tolerance': RTOL}

def normalized_type(native):
    value = str(native).upper()
    if value.startswith(('DECIMAL', 'NUMERIC')):
        return 'decimal'
    if any(x in value for x in ('DOUBLE', 'FLOAT', 'REAL')):
        return 'floating'
    if 'INT' in value:
        return 'integral'
    if 'DATE' in value or 'TIMESTAMP' in value:
        return 'temporal'
    if 'BOOL' in value:
        return 'boolean'
    if any(x in value for x in ('VARCHAR', 'STRING', 'TEXT')):
        return 'string'
    return 'unknown:' + value

def file_sha(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as handle:
        for block in iter(lambda: handle.read(1024*1024), b''):
            h.update(block)
    return h.hexdigest()

def canonical_decimal(value):
    """Exact base-ten normalization; never round using the Decimal context."""
    value = decimal.Decimal(value)
    if not value.is_finite():
        raise ValueError('nonfinite decimal')
    sign, digits, exponent = value.as_tuple()
    digits = ''.join(map(str, digits)).lstrip('0')
    if not digits:
        return '0'
    trimmed = digits.rstrip('0')
    exponent += len(digits)-len(trimmed)
    return ('-' if sign else '') + trimmed + 'e' + str(exponent)

def typed_row(row, families):
    cells = []
    for value, family in zip(row, families, strict=True):
        if value is None:
            cells.append(['null'])
        elif family == 'integer':
            if type(value) is not int:
                raise ValueError('integer type mismatch')
            cells.append(['integer', str(value)])
        elif family == 'decimal':
            cells.append(['decimal', canonical_decimal(value)])
        elif family == 'string':
            if not isinstance(value, str):
                raise ValueError('string type mismatch')
            cells.append(['string', value])
        elif family == 'date':
            if type(value) is not dt.date:
                raise ValueError('date type mismatch')
            cells.append(['date', value.isoformat()])
        elif family == 'boolean':
            if type(value) is not bool:
                raise ValueError('boolean type mismatch')
            cells.append(['boolean',value])
        else:
            raise ValueError('UNSUPPORTED_TOLERANT_VALIDATION: '+family)
    return json.dumps(cells, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode('utf-8')

class SortedRowHashes:
    """Bounded external sort of fixed32-byte hashes; preserve every duplicate."""
    def __init__(self, directory=None, chunk_rows=262144):
        self.directory = Path(directory) if directory else Path(tempfile.mkdtemp(prefix='granular-oracle-'))
        self.directory.mkdir(parents=True,exist_ok=True)
        self.chunk_rows = chunk_rows
        self.buffer, self.paths = [], []
        self.result_cache = None

    def add(self, value):
        if self.result_cache is not None:
            raise ValueError('digest already finalized')
        if len(value) != 32:
            raise ValueError('expected32-byte digest')
        self.buffer.append(value)
        if len(self.buffer) >= self.chunk_rows:
            self.flush()

    def flush(self):
        if not self.buffer:
            return
        path = self.directory/f'chunk-{len(self.paths):06d}.bin'
        with path.open('xb') as handle:
            handle.writelines(sorted(self.buffer))
        self.paths.append(path)
        self.buffer = []

    def finish(self):
        if self.result_cache is not None:
            return self.result_cache
        output = hashlib.sha256()
        if not self.paths:
            for value in sorted(self.buffer):
                output.update(value)
            self.buffer = []
        else:
            self.flush()
            handles = [path.open('rb') for path in self.paths]
            try:
                streams = [iter(lambda h=h:h.read(32),b'') for h in handles]
                for value in heapq.merge(*streams):
                    if len(value) != 32:
                        raise ValueError('truncated hash-sort spool')
                    output.update(value)
            finally:
                for handle in handles:
                    handle.close()
        self.result_cache = output.hexdigest()
        # These are disposable oracle-sort intermediates, never benchmark raw
        # records. Final digest and sorting parameters remain in the reference.
        for path in self.paths:
            path.unlink()
        self.directory.rmdir()
        return self.result_cache

class StreamingDigest:
    """Two independent 256-bit additive digests retain duplicate multiplicities.

    This is explicitly probabilistic validation, not an equality proof. The
    ordered hash additionally detects row-order changes where ordering applies.
    """
    def __init__(self, columns, families, spool_directory=None, chunk_rows=262144):
        if any(t not in ('integer','decimal','string','date','boolean') for t in families):
            raise ValueError('UNSUPPORTED_TOLERANT_VALIDATION')
        self.columns, self.families = list(columns), list(families)
        self.count, self.first, self.second = 0, 0, 0
        self.ordered = hashlib.sha256()
        self.sorted = SortedRowHashes(spool_directory,chunk_rows)

    def add(self, row):
        encoded = typed_row(row, self.families)
        first = hashlib.sha256(b'granular-v3-row-v1\0'+encoded).digest()
        second = hashlib.sha256(b'granular-v3-row-v1-second\0'+encoded).digest()
        self.first = (self.first+int.from_bytes(first,'big')) % (1<<256)
        self.second = (self.second+int.from_bytes(second,'big')) % (1<<256)
        self.ordered.update(first)
        self.sorted.add(first)
        self.count += 1

    def result(self):
        return dict(algorithm='v3-typed-row-v1', schema=[{'name':c,'family':t} for c,t in zip(self.columns,self.families)],
            rows=self.count, sum_sha256_mod_2_256=f'{self.first:064x}',
            second_sum_sha256_mod_2_256=f'{self.second:064x}', ordered_sha256=self.ordered.hexdigest(),
            sorted_row_hashes_sha256=self.sorted.finish(),
            sorted_hash_protocol={'algorithm':'external_merge_fixed32_bytes','chunk_rows':self.sorted.chunk_rows,
                                  'duplicates':'preserved','temporary_spools':'removed_after_successful_digest'},
            validation_strength='PROBABILISTIC_FULL_ROW_MULTIPLICITY_SCREENING',
            float_policy='UNSUPPORTED_TOLERANT_VALIDATION')

def compare_digest(actual, expected, ordered=False):
    fields = ['algorithm','schema','rows','sum_sha256_mod_2_256','second_sum_sha256_mod_2_256','sorted_row_hashes_sha256']
    if ordered:
        fields.append('ordered_sha256')
    mismatch = [key for key in fields if key not in actual or actual[key] != expected.get(key)]
    return {'status':'PASS_PROBABILISTIC' if not mismatch else 'FAIL', 'mismatched_fields':mismatch,
            'validation_strength':'PROBABILISTIC_FULL_ROW_MULTIPLICITY_SCREENING',
            'does_not_establish':'collision-free proof or floating point tolerance equality'}

def auxiliary_generate(manifest_path, output, template_ids=None, scales=(1,10), include_outputs=True):
    """Independent streaming DuckDB references, once per template/data identity.

    Resource settings do not alter the expected SQL result. Physical repartition
    is checked by the worker's actual operator manifest, in addition to this
    independent SQL-result oracle. Memory use is bounded by an8192-row batch.
    """
    import duckdb
    from actions import atomic_create_json
    output = Path(output)
    output.mkdir(parents=True,exist_ok=True)
    manifest = json.loads(Path(manifest_path).read_text())
    workload = catalog()
    definitions = [r for r in workload['operator_templates'] if template_ids is None or r['template_id'] in template_ids]
    ledger = []
    for sf in scales:
        db = duckdb.connect()
        try:
            db.execute('SET threads=2')
            db.execute("SET memory_limit='2GB'")
            spill = output/f'duckdb-spill-sf{sf}'
            spill.mkdir(exist_ok=True)
            db.execute('SET temp_directory = ?', [str(spill.resolve())])
            inputs = []
            for item in manifest['files']:
                if item['scale_factor'] != sf or item['table'] not in ('lineitem','orders'):
                    continue
                path = Path(item['local_path'])
                if file_sha(path) != item['sha256']:
                    raise ValueError('input identity mismatch')
                db.read_parquet(str(path)).create_view(item['table'])
                inputs.append({'table':item['table'],'sha256':item['sha256'],'bytes':path.stat().st_size})
            tasks = [(r['template_id']+f'-SF{sf}', r['sql'], r['result_policy']=='ordered',r['tables']) for r in definitions]
            # Small completed oracles become available first for integration.
            tasks.sort(key=lambda task:(not task[0].startswith(('T08-','T13-')),task[0]))
            if include_outputs and sf == 1:
                outputs = {r['row_count']:r for r in workload['output_cells']}
                tasks += [(f'W{n}',r['fixture_sql'],True,['lineitem']) for n,r in sorted(outputs.items())]
            for identity,sql,ordered,tables in tasks:
                destination = output/f'{identity}.json'
                if destination.exists():
                    raise ValueError('refusing to overwrite auxiliary reference: '+str(destination))
                started = time.monotonic_ns()
                cursor = db.execute(sql)
                columns = [c[0] for c in cursor.description]
                native = [str(c[1]) for c in cursor.description]
                family_map = {'integral':'integer','temporal':'date'}
                families = [family_map.get(normalized_type(t),normalized_type(t)) for t in native]
                accumulator = StreamingDigest(columns,families,output/f'hash-spool-{identity}')
                while batch := cursor.fetchmany(8192):
                    for row in batch:
                        accumulator.add(row)
                reference = dict(schema_version=3,identity=identity,scale_factor=sf,sql_sha256=digest(sql.encode()),
                    input_manifest_sha256=file_sha(manifest_path),inputs=[i for i in inputs if i['table'] in tables],
                    native_types=native,ordered=ordered,digest=accumulator.result(),
                    oracle={'engine':'DuckDB','version':duckdb.__version__,'source':'actual_streamed_local_execution',
                            'elapsed_ns':time.monotonic_ns()-started})
                atomic_create_json(destination,reference)
                entry={'identity':identity,'path':str(destination.resolve()),'sha256':file_sha(destination),
                       'status':'DUCKDB_STREAM_REFERENCE_GENERATED','row_count':accumulator.count}
                ledger.append(entry)
                print(json.dumps(entry),flush=True)
        finally:
            db.close()
    atomic_create_json(output/'coverage.json',{'schema_version':3,'records':ledger,
        'requested_templates':len(definitions),'requested_scales':list(scales),'generated':len(ledger),
        'datafusion_crosscheck_status':'PENDING','validation_strength':'PROBABILISTIC_FULL_ROW_MULTIPLICITY_SCREENING'})
    return ledger

def generate(manifest_path, sql_directory, output, queries=QUERIES, scales=SCALES):
    import duckdb
    manifest = json.loads(Path(manifest_path).read_text())
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    ledger = []
    for sf in scales:
        db = duckdb.connect()
        try:
            db.execute('SET threads=2')
            db.execute("SET memory_limit='4GB'")
            files = [f for f in manifest['files'] if f['scale_factor'] == sf]
            identities = []
            for f in files:
                if f['table'] not in TABLES:
                    raise ValueError('unrecognized table identifier')
                path = Path(f['local_path'])
                actual_sha = file_sha(path)
                if actual_sha != f['sha256'] or path.stat().st_size != f.get('size_bytes', f.get('bytes', path.stat().st_size)):
                    raise ValueError('input manifest mismatch: ' + f['table'])
                db.read_parquet(str(path)).create_view(f['table'])
                identities.append({'table': f['table'], 'sha256': actual_sha, 'bytes': path.stat().st_size})
            for query in queries:
                sql = (Path(sql_directory)/f'{query}.sql').read_text()
                # Preserve the frozen workload SQL. Removing its terminal limit
                # is a separate oracle operation solely to enumerate valid ties.
                oracle_sql = re.sub(r'\s+LIMIT\s+(10|100)\s*;?\s*$', '', sql, flags=re.I) if query in LIMITS else sql
                start = time.monotonic_ns()
                cursor = db.execute(oracle_sql)
                columns = [c[0] for c in cursor.description]
                types = [str(c[1]) for c in cursor.description]
                all_rows = [dict(zip(columns, map(scalar, row))) for row in cursor.fetchall()]
                elapsed = time.monotonic_ns()-start
                rows = all_rows[:LIMITS[query]] if query in LIMITS else all_rows
                reference = dict(schema_version=3, query=query, scale_factor=sf, sql_sha256=digest(sql.encode()),
                    input_identity=digest(identities), inputs=identities, columns=columns,
                    column_types=[{'name': c, 'native': t, 'semantic': normalized_type(t)} for c, t in zip(columns, types)],
                    rows=rows, row_count=len(rows), order_policy={'kind': 'ordered_ties' if ORDER[query] else 'unordered_multiset',
                        'keys': ORDER[query], 'limit': LIMITS.get(query)},
                    tie_groups=order_groups(all_rows, ORDER[query], LIMITS.get(query)) if ORDER[query] else [],
                    oracle={'engine': 'DuckDB', 'version': duckdb.__version__, 'oracle_sql_sha256': digest(oracle_sql.encode()),
                            'elapsed_ns': elapsed, 'source': 'actual_local_execution'},
                    numeric_policy={'atol': ATOL, 'rtol': RTOL, 'formula': 'abs(actual-expected)<=atol+rtol*abs(expected)'})
                destination = output/f'{query}-SF{sf}.json'
                if destination.exists():
                    raise ValueError('reference output already exists: ' + str(destination))
                destination.write_text(json.dumps(reference, indent=2, allow_nan=False)+'\n')
                ledger.append({'query': query, 'scale_factor': sf, 'status': 'DUCKDB_REFERENCE_GENERATED',
                               'path': str(destination.resolve()), 'sha256': file_sha(destination)})
                (output/'coverage.json').write_text(json.dumps({'schema_version': 3, 'records': ledger,
                    'expected_main_combinations': 20, 'generated': len(ledger),
                    'datafusion_crosscheck_status': 'PENDING'}, indent=2)+'\n')
                print(json.dumps(ledger[-1]), flush=True)
        finally:
            db.close()
    return ledger

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['generate', 'compare', 'auxiliary-generate'])
    parser.add_argument('--manifest', type=Path)
    parser.add_argument('--sql-directory', type=Path)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--actual', type=Path)
    parser.add_argument('--expected', type=Path)
    parser.add_argument('--templates', nargs='+')
    parser.add_argument('--scales', nargs='+', type=int, default=[1,10])
    parser.add_argument('--no-outputs', action='store_true')
    args = parser.parse_args()
    if args.command == 'auxiliary-generate':
        if not args.manifest or not args.output:
            parser.error('auxiliary-generate requires manifest and output')
        auxiliary_generate(args.manifest,args.output,args.templates,tuple(args.scales),not args.no_outputs)
    elif args.command == 'generate':
        if not all((args.manifest, args.sql_directory, args.output)):
            parser.error('generate requires manifest, sql-directory, output')
        generate(args.manifest, args.sql_directory, args.output)
    else:
        if not args.actual or not args.expected:
            parser.error('compare requires actual and expected')
        result = compare_results(json.loads(args.actual.read_text()), json.loads(args.expected.read_text()))
        print(json.dumps(result))
        return 0 if result['status'] == 'PASS' else 1

if __name__ == '__main__':
    raise SystemExit(main())
