"""Add explicit Parquet reader/page/batch identities without changing decode decisions."""
from pathlib import Path
import hashlib
import json
import shutil

ROOT = Path(__file__).resolve().parents[1]
FILES = [
    'crates/granular-trace/src/lib.rs',
    'vendor/parquet-56.2.1/src/column/page.rs',
    'vendor/parquet-56.2.1/src/column/reader.rs',
    'vendor/parquet-56.2.1/src/file/serialized_reader.rs',
    'vendor/parquet-56.2.1/src/arrow/arrow_reader/mod.rs',
]
snapshot = ROOT / 'evidence/source/revisions/parquet-identity-before'
snapshot.mkdir(parents=True, exist_ok=False)
before = {}
for name in FILES:
    path = ROOT / name
    destination = snapshot / name
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(path, destination)
    before[name] = hashlib.sha256(path.read_bytes()).hexdigest()

def change(name, old, new, count=1):
    path = ROOT / name
    source = path.read_text()
    assert source.count(old) == count, (name, source.count(old), old[:100])
    path.write_text(source.replace(old, new))

r = 'crates/granular-trace/src/lib.rs'
change(r, '    pub fn ids(&self)->Ids {self.ids}', '''    /// Allocate a unique identity within this invocation without retaining a map.
    pub fn allocate_identity(&self)->u64 {self.shared.span.fetch_add(1,Ordering::Relaxed)}
    /// Replace scope IDs explicitly, including clearing non-applicable finer scopes.
    pub fn with_exact_ids(&self,ids:Ids)->Self {Self{shared:self.shared.clone(),ids,parent:self.parent}}
    pub fn ids(&self)->Ids {self.ids}''')

p = 'vendor/parquet-56.2.1/src/'
change(p+'column/page.rs', '    fn get_next_page(&mut self) -> Result<Option<Page>>;', '''    fn get_next_page(&mut self) -> Result<Option<Page>>;

    /// Campaign-local identity of the column and last returned page. Other reader
    /// implementations remain unsupported rather than receiving invented IDs.
    fn granular_column_context(&self) -> Option<granular_trace::TraceContext> { None }
    fn granular_last_page_context(&self) -> Option<granular_trace::TraceContext> { None }''')

s = p+'file/serialized_reader.rs'
change(s, '    granular_context: Option<granular_trace::TraceContext>,', '''    granular_context: Option<granular_trace::TraceContext>,
    granular_reader_id: Option<u64>,
    granular_page_ordinal: u64,
    granular_last_page: Option<granular_trace::TraceContext>,
    granular_peek_header_offset: Option<u64>,''')
change(s, '        let decompressor = granular_trace::measure("parquet.codec.create", || create_codec(meta.compression(), props.codec_options()))?;\n', '')
change(s, '        let (start, len) = meta.byte_range();', '''        let granular_reader_id = granular_context.as_ref().map(|context| {
            let id = context.allocate_identity();
            context.counter("parquet.column.reader", id, 0);
            id
        });
        let decompressor = {
            let _entered = granular_context.as_ref().map(|context| context.enter());
            granular_trace::measure("parquet.codec.create", || create_codec(meta.compression(), props.codec_options()))?
        };
        let (start, len) = meta.byte_range();''')
change(s, '            granular_context,\n', '''            granular_context,
            granular_reader_id,
            granular_page_ordinal: 0,
            granular_last_page: None,
            granular_peek_header_offset: None,
''')
old='''        let page_index = match &self.state { SerializedPageReaderState::Values {page_index,..} | SerializedPageReaderState::Pages {page_index,..} => *page_index as u64 };
        let context = granular_trace::current().or_else(||self.granular_context.clone()).map(|context| {
            let ids = self.granular_context.as_ref().map(|c|c.ids()).unwrap_or_default();
            context.with_ids(ids).with_ids(granular_trace::Ids {page:Some(page_index),..Default::default()})
        });'''
new='''        self.granular_last_page = None;
        let context = self.granular_context.as_ref().map(|saved| {
            let current = granular_trace::current().filter(|c| c.invocation_id() == saved.invocation_id()).unwrap_or_else(|| saved.clone());
            let mut ids = current.ids();
            ids.file = saved.ids().file;
            ids.row_group = saved.ids().row_group;
            ids.column = saved.ids().column;
            ids.page = None;
            current.with_exact_ids(ids)
        });'''
