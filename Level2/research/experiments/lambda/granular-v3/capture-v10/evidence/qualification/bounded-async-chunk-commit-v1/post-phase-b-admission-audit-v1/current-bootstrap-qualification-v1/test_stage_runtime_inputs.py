import hashlib
import io
import json
import pathlib
import tarfile
import tempfile
import unittest
import sys

HERE=pathlib.Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import stage_runtime_inputs as s

def tiny_manifest(tmp, entries):
    doc={"regular_file_count":len([x for x in entries if x["type"]=="file"]),
         "declared_and_written_file_bytes":sum(x.get("bytes",0) for x in entries if x["type"]=="file"),
         "entry_count":len(entries),"entries":entries}
    raw=json.dumps(doc,sort_keys=True,separators=(",",":")).encode()
    p=tmp/"manifest.json";p.write_bytes(raw)
    return p,raw

def make_tar(path, members):
    with tarfile.open(path,"w:gz") as tf:
        for name,kind,body,mode,link in members:
            ti=tarfile.TarInfo(name);ti.mode=mode
            if kind=="file":
                ti.size=len(body);tf.addfile(ti,io.BytesIO(body))
            elif kind=="dir":
                ti.type=tarfile.DIRTYPE;tf.addfile(ti)
            elif kind=="sym":
                ti.type=tarfile.SYMTYPE;ti.linkname=link;tf.addfile(ti)
            elif kind=="hard":
                ti.type=tarfile.LNKTYPE;ti.linkname=link;tf.addfile(ti)

