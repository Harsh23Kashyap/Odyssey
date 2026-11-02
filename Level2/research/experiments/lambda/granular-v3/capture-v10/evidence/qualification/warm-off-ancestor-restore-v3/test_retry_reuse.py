import hashlib, importlib.util, io, json, tempfile, threading, unittest
from pathlib import Path
from unittest.mock import patch
from botocore.exceptions import ConnectionClosedError

HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location("v3_ranges", HERE/"ranges.py")
ranges=importlib.util.module_from_spec(spec); spec.loader.exec_module(ranges)

class MockClient:
    def __init__(self,data,fail=0,always=False):
        self.data=data; self.fail=fail; self.always=always; self.calls=[]; self.bodies=[]; self.lock=threading.Lock(); self.heads=0
    def head_object(self,**kw):
        self.heads+=1
        return {"ContentLength":len(self.data),"ETag":"\"fixed\"","VersionId":None,"Metadata":{"sha256":hashlib.sha256(self.data).hexdigest()},"ResponseMetadata":{"HTTPStatusCode":200,"RequestId":f"head{self.heads}","RetryAttempts":0}}
    def get_object(self,**kw):
        with self.lock:
            self.calls.append(dict(kw)); n=sum(1 for c in self.calls if c["Range"]==kw["Range"])
        start,end=map(int,kw["Range"][6:].split("-"))
        if start==0 and (self.always or n<=self.fail): raise ConnectionClosedError(endpoint_url="https://mock.invalid")
        body=io.BytesIO(self.data[start:end+1]); self.bodies.append(body)
        return {"Body":body,"ContentLength":end-start+1,"ContentRange":f"bytes {start}-{end}/{len(self.data)}","ETag":"\"fixed\"","VersionId":None,"ResponseMetadata":{"HTTPStatusCode":206,"RequestId":f"range-{start}-{n}","RetryAttempts":0}}

def setup(data,client,root,prior=None):
    expected={"path":"pinned","bytes":len(data),"sha256":hashlib.sha256(data).hexdigest()}
    head=ranges.head_identity(client.head_object(),expected); client.heads=0
    with patch.object(ranges,"RANGE",8),patch.object(ranges,"READ",3):
        proof=ranges.verify(client,{"Bucket":"mock","Key":"immutable"},expected,root/"new",lambda:64*1024**3,[len(data) if prior else 0,0],head,prior_dir=prior)
    return proof

class RetryReuse(unittest.TestCase):
    def test_transient_preheader_connection_retried_explicitly(self):
        data=b"0123456789abcdefghijklmnopqrstuvwxyz"
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); c=MockClient(data,fail=1); proof=setup(data,c,root)
            self.assertEqual((root/"new/fresh-object.tar.gz").read_bytes(),data)
            self.assertEqual(sum(x["Range"]=="bytes=0-7" for x in c.calls),2)
            self.assertEqual(len(c.calls),6); self.assertEqual(proof["status"],"RANGED_ASSEMBLY_FULL_OBJECT_SHA_VERIFIED_NOT_SINGLE_GET")
            self.assertTrue(all(x["IfMatch"]==chr(34)+"fixed"+chr(34) for x in c.calls)); self.assertEqual(c.heads,2)
            f=json.loads((root/"new/range-0000-attempt-1-failure.json").read_text())
            self.assertTrue(f["retryable"]); self.assertEqual(f["completed_prefix_bytes"],0)
            self.assertEqual(f["prefix_sha256"],hashlib.sha256(b"").hexdigest())
            self.assertTrue(all(b.closed for b in c.bodies))
    def test_three_transport_attempts_exhaust_without_proof(self):
        data=b"abcdefgh"
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); c=MockClient(data,always=True)
            with self.assertRaises(Exception): setup(data,c,root)
            self.assertEqual(len(c.calls),3); self.assertFalse((root/"new/range-proof.json").exists())
            for a in range(1,4):
                f=json.loads((root/f"new/range-0000-attempt-{a}-failure.json").read_text()); self.assertTrue(f["retryable"])
    def write_prior(self,root,data,corrupt=False):
        prior=root/"prior"; prior.mkdir(); old=bytearray(data)
        if corrupt: old[0]^=1
        (prior/"fresh-object.tar.gz").write_bytes(old); (prior/"fresh-object.tar.gz").chmod(0o600)
        row={"index":0,"start":0,"end":7,"bytes":8,"sha256":hashlib.sha256(data[:8]).hexdigest(),"etag":"\"fixed\"","version_id":None,"http_status":206,"content_range":f"bytes 0-7/{len(data)}","request_id":"prior-range"}
        (prior/"range-0000-finished.json").write_text(json.dumps(row))
        return prior,bytes(old)
    def test_verified_finished_prior_range_reused_and_old_file_preserved(self):
        data=b"0123456789abcdefghijklmnopqrstuvwxyz"
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); prior,old=self.write_prior(root,data); c=MockClient(data); proof=setup(data,c,root,prior)
            self.assertEqual((root/"new/fresh-object.tar.gz").read_bytes(),data); self.assertEqual((prior/"fresh-object.tar.gz").read_bytes(),old)
            self.assertEqual(proof["verified_prior_ranges"],[0]); self.assertEqual(len(c.calls),4)
            self.assertTrue((root/"new/range-0000-reused.json").exists())
    def test_prior_spool_with_broad_mode_is_rejected(self):
        data=b"0123456789abcdefghijklmnopqrstuvwxyz"
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); prior,old=self.write_prior(root,data); (prior/"fresh-object.tar.gz").chmod(0o644); c=MockClient(data)
            with self.assertRaises(Exception): setup(data,c,root,prior)
            self.assertEqual(c.calls,[]); self.assertEqual((prior/"fresh-object.tar.gz").read_bytes(),old)

    def test_unverified_prior_prefix_not_reused(self):
        data=b"0123456789abcdefghijklmnopqrstuvwxyz"
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); prior,old=self.write_prior(root,data,corrupt=True); c=MockClient(data); proof=setup(data,c,root,prior)
            self.assertEqual((root/"new/fresh-object.tar.gz").read_bytes(),data); self.assertEqual((prior/"fresh-object.tar.gz").read_bytes(),old)
            self.assertEqual(proof["verified_prior_ranges"],[]); self.assertEqual(len(c.calls),5)
            self.assertFalse((root/"new/range-0000-reused.json").exists())

if __name__=="__main__": unittest.main()
