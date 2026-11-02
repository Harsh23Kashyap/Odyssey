import base64, hashlib, json, queue, tempfile, threading, unittest
from pathlib import Path
import tarfile, types
from regenerate import QueueSink, QueueSource, gzip_mtime, _END, regenerate_and_verify, StreamFailure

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

    def test_end_to_end_real_tar_hardlink_hash_and_post_inventory(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); target=root/'target'; target.mkdir(); (target/'a').write_bytes(b'qualification payload')
            (target/'b').hardlink_to(target/'a')
            payload=(target/'a').read_bytes(); digest=hashlib.sha256(payload).hexdigest()
            st=target.stat(); rows=[{'path':name,'bytes':len(payload),'sha256':digest} for name in ('a','b')]
            intent={'source':{'source':str(target),'dev':st.st_dev,'inode':st.st_ino,'files':rows}}
            ip=root/'intent.json'; ip.write_text(json.dumps(intent))
            completion_path=root/'completion.json'; header_path=root/'header.json'
            timestamp=1793647388; header=b'\x1f\x8b\x08\x08'+timestamp.to_bytes(4,'little')+b'\x02\xff'
            header_path.write_text(json.dumps({'header_base64':base64.b64encode(header).decode(),'sha256':hashlib.sha256(header).hexdigest()}))
            class Sink:
                def __init__(self): self.data=bytearray()
                def write(self,b): self.data.extend(b); return len(b)
                def tell(self): return len(self.data)
                def flush(self): pass
            out=Sink(); orig=tarfile.time; tarfile.time=types.SimpleNamespace(time=lambda:timestamp)
            try: tf=tarfile.open(fileobj=out,mode='w|gz',compresslevel=6,format=tarfile.PAX_FORMAT)
            finally: tarfile.time=orig
            with tf:
                tf.add(target/'a',arcname='a',recursive=False); tf.add(target/'b',arcname='b',recursive=False)
            completion_path.write_text(json.dumps({'bytes':len(out.data),'sha256':hashlib.sha256(out.data).hexdigest()}))
            report=regenerate_and_verify(root=root,intent_path=ip,completion_path=completion_path,header_path=header_path)
            self.assertEqual(report['status'],'LOCAL_REGENERATION_MATCHED_PINNED_COMPRESSED_ARCHIVE')
            self.assertEqual(report['bytes'],len(out.data)); self.assertEqual(report['sha256'],hashlib.sha256(out.data).hexdigest())

    def test_fresh_inventory_schema_string_source_metadata_and_hardlink_group(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); target=root/"target"; target.mkdir()
            a=target/"a"; a.write_bytes(b"fresh schema payload"); b=target/"b"; b.hardlink_to(a)
            rows=[]; first={}
            for p in sorted(target.iterdir()):
                st=p.stat(); key=(st.st_dev,st.st_ino); link=first.get(key); first.setdefault(key,p.name)
                rows.append({"path":p.name,"bytes":st.st_size,"sha256":hashlib.sha256(p.read_bytes()).hexdigest(),"mode":st.st_mode & 0o7777,"mtime_ns":st.st_mtime_ns,"uid":st.st_uid,"gid":st.st_gid,"dev":st.st_dev,"inode":st.st_ino,"nlink":st.st_nlink,"hardlink_to":link})
            st=target.stat(); intent={"source":str(target),"dev":st.st_dev,"inode":st.st_ino,"files":rows,"source_bytes":sum(x["bytes"] for x in rows),"source_freeze":"fixture"}
            ip=root/"intent.json"; ip.write_text(json.dumps(intent)); cp=root/"completion.json"; hp=root/"header.json"
            timestamp=1793647388; hdr=b"\x1f\x8b\x08\x08"+timestamp.to_bytes(4,"little")+b"\x02\xff"
            hp.write_text(json.dumps({"header_hex":hdr.hex(),"sha256":hashlib.sha256(hdr).hexdigest()}))
            class Sink:
                def __init__(self): self.data=bytearray()
                def write(self,x): self.data.extend(x); return len(x)
                def tell(self): return len(self.data)
                def flush(self): pass
            out=Sink(); original=tarfile.time; tarfile.time=types.SimpleNamespace(time=lambda:timestamp)
            try: tf=tarfile.open(fileobj=out,mode="w|gz",compresslevel=6,format=tarfile.PAX_FORMAT)
            finally: tarfile.time=original
            with tf:
                for row in rows: tf.add(target/row["path"],arcname=row["path"],recursive=False)
            cp.write_text(json.dumps({"bytes":len(out.data),"sha256":hashlib.sha256(out.data).hexdigest()}))
            result=regenerate_and_verify(root=root,intent_path=ip,completion_path=cp,header_path=hp)
            self.assertEqual(result["status"],"LOCAL_REGENERATION_MATCHED_PINNED_COMPRESSED_ARCHIVE")
            self.assertEqual(result["files"],2)
            self.assertEqual(result["sha256"],hashlib.sha256(out.data).hexdigest())

    def test_end_to_end_rejects_source_change(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); target=root/'target'; target.mkdir(); p=target/'a'; p.write_bytes(b'before')
            st=target.stat(); row={'path':'a','bytes':6,'sha256':hashlib.sha256(b'before').hexdigest()}
            ip=root/'intent.json'; ip.write_text(json.dumps({'source':{'source':str(target),'dev':st.st_dev,'inode':st.st_ino,'files':[row]}}))
            cp=root/'completion.json'; cp.write_text(json.dumps({'bytes':1,'sha256':'0'*64}))
            hp=root/'header.json'; hp.write_text(json.dumps({'header_base64':base64.b64encode(b'\x1f\x8b\x08\x08'+(1).to_bytes(4,'little')+b'\x02\xff').decode()}))
            p.write_bytes(b'after!')
            with self.assertRaisesRegex(StreamFailure,'source member changed'):
                regenerate_and_verify(root=root,intent_path=ip,completion_path=cp,header_path=hp)

if __name__=='__main__': unittest.main(verbosity=2)
