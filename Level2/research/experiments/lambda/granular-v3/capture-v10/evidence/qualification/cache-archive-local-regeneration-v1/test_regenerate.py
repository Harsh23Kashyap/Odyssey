import base64, hashlib, json, queue, tempfile, threading, unittest
from pathlib import Path
from regenerate import QueueSink, QueueSource, gzip_mtime, _END

class LocalRegenerationTests(unittest.TestCase):
    def test_bounded_queue_transfers_exact_bytes_and_hash(self):
        q=queue.Queue(maxsize=8); cancel=threading.Event(); state={}
        sink=QueueSink(q,cancel); data=(b'fixture-data'*200000)
        sink.write(data); q.put(_END); state['done']=True
        src=QueueSource(q,cancel,state); out=bytearray()
        while True:
            b=src.read(1024*1024)
            if not b: break
            out.extend(b)
        self.assertEqual(bytes(out),data)
        self.assertEqual(src.h.hexdigest(),hashlib.sha256(data).hexdigest())
        self.assertEqual(sink.h.hexdigest(),src.h.hexdigest())

    def test_saved_gzip_header_timestamp_and_digest_are_checked(self):
        raw=b'\x1f\x8b\x08\x08'+(1700000000).to_bytes(4,'little')+b'\x02\xff'
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'header.json'
            p.write_text(json.dumps({'header_base64':base64.b64encode(raw).decode(),'sha256':hashlib.sha256(raw).hexdigest()}))
            self.assertEqual(gzip_mtime(p),1700000000)
            p.write_text(json.dumps({'header_base64':base64.b64encode(raw).decode(),'sha256':'bad'}))
            with self.assertRaisesRegex(ValueError,'hash mismatch'): gzip_mtime(p)

if __name__=='__main__': unittest.main(verbosity=2)