class StageRuntimeTests(unittest.TestCase):
    def test_safe_name_rejects_traversal_and_windows_path(self):
        for x in ("../escape","/absolute","a/../../b","a\\\\b",""):
            with self.subTest(x=x),self.assertRaises(s.StageError): s.safe_name(x)
    def test_overlay_valid_fixture(self):
        with tempfile.TemporaryDirectory() as td:
            t=pathlib.Path(td);body=b"good";row={"path":"lib/x","type":"file","bytes":4,"sha256":hashlib.sha256(body).hexdigest(),"mode":"0o644"}
            mp,raw=tiny_manifest(t,[row]);s.OVERLAY_MANIFEST_SHA=hashlib.sha256(raw).hexdigest(); s.OVERLAY_FILE_COUNT=1; s.OVERLAY_FILE_BYTES=4
            arc=t/"ok.tar.gz";make_tar(arc,[("overlay-files.sha256.json","file",raw,0o644,None),("lib","dir",b"",0o755,None),("bin","dir",b"",0o755,None),("lib/python3.12","dir",b"",0o755,None),("lib/x","file",body,0o644,None)])
            out=t/"out";r=s.extract_overlay_tar(arc,out,mp,raw)
            self.assertEqual(r["files"],1);self.assertEqual((out/"lib/x").read_bytes(),body)
            self.assertEqual((out/"overlay-files.sha256.json").read_bytes(),raw)
            found={str(x.relative_to(out)) for x in out.rglob("*") if x.is_dir()}
            self.assertTrue({"bin","lib","lib/python3.12"}.issubset(found))
    def _bad_overlay(self,member,entry):
        with tempfile.TemporaryDirectory() as td:
            t=pathlib.Path(td);body=b"good";row={"path":"lib/x","type":"file","bytes":4,"sha256":hashlib.sha256(body).hexdigest(),"mode":"0o644"}
            mp,raw=tiny_manifest(t,[row]);s.OVERLAY_MANIFEST_SHA=hashlib.sha256(raw).hexdigest(); s.OVERLAY_FILE_COUNT=1; s.OVERLAY_FILE_BYTES=4
            arc=t/"bad.tar.gz";make_tar(arc,[("overlay-files.sha256.json","file",raw,0o644,None),member])
            with self.assertRaises(s.StageError): s.extract_overlay_tar(arc,t/"out",mp,raw)
    def test_overlay_rejects_traversal(self):
        self._bad_overlay(("../escape","file",b"bad!",0o644,None),None)
    def test_overlay_rejects_symlink(self):
        self._bad_overlay(("lib/x","sym",b"",0o777,"../../escape"),None)
    def test_overlay_rejects_hardlink(self):
        self._bad_overlay(("lib/x","hard",b"",0o644,"lib/y"),None)
    def test_overlay_rejects_digest_mismatch(self):
        with tempfile.TemporaryDirectory() as td:
            t=pathlib.Path(td);row={"path":"lib/x","type":"file","bytes":4,"sha256":"0"*64,"mode":"0o644"}
            mp,raw=tiny_manifest(t,[row]);s.OVERLAY_MANIFEST_SHA=hashlib.sha256(raw).hexdigest(); s.OVERLAY_FILE_COUNT=1; s.OVERLAY_FILE_BYTES=4
            arc=t/"bad.tar.gz";make_tar(arc,[("overlay-files.sha256.json","file",raw,0o644,None),("lib/x","file",b"good",0o644,None)])
            with self.assertRaises(s.StageError): s.extract_overlay_tar(arc,t/"out",mp,raw)
    def test_overlay_rejects_mode_mismatch(self):
        with tempfile.TemporaryDirectory() as td:
            t=pathlib.Path(td);body=b"good";row={"path":"lib/x","type":"file","bytes":4,"sha256":hashlib.sha256(body).hexdigest(),"mode":"0o755"}
            mp,raw=tiny_manifest(t,[row]);s.OVERLAY_MANIFEST_SHA=hashlib.sha256(raw).hexdigest(); s.OVERLAY_FILE_COUNT=1; s.OVERLAY_FILE_BYTES=4
            arc=t/"bad.tar.gz";make_tar(arc,[("overlay-files.sha256.json","file",raw,0o644,None),("lib/x","file",body,0o644,None)])
            with self.assertRaises(s.StageError): s.extract_overlay_tar(arc,t/"out",mp,raw)
    def test_native_roles_disambiguate_duplicate_archive_basenames(self):
        with tempfile.TemporaryDirectory() as td:
            root=pathlib.Path(td)
            worker=s.native_bundle_path(root,"bootstrap")
            extension=s.native_bundle_path(root,"telemetry-extension")
            self.assertEqual(worker.name,"bootstrap")
            self.assertEqual(extension.name,"telemetry-extension")
            self.assertNotEqual(worker,extension)
    def test_overlay_rejects_duplicate_derived_directory(self):
        with tempfile.TemporaryDirectory() as td:
            t=pathlib.Path(td);body=b"good";row={"path":"lib/x","type":"file","bytes":4,"sha256":hashlib.sha256(body).hexdigest(),"mode":"0o644"}
            mp,raw=tiny_manifest(t,[row]);s.OVERLAY_MANIFEST_SHA=hashlib.sha256(raw).hexdigest(); s.OVERLAY_FILE_COUNT=1; s.OVERLAY_FILE_BYTES=4
            arc=t/"bad.tar.gz";make_tar(arc,[("overlay-files.sha256.json","file",raw,0o644,None),("bin","dir",b"",0o755,None),("bin","dir",b"",0o755,None)])
            with self.assertRaises(s.StageError): s.extract_overlay_tar(arc,t/"out",mp,raw)
    def test_duplicate_path_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            t=pathlib.Path(td);body=b"good";row={"path":"lib/x","type":"file","bytes":4,"sha256":hashlib.sha256(body).hexdigest(),"mode":"0o644"}
            mp,raw=tiny_manifest(t,[row]);s.OVERLAY_MANIFEST_SHA=hashlib.sha256(raw).hexdigest(); s.OVERLAY_FILE_COUNT=1; s.OVERLAY_FILE_BYTES=4
            arc=t/"bad.tar.gz";make_tar(arc,[("overlay-files.sha256.json","file",raw,0o644,None),("lib/x","file",body,0o644,None),("lib/x","file",body,0o644,None)])
            with self.assertRaises(s.StageError): s.extract_overlay_tar(arc,t/"out",mp,raw)

if __name__=="__main__": unittest.main()
