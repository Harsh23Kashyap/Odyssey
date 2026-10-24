"""Streaming, integer-exact reader for the frozen granular binary event format."""
import argparse
import hashlib
import gzip
import json
from pathlib import Path
import struct

MAGIC=b'GTRACE3\0'
NAMES=('sequence','offset_ns','thread_id','span_id','parent_span_id','boundary_id','kind','outcome','node_id','partition_id','task_id','file_id','row_group_id','column_id','page_id','batch_id','value_a','value_b','thread_cpu_ns','duration_ns','reserved_a','reserved_b')
RECORD=struct.Struct('<22Q')
ABSENT=2**64-1

IDENTITY_CONTRACT='parquet-reader-page-batch-v1'
PAGE_SCOPES={'parquet.page.decode_setup','parquet.codec.decompress','parquet.codec.bytes',
             'parquet.values.decode','parquet.level.definition','parquet.level.repetition'}
COLUMN_SCOPES={'parquet.column.read_records','parquet.column.skip_records','parquet.codec.create'}
BATCH_SCOPES={'parquet.batch.decode_to_arrow','parquet.batch.reader_ordinal'}
PAGE_METADATA={'parquet.page.reader_ordinal':'reader','parquet.page.native_type':'native',
               'parquet.page.offsets':'offsets','parquet.page.sizes':'sizes'}


class IdentityAudit:
    """Disk-backed joins validate native identities without retaining a trace in memory."""
    def __init__(self,db):
        self.db=db;self.errors=set();self.counts={}
        db.executescript('''
          CREATE TABLE pages(page TEXT PRIMARY KEY,file TEXT,rg TEXT,col TEXT,mismatch INTEGER DEFAULT 0,
            reader TEXT,ordinal TEXT,native_index TEXT,page_type TEXT,header TEXT,payload TEXT,
            compressed TEXT,uncompressed TEXT,reader_count INTEGER DEFAULT 0,native_count INTEGER DEFAULT 0,
            offsets_count INTEGER DEFAULT 0,sizes_count INTEGER DEFAULT 0);
          CREATE TABLE batches(batch TEXT PRIMARY KEY,file TEXT,rg TEXT,mismatch INTEGER DEFAULT 0,
            reader TEXT,ordinal TEXT,map_count INTEGER DEFAULT 0,begin_count INTEGER DEFAULT 0);
        ''')

    def consume(self,event):
        name=event['boundary']
        if name in PAGE_SCOPES or name in PAGE_METADATA:scope='page';required=('file_id','row_group_id','column_id','page_id')
        elif name in COLUMN_SCOPES:scope='column';required=('file_id','row_group_id','column_id')
        elif name in BATCH_SCOPES:scope='batch';required=('file_id','row_group_id','batch_id')
        else:return
        self.counts[name]=self.counts.get(name,0)+1
        missing=[key for key in required if event.get(key) is None]
        if missing:
            self.errors.add('MISSING_IDENTITIES:'+name+':'+','.join(missing));return
        if scope=='column':return
        a,b=event['value_a'],event['value_b']
        if scope=='page':
            key=str(event['page_id']);values=(key,str(event['file_id']),str(event['row_group_id']),str(event['column_id']))
            self.db.execute('''INSERT INTO pages(page,file,rg,col) VALUES(?,?,?,?) ON CONFLICT(page)
              DO UPDATE SET mismatch=pages.mismatch OR pages.file!=excluded.file OR pages.rg!=excluded.rg OR pages.col!=excluded.col''',values)
            metadata=PAGE_METADATA.get(name)
            if metadata:
                if event['kind']!=4:self.errors.add('PAGE_METADATA_NOT_COUNTER:'+name)
                fields={'reader':('reader','ordinal'),'native':('native_index','page_type'),
                        'offsets':('header','payload'),'sizes':('compressed','uncompressed')}[metadata]
                self.db.execute(f'UPDATE pages SET {fields[0]}=?,{fields[1]}=?,{metadata}_count={metadata}_count+1 WHERE page=?',(str(a),str(b),key))
                if metadata=='reader' and (a==ABSENT or b==ABSENT):self.errors.add('PAGE_READER_ORDINAL_ABSENT')
                if metadata=='native' and b not in (0,1,2,3):self.errors.add('PAGE_NATIVE_TYPE_INVALID')
                if metadata=='offsets' and b==ABSENT:self.errors.add('PAGE_PAYLOAD_OFFSET_ABSENT')
                if metadata=='sizes' and (a==ABSENT or b==ABSENT):self.errors.add('PAGE_SIZE_ABSENT')
        else:
            key=str(event['batch_id'])
            self.db.execute('''INSERT INTO batches(batch,file,rg) VALUES(?,?,?) ON CONFLICT(batch)
              DO UPDATE SET mismatch=batches.mismatch OR batches.file!=excluded.file OR batches.rg!=excluded.rg''',
              (key,str(event['file_id']),str(event['row_group_id'])))
            if name=='parquet.batch.reader_ordinal':
                if event['kind']!=4:self.errors.add('BATCH_METADATA_NOT_COUNTER')
                self.db.execute('UPDATE batches SET reader=?,ordinal=?,map_count=map_count+1 WHERE batch=?',(str(a),str(b),key))
                if a==ABSENT or b==ABSENT:self.errors.add('BATCH_READER_ORDINAL_ABSENT')
            elif event['kind']==1:
                self.db.execute('UPDATE batches SET begin_count=begin_count+1 WHERE batch=?',(key,))

    def finish(self,integrity_only=False):
        checks=[('PAGE_ID_REUSED_OR_CONTEXT_CHANGED','SELECT count(*) FROM pages WHERE mismatch!=0'),
          ('PAGE_METADATA_MISSING_OR_DUPLICATED','SELECT count(*) FROM pages WHERE reader_count!=1 OR native_count!=1 OR offsets_count!=1 OR sizes_count!=1'),
          ('PAGE_READER_ORDINAL_REUSED','SELECT count(*) FROM (SELECT reader,ordinal FROM pages GROUP BY reader,ordinal HAVING count(*)>1)'),
          ('BATCH_ID_REUSED_OR_CONTEXT_CHANGED','SELECT count(*) FROM batches WHERE mismatch!=0'),
          ('BATCH_MAPPING_MISSING_OR_REUSED','SELECT count(*) FROM batches WHERE map_count!=1 OR begin_count!=1'),
          ('BATCH_READER_ORDINAL_REUSED','SELECT count(*) FROM (SELECT reader,ordinal FROM batches GROUP BY reader,ordinal HAVING count(*)>1)')]
        for error,query in checks:
            if self.db.execute(query).fetchone()[0]:self.errors.add(error)
        result={'contract':IDENTITY_CONTRACT,'complete':not self.errors,'errors':sorted(self.errors)}
        if not integrity_only:
            result.update(checked_boundary_event_counts=self.counts,
                distinct_pages=self.db.execute('SELECT count(*) FROM pages').fetchone()[0],
                distinct_batch_calls=self.db.execute('SELECT count(*) FROM batches').fetchone()[0],
                scope='Page scopes require file/row-group/column/page; broad column scopes require file/row-group/column; multi-column batches require file/row-group/batch, without invented column/page IDs.')
        return result

