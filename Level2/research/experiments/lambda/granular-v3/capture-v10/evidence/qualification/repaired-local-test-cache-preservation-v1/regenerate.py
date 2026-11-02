"""Bounded-memory local reproduction and verification of the preserved tar.gz stream."""
from __future__ import annotations
import base64, hashlib, json, os, queue, tarfile, threading, time, types
from pathlib import Path

CHUNK = 1024 * 1024
QUEUE_SLOTS = 8

class StreamFailure(RuntimeError): pass

class QueueSink:
    def __init__(self, q, cancel): self.q, self.cancel, self.n, self.h = q, cancel, 0, hashlib.sha256()
    def write(self, data):
        view = memoryview(data)
        for pos in range(0, len(view), CHUNK):
            if self.cancel.is_set(): raise StreamFailure('consumer cancelled')
            block = bytes(view[pos:pos+CHUNK])
            while True:
                if self.cancel.is_set(): raise StreamFailure('consumer cancelled')
                try: self.q.put(block, timeout=.1); break
                except queue.Full: continue
            self.n += len(block); self.h.update(block)
        return len(data)
    def tell(self): return self.n
    def flush(self): pass

class QueueSource:
    def __init__(self, q, cancel, producer_state): self.q=q; self.cancel=cancel; self.state=producer_state; self.buf=bytearray(); self.n=0; self.h=hashlib.sha256()
    def read(self, size=-1):
        if size < 0: raise ValueError('unbounded read refused')
        while len(self.buf) < size:
            if self.cancel.is_set() and self.state.get('done'): break
            try: item=self.q.get(timeout=.1)
            except queue.Empty:
                if self.state.get('done'): break
                continue
            if item is _END: break
            self.buf.extend(item)
        take=min(size,len(self.buf)); out=bytes(self.buf[:take]); del self.buf[:take]
        self.n+=len(out); self.h.update(out); return out

_END=object()

def gzip_mtime(header_json):
    obj=json.loads(Path(header_json).read_text())
    raw=bytes.fromhex(obj['header_hex']) if 'header_hex' in obj else base64.b64decode(obj['header_base64'], validate=True)
    if len(raw)<10 or raw[:3] != b'\x1f\x8b\x08': raise ValueError('invalid saved gzip header')
    if obj.get('sha256') and hashlib.sha256(raw).hexdigest()!=obj['sha256']: raise ValueError('saved header hash mismatch')
    return int.from_bytes(raw[4:8], 'little')

def regenerate_and_verify(*, root, intent_path, completion_path, header_path, report_path=None):
    root=Path(root).resolve(); intent=json.loads(Path(intent_path).read_text()); completion=json.loads(Path(completion_path).read_text())
    raw_source=intent.get('source', intent)
    source_meta=raw_source if isinstance(raw_source, dict) else intent
    rows=source_meta.get('files', intent.get('files'))
    source_path=source_meta.get('path', source_meta.get('source', raw_source if isinstance(raw_source, str) else intent.get('source_path', '')))
    target=Path(source_path);
    if not target.is_absolute(): target=root/target
    expected={r['path']:r for r in rows}
    def inventory():
        st=target.stat(); paths=list(target.rglob('*'))
        if (st.st_dev,st.st_ino)!=(source_meta.get('dev',intent.get('dev')),source_meta.get('inode',intent.get('inode'))) or any(p.is_symlink() for p in paths): raise StreamFailure('source identity changed')
        files={str(p.relative_to(target)) for p in paths if p.is_file()}
        if files != set(expected): raise StreamFailure('source path set changed')
        for row in expected.values():
            p=target/row['path']; h=hashlib.sha256()
            with p.open('rb') as f:
                for b in iter(lambda:f.read(CHUNK),b''): h.update(b)
            ps=p.stat()
            if ps.st_size != row['bytes'] or h.hexdigest()!=row['sha256']: raise StreamFailure('source member changed: '+row['path'])
            for key,actual in (('mode',ps.st_mode & 0o7777),('mtime_ns',ps.st_mtime_ns),('uid',ps.st_uid),('gid',ps.st_gid),('dev',ps.st_dev),('inode',ps.st_ino),('nlink',ps.st_nlink)):
                if key in row and row[key] != actual: raise StreamFailure('source metadata changed: '+row['path']+':'+key)
    inventory()
    q=queue.Queue(maxsize=QUEUE_SLOTS); cancel=threading.Event(); state={}; sink=QueueSink(q,cancel); mt=gzip_mtime(header_path)
    def produce():
        try:
            # Give tarfile an isolated time namespace; restore before adding members.
            orig=tarfile.time; tarfile.time=types.SimpleNamespace(time=lambda:mt)
            try: tf=tarfile.open(fileobj=sink,mode='w|gz',compresslevel=6,format=tarfile.PAX_FORMAT)
            finally: tarfile.time=orig
            with tf:
                for row in rows: tf.add(target/row['path'],arcname=row['path'],recursive=False)
            state['ok']=True
        except BaseException as e: state['error']=e; cancel.set()
        finally:
            state['done']=True
            while True:
                try: q.put(_END,timeout=.1); break
                except queue.Full:
                    if cancel.is_set():
                        try: q.get_nowait()
                        except queue.Empty: pass
    thread=threading.Thread(target=produce,name='archive-regenerator',daemon=True); thread.start()
    source_reader=QueueSource(q,cancel,state); seen={}
    try:
        with tarfile.open(fileobj=source_reader,mode='r|gz') as tf:
            for member in tf:
                if member.name not in expected or member.name in seen: raise StreamFailure('unexpected or duplicate tar member')
                row=expected[member.name]
                if member.islnk():
                    if member.linkname not in seen or seen[member.linkname]!=(row['bytes'],row['sha256']): raise StreamFailure('hardlink target mismatch')
                    if row.get('hardlink_to') not in (None,member.linkname): raise StreamFailure('hardlink topology differs from intent')
                else:
                    if row.get('hardlink_to') not in (None,member.name): raise StreamFailure('expected hardlink member')
                    if not member.isfile() or member.size!=row['bytes']: raise StreamFailure('member type/size mismatch')
                    h=hashlib.sha256(); n=0
                    with tf.extractfile(member) as f:
                        for b in iter(lambda:f.read(CHUNK),b''): n+=len(b); h.update(b)
                    if (n,h.hexdigest())!=(row['bytes'],row['sha256']): raise StreamFailure('member bytes/hash mismatch')
                seen[member.name]=(row['bytes'],row['sha256'])
        while source_reader.read(CHUNK): pass
    except BaseException:
        cancel.set(); raise
    finally:
        thread.join(timeout=5)
        if thread.is_alive(): cancel.set(); raise StreamFailure('producer did not stop within bounded join')
    if state.get('error'): raise state['error']
    if not state.get('ok') or set(seen)!=set(expected): raise StreamFailure('producer/member coverage incomplete')
    inventory()
    if sink.n!=completion['bytes'] or sink.h.hexdigest()!=completion['sha256'] or source_reader.n!=sink.n or source_reader.h.hexdigest()!=sink.h.hexdigest(): raise StreamFailure('compressed archive differs from pinned completion')
    result={'status':'LOCAL_REGENERATION_MATCHED_PINNED_COMPRESSED_ARCHIVE','bytes':sink.n,'sha256':sink.h.hexdigest(),'files':len(seen),'queue_bytes_max':QUEUE_SLOTS*CHUNK,'header_mtime':mt,'spooled_archive':False}
    if report_path: Path(report_path).write_text(json.dumps(result,indent=2)+'\n')
    return result