change(s, old, new)
start=(ROOT/s).read_text().index('    fn get_next_page(&mut self)')
end=(ROOT/s).read_text().index('    fn peek_next_page(&mut self)',start)
source=(ROOT/s).read_text(); region=source[start:end]
region=region.replace('''                    let mut read = self.reader.get_read(*offset)?;
                    let header =''','''                    let header_offset = if next_page_header.is_some() { self.granular_peek_header_offset.take() } else { Some(*offset) };
                    let mut read = self.reader.get_read(*offset)?;
                    let header =''',1)
region=region.replace('''                    let data_len = header.compressed_page_size as usize;
                    *offset += data_len as u64;''','''                    let payload_offset = *offset;
                    let page_context = granular_page_identity(self.granular_context.as_ref(), self.granular_reader_id,
                        &mut self.granular_page_ordinal, *page_index as u64, &header, header_offset, payload_offset);
                    self.granular_last_page = page_context.clone();
                    let _page_entered = page_context.as_ref().map(|c|c.enter());
                    let data_len = header.compressed_page_size as usize;
                    *offset += data_len as u64;''',1)
region=region.replace('''                    let bytes = buffer.slice(offset..);
                    let bytes =''','''                    let page_context = granular_page_identity(self.granular_context.as_ref(), self.granular_reader_id,
                        &mut self.granular_page_ordinal, *page_index as u64, &header, Some(front.offset as u64), front.offset as u64 + offset as u64);
                    self.granular_last_page = page_context.clone();
                    let _page_entered = page_context.as_ref().map(|c|c.enter());
                    let bytes = buffer.slice(offset..);
                    let bytes =''',1)
source=source[:start]+region+source[end:]
(ROOT/s).write_text(source)
change(s, 'impl<R: ChunkReader> PageReader for SerializedPageReader<R> {', '''fn granular_page_identity(
    saved: Option<&granular_trace::TraceContext>, reader_id: Option<u64>, ordinal: &mut u64,
    native_index: u64, header: &PageHeader, header_offset: Option<u64>, payload_offset: u64,
) -> Option<granular_trace::TraceContext> {
    let saved = saved?;
    let current = granular_trace::current().filter(|c| c.invocation_id() == saved.invocation_id()).unwrap_or_else(|| saved.clone());
    let mut ids = current.ids();
    ids.file = saved.ids().file;
    ids.row_group = saved.ids().row_group;
    ids.column = saved.ids().column;
    ids.page = Some(current.allocate_identity());
    let context = current.with_exact_ids(ids);
    context.counter("parquet.page.reader_ordinal", reader_id.unwrap_or(u64::MAX), *ordinal);
    context.counter("parquet.page.native_type", native_index, header.type_.0 as u64);
    context.counter("parquet.page.offsets", header_offset.unwrap_or(u64::MAX), payload_offset);
    context.counter("parquet.page.sizes", header.compressed_page_size as u64, header.uncompressed_page_size as u64);
    *ordinal += 1;
    Some(context)
}

impl<R: ChunkReader> PageReader for SerializedPageReader<R> {
    fn granular_column_context(&self) -> Option<granular_trace::TraceContext> { self.granular_context.clone() }
    fn granular_last_page_context(&self) -> Option<granular_trace::TraceContext> { self.granular_last_page.clone() }''')
# Remember a header start if the normal peek path parses it before get_next_page.
source=(ROOT/s).read_text();start=source.index('    fn peek_next_page(&mut self)');end=source.index('    fn skip_next_page(&mut self)',start)
region=source[start:end]
old='''                        verify_page_header_len(header_len, *remaining_bytes)?;
                        *offset += header_len as u64;'''
assert region.count(old)==1
region=region.replace(old,'''                        verify_page_header_len(header_len, *remaining_bytes)?;
                        self.granular_peek_header_offset = Some(*offset);
                        *offset += header_len as u64;''')
(ROOT/s).write_text(source[:start]+region+source[end:])

c=p+'column/reader.rs'
change(c, '    values_decoder: V,\n}', '''    values_decoder: V,
    granular_context: Option<granular_trace::TraceContext>,
}''')
change(c, '            has_record_delimiter: false,', '''            has_record_delimiter: false,
            granular_context,
''')
change(c, '    ) -> Self {\n        Self {\n            descr,', '''    ) -> Self {
        let granular_context = page_reader.granular_column_context().or_else(|| {
            granular_trace::current().map(|context| {
                let mut ids = context.ids();
                ids.column = Some(granular_trace::boundary_id(&descr.path().string()));
                ids.page = None;
                context.with_exact_ids(ids)
            })
        });
        Self {
            descr,''')