def events(directory,index):
    directory=Path(directory)
    for chunk in index['chunks']:
        path=directory/chunk['filename']
        if path.parent!=directory or path.is_symlink():raise ValueError('unsafe chunk path')
        sha=hashlib.sha256();count=0;size=0
        compressed=path.with_name(path.name+'.gz')
        if not path.exists() and compressed.is_symlink():raise ValueError('unsafe compressed chunk path')
        opener=path.open('rb') if path.exists() else gzip.open(compressed,'rb')
        with opener as f:
            magic=f.read(8);sha.update(magic);size+=len(magic)
            if magic!=MAGIC:raise ValueError('invalid trace magic')
            while data:=f.read(RECORD.size):
                sha.update(data);size+=len(data)
                if len(data)!=RECORD.size:raise ValueError('truncated trace record')
                record=dict(zip(NAMES,RECORD.unpack(data)));count+=1
                for name in NAMES[8:16]+('thread_cpu_ns',):
                    if record[name]==ABSENT:record[name]=None
                record['boundary']=index['boundaries'].get(str(record['boundary_id']))
                if record['boundary'] is None:raise ValueError('unknown boundary identifier')
                yield record
        if sha.hexdigest()!=chunk['sha256'] or count!=chunk['events'] or size!=chunk['bytes']:
            raise ValueError('chunk identity/count mismatch')

