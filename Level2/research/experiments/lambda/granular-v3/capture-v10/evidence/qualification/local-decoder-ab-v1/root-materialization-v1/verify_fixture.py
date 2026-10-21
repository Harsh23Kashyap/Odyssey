"""Inspect teaching-file bytes and footers; no worker, VM, or AWS execution."""
from pathlib import Path
import json,hashlib
import pyarrow.parquet as pq
import duckdb
HERE=Path(__file__).resolve().parent;BASE=HERE/'inputs'
v=json.loads((BASE/'input-hash-manifest.json').read_text());line=(BASE/'logical-input.sha256').read_text().strip();h,name=line.split('  ',1)
assert name=='canonical-logical-input.json' and hashlib.sha256((BASE/name).read_bytes()).hexdigest()==h
assert json.loads((BASE/name).read_text())==v['logical_input']
rows=[]
sql="SELECT COUNT(*) AS qualifying_rows, SUM(l_extendedprice*l_discount) AS revenue FROM read_parquet(?) WHERE l_shipdate>=DATE '1994-01-01' AND l_shipdate<DATE '1995-01-01' AND l_discount BETWEEN 0.05 AND 0.07 AND l_quantity<24"
for r in v['variants']:
 p=BASE/r['path'];body=p.read_bytes();assert len(body)==r['bytes'] and hashlib.sha256(body).hexdigest()==r['sha256'];assert body[:4]==body[-4:]==b'PAR1'
 m=pq.read_metadata(p);codecs={m.row_group(i).column(j).compression for i in range(m.num_row_groups) for j in range(m.num_columns)}
 assert codecs=={r['codec']} and m.num_rows==4096 and m.num_row_groups==32 and m.num_columns==4
 c=duckdb.connect(':memory:');actual=c.execute(sql,[str(p)]).fetchone();c.close();assert actual==(2048,12288.0)
 rows.append({**r,'row_groups':m.num_row_groups,'rows':m.num_rows,'columns':m.num_columns,'footer_codecs':sorted(codecs),'qualifying_rows':actual[0],'duckdb_revenue':actual[1],'footer_length_bytes':int.from_bytes(body[-8:-4],'little'),'schema':str(pq.read_schema(p))})
assert pq.read_table(BASE/v['variants'][0]['path']).equals(pq.read_table(BASE/v['variants'][1]['path']))
out={'status':'TEACHING_INPUT_BYTES_FOOTERS_AND_DUCKDB_REFERENCE_VERIFIED','variants':rows,'logical_file_sha256':h,'duckdb_sql':sql,'table_logical_equality':True,'worker_executions':0,'vm_executions':0,'aws_invocations':0,'limitation':'Repetitive synthetic teaching data, not TPC-H scale-factor data or a runtime/compression-speed benchmark. Whole-file size includes Parquet metadata. The pair is unnecessary to repeat already retained native decoder tests.'}
with (HERE/'verification.json').open('x') as f:json.dump(out,f,indent=2,sort_keys=True);f.write('\n')
print(json.dumps(out))
