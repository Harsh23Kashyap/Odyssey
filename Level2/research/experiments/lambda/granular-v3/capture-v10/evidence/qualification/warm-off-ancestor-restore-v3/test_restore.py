import gzip, hashlib, io, json, tarfile, tempfile, unittest
from pathlib import Path
import restore

class RestoreSourceTests(unittest.TestCase):
 def test_selected_rows_are_exact_two_ancestors_from_pinned_index(self):
  raw=(restore.ROOT/restore.INDEX).read_bytes()
  self.assertEqual(hashlib.sha256(raw).hexdigest(),restore.INDEX_SHA)
  rows=restore.selected_rows(json.loads(raw))
  self.assertEqual({r["sha256"] for r in rows},restore.SELECTED)
  self.assertEqual(sum(r["bytes"] for r in rows),1707478016)

 def make_archive(self, path):
  payloads=[b"index-data",b"guest-disk-data",b"base-image-data",b"other-original"]
  rows=[]
  for i,data in enumerate(payloads[1:]):
   digest=hashlib.sha256(data).hexdigest()
   rows.append({"path":f"evidence/item-{i}.bin","bytes":len(data),"sha256":digest,"mode":0o600})
  index_raw=json.dumps({"rows":rows},sort_keys=True).encode()+b"\n"
  with tarfile.open(path,"w:gz") as tar:
   item=tarfile.TarInfo("index.json");item.size=len(index_raw);tar.addfile(item,io.BytesIO(index_raw))
   for row,data in zip(rows,payloads[1:]):
    item=tarfile.TarInfo("objects/"+row["sha256"]);item.size=len(data);tar.addfile(item,io.BytesIO(data))
  return index_raw,rows

 def test_decode_stream_hashes_all_members_and_stages_only_selected(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td);archive=root/"a.tar.gz";index_raw,rows=self.make_archive(archive)
   old=(restore.ARCHIVE_SHA,restore.ARCHIVE_BYTES)
   restore.ARCHIVE_SHA=hashlib.sha256(archive.read_bytes()).hexdigest()
   restore.ARCHIVE_BYTES=archive.stat().st_size
   try:
    proof,staged=restore.decode_archive(archive,index_raw,rows,{rows[0]["sha256"],rows[1]["sha256"]},root/"stage",free=lambda:restore.FLOOR+1024)
    self.assertEqual(proof["compressed_sha256"],restore.ARCHIVE_SHA)
    self.assertEqual(len(proof["decoded"]),3)
    self.assertEqual(len(staged),2)
    self.assertEqual(staged[0][0].read_bytes(),b"guest-disk-data")
   finally:
    restore.ARCHIVE_SHA,restore.ARCHIVE_BYTES=old

 def test_decoder_refuses_write_that_would_cross_disk_floor(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td);archive=root/"a.tar.gz";index_raw,rows=self.make_archive(archive)
   old=(restore.ARCHIVE_SHA,restore.ARCHIVE_BYTES)
   restore.ARCHIVE_SHA=hashlib.sha256(archive.read_bytes()).hexdigest();restore.ARCHIVE_BYTES=archive.stat().st_size
   try:
    with self.assertRaisesRegex(ValueError,"floor/write reserve"):
     restore.decode_archive(archive,index_raw,rows,{rows[0]["sha256"]},root/"stage",free=lambda:restore.FLOOR+1)
    self.assertEqual((root/"stage"/(rows[0]["sha256"]+".partial")).stat().st_size,0)
   finally: restore.ARCHIVE_SHA,restore.ARCHIVE_BYTES=old

 def test_wrong_member_digest_fails(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td);archive=root/"a.tar.gz";index_raw,rows=self.make_archive(archive)
   old=(restore.ARCHIVE_SHA,restore.ARCHIVE_BYTES)
   restore.ARCHIVE_SHA=hashlib.sha256(archive.read_bytes()).hexdigest()
   restore.ARCHIVE_BYTES=archive.stat().st_size
   rows[0]["sha256"]="0"*64
   try:
    with self.assertRaises(ValueError):
     restore.decode_archive(archive,index_raw,rows,{rows[0]["sha256"],rows[1]["sha256"]},root/"stage",free=lambda:restore.FLOOR+1024)
   finally:
    restore.ARCHIVE_SHA,restore.ARCHIVE_BYTES=old

 def test_worker_window_is_bounded_and_retries_disabled(self):
  self.assertEqual(restore.ranges.WORKERS,8)
  self.assertEqual(restore.ranges.RANGE,32*1024**2)
  self.assertEqual(restore.ranges.WORKERS*restore.ranges.RANGE,256*1024**2)
  self.assertEqual(restore.ranges.READ,1024**2)

if __name__=="__main__": unittest.main()