def inspect(directory,export=None,integrity_only=False):
    import sqlite3
    import tempfile
    directory=Path(directory)
    if 'sealed-reserve' in directory.resolve().parts and not integrity_only:raise ValueError('RESERVE_ACCESS_DENIED')
    if integrity_only and export:raise ValueError('INTEGRITY_AUDIT_CANNOT_EXPORT')
    index=json.loads((directory/'trace-index.json').read_text())
    # Failed finalization can leave a deliberately partial index (for example,
    # only availability and failure_reasons). Surface that as an incomplete
    # audit instead of raising KeyError or inventing zero event counts.
    missing=[name for name in ('attempted_events','written_events','complete','boundaries','chunks')
             if name not in index]
    malformed=[]
    if missing:malformed.append('trace index missing fields: '+','.join(missing))
    if 'complete' in index and type(index['complete']) is not bool:
        malformed.append('trace index complete flag is not boolean')
    if 'boundaries' in index and not isinstance(index['boundaries'],dict):
        malformed.append('trace index boundaries is not an object')
    if 'chunks' in index and not isinstance(index['chunks'],list):
        malformed.append('trace index chunks is not an array')
    for name in ('attempted_events','written_events'):
        if name in index and (type(index[name]) is not int or index[name]<0 or index[name]>250_000_000):
            malformed.append('trace index '+name+' is outside bounded audit capacity')
    if malformed:
        return {'schema_version':3,'complete':False,'errors':malformed,'events':None,
                'unfinished_spans':None,'identity_coverage':{'contract':IDENTITY_CONTRACT,
                'complete':False,'errors':['TRACE_INDEX_INCOMPLETE_OR_INVALID']}}
    expected=index['attempted_events']
    seen=bytearray((expected+7)//8);seen_count=0;counts={};duration_sums={};errors=[]
    output=Path(export).open('x') if export else None
    # Disk-backed span joins keep complete 16 GiB traces from exhausting audit RAM.
    with tempfile.TemporaryDirectory(prefix='granular-integrity-') as tmp:
        db=sqlite3.connect(str(Path(tmp)/'spans.sqlite'))
        db.executescript('PRAGMA journal_mode=OFF; PRAGMA synchronous=OFF; PRAGMA cache_size=-16384; CREATE TABLE spans(id TEXT PRIMARY KEY,parent TEXT,bid TEXT,start INTEGER,end INTEGER,endbid TEXT);')
        identity_audit=IdentityAudit(db)
        try:
            for event in events(directory,index):
                identity_audit.consume(event)
                seq=event['sequence']
                if seq>=expected:errors.append('sequence outside expected range')
                elif seen[seq//8] & (1<<(seq%8)):errors.append('duplicate sequence')
                else:seen[seq//8]|=1<<(seq%8);seen_count+=1
                name=event['boundary'];counts[name]=counts.get(name,0)+1
                ident=str(event['span_id']);bid=str(event['boundary_id'])
                if event['kind']==1:
                    old=db.execute('SELECT start FROM spans WHERE id=?',(ident,)).fetchone()
                    if old and old[0] is not None:errors.append('duplicate span begin')
                    db.execute('INSERT INTO spans(id,parent,bid,start) VALUES(?,?,?,?) ON CONFLICT(id) DO UPDATE SET parent=excluded.parent,bid=excluded.bid,start=excluded.start',(ident,str(event['parent_span_id']),bid,event['offset_ns']))
                elif event['kind']==2:
                    old=db.execute('SELECT end FROM spans WHERE id=?',(ident,)).fetchone()
                    if old and old[0] is not None:errors.append('duplicate span end')
                    db.execute('INSERT INTO spans(id,end,endbid) VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET end=excluded.end,endbid=excluded.endbid',(ident,event['offset_ns'],bid))
                    if not integrity_only:duration_sums[name]=duration_sums.get(name,0)+event['duration_ns']
                if output:output.write(json.dumps(event,separators=(',',':'))+'\n')
            if db.execute('SELECT count(*) FROM spans WHERE start IS NULL OR end<start OR (endbid IS NOT NULL AND bid != endbid)').fetchone()[0]:errors.append('invalid span interval/boundary')
            missing_ends=db.execute('SELECT count(*) FROM spans WHERE end IS NULL').fetchone()[0]
            if db.execute("SELECT count(*) FROM spans s LEFT JOIN spans p ON s.parent=p.id WHERE s.parent!='0' AND p.id IS NULL").fetchone()[0]:errors.append('missing parent span')
            if seen_count!=expected:errors.append('sequence gap')
            if seen_count!=index['written_events']:errors.append('event count mismatch')
            if index['complete'] and missing_ends:errors.append('complete trace has unfinished spans')
            identities=identity_audit.finish(integrity_only)
            if not identities['complete']:errors.append('parquet identity coverage invalid')
            result={'schema_version':3,'complete':index['complete'] and not errors,'errors':sorted(set(errors)), 'events':seen_count,'unfinished_spans':missing_ends,
                    'identity_coverage':identities}
            if not integrity_only:result.update(boundary_event_counts=counts,inclusive_overlapping_duration_sums_ns=duration_sums,warning='These nested task/partition sums are not additive query wall time.')
            return result
        finally:
            db.close()
            if output:output.close()

def main():
    p=argparse.ArgumentParser();p.add_argument('directory',type=Path);p.add_argument('--export',type=Path);a=p.parse_args()
    r=inspect(a.directory,a.export);print(json.dumps(r,indent=2));raise SystemExit(0 if r['complete'] else 1)
if __name__=='__main__':main()