change(c, '        granular_trace::measure("parquet.column.read_records", || {', '''        let context = self.granular_scope(false);
        let _entered = context.as_ref().map(|c|c.enter());
        granular_trace::measure("parquet.column.read_records", || {''')
change(c, '        granular_trace::measure("parquet.column.skip_records", || {', '''        let context = self.granular_scope(false);
        let _entered = context.as_ref().map(|c|c.enter());
        granular_trace::measure("parquet.column.skip_records", || {''')
change(c, '        while total_records_read < max_records && self.has_next()? {', '''        while total_records_read < max_records && self.has_next()? {
            let context = self.granular_scope(true);
            let _entered = context.as_ref().map(|c|c.enter());''')
change(c, '    /// Read the next page as a dictionary page.', '''    fn granular_scope(&self, page: bool) -> Option<granular_trace::TraceContext> {
        let saved = if page { self.page_reader.granular_last_page_context() } else { self.granular_context.clone() }?;
        let current = granular_trace::current().filter(|c|c.invocation_id()==saved.invocation_id()).unwrap_or_else(||saved.clone());
        let mut ids=current.ids();
        ids.file=saved.ids().file;
        ids.row_group=saved.ids().row_group;
        ids.column=saved.ids().column;
        ids.page=if page {saved.ids().page} else {None};
        Some(current.with_exact_ids(ids))
    }

    /// Read the next page as a dictionary page.''')

b=p+'arrow/arrow_reader/mod.rs'
change(b, '    granular_context: Option<granular_trace::TraceContext>,', '''    granular_context: Option<granular_trace::TraceContext>,
    granular_reader_id: Option<u64>,
    granular_batch_ordinal: u64,''')
change(b, '            granular_context: granular_trace::current(),', '''            granular_context: granular_trace::current(),
            granular_reader_id: granular_trace::current().map(|c|c.allocate_identity()),
            granular_batch_ordinal: 0,''',count=2)
change(b, '''        let context = self.granular_context.as_ref().map(|saved| granular_trace::current().unwrap_or_else(|| saved.clone()).with_ids(saved.ids()));
        let _entered = context.as_ref().map(|c|c.enter());
        granular_trace::measure("parquet.batch.decode_to_arrow", || {''', '''        let context = self.granular_context.as_ref().map(|saved| {
            let current = granular_trace::current().filter(|c|c.invocation_id()==saved.invocation_id()).unwrap_or_else(||saved.clone());
            let mut ids=current.ids();
            ids.file=saved.ids().file;
            ids.row_group=saved.ids().row_group;
            ids.column=None;
            ids.page=None;
            ids.batch=Some(current.allocate_identity());
            current.with_exact_ids(ids)
        });
        let _entered = context.as_ref().map(|c|c.enter());
        let mut timing = granular_trace::span("parquet.batch.decode_to_arrow");
        if let Some(context)=&context {context.counter("parquet.batch.reader_ordinal", self.granular_reader_id.unwrap_or(u64::MAX), self.granular_batch_ordinal);}
        self.granular_batch_ordinal += 1;
        let result: Result<Option<RecordBatch>> = (|| {''')
source=(ROOT/b).read_text();start=source.index('    fn next_inner(&mut self)');end=source.index('\nimpl RecordBatchReader',start)
region=source[start:end]
old='''        })
    }
}'''
assert region.count(old)==1
region=region.replace(old,'''        })();
        if let Some(timing)=timing.as_mut() {
            match &result {
                Ok(Some(batch))=>{timing.outcome(granular_trace::Outcome::Batch);timing.values(batch.num_rows() as u64,batch.get_array_memory_size() as u64);},
                Ok(None)=>timing.outcome(granular_trace::Outcome::Eof),
                Err(_)=>timing.error(),
            }
        }
        result
    }
}''')
(ROOT/b).write_text(source[:start]+region+source[end:])

after = {name: hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in FILES}
(snapshot/'manifest.json').write_text(json.dumps({'reason':'Correct missing/ambiguous Parquet page, column and batch relations before deployment','before_sha256':before,'after_sha256':after},indent=2)+'\n')
print(json.dumps({'snapshot':str(snapshot),'changed_files':FILES,'before_sha256':before,'after_sha256':after},indent=2))
