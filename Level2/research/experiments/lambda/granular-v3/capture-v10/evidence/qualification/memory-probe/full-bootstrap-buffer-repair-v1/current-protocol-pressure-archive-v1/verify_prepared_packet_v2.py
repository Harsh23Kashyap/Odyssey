#!/usr/bin/env python3
"""Independently verify the prepared selected component packet without extraction."""
from pathlib import Path,PurePosixPath
import hashlib,json,tarfile,os
BASE=Path(__file__).resolve().parent
ROOT=BASE.parents[4]
def identity(p):
 h=hashlib.sha256();n=0
 with p.open('rb') as f:
  for b in iter(lambda:f.read(1048576),b''):h.update(b);n+=len(b)
 return h.hexdigest(),n
m=BASE/'selection-manifest-review-v2.json';i=BASE/'prepared-local-v2/selection-index.json';a=BASE/'prepared-local-v2/current-protocol-pressure-evidence.tar.gz'
assert m.read_bytes()==i.read_bytes()
d=json.loads(m.read_text());rows=d['files'];assert len(rows)==131 and sum(x['bytes'] for x in rows)==401722761
assert identity(a)==('a3258778edaf6063356a5ba8c1be4b23a7ecaccaf2af0bb8b8738f86fa9b60b5',265261012)
expected={x['path']:(x['sha256'],x['bytes']) for x in rows};assert len(expected)==len(rows)
expected['selection-index.json']=identity(i);seen=set()
with tarfile.open(a,'r:gz') as t:
 for e in t:
  p=PurePosixPath(e.name);assert e.isfile() and not p.is_absolute() and '..' not in p.parts and e.name not in seen and e.name in expected
  seen.add(e.name);h=hashlib.sha256();n=0
  with t.extractfile(e) as f:
   for b in iter(lambda:f.read(1048576),b''):h.update(b);n+=len(b)
  assert (h.hexdigest(),n)==expected[e.name],e.name
assert seen==set(expected)
for x in rows:
 p=ROOT/x['source_path'];assert p.is_file() and not p.is_symlink() and identity(p)==(x['sha256'],x['bytes']),x['source_path']
report={'status':'LOCAL_SELECTED_PACKET_VERIFIED','archive_sha256':identity(a)[0],'archive_bytes':a.stat().st_size,'selection_manifest_sha256':identity(m)[0],'selection_index_sha256':identity(i)[0],'member_count':len(seen),'selected_file_count':len(rows),'full_closure_claimed':False,'cloud_calls':False}
out=BASE/'packet-verification-v2.json'
with out.open('x') as f:json.dump(report,f,indent=2,sort_keys=True);f.write('\n');f.flush();os.fsync(f.fileno())
print(json.dumps(report,sort_keys=True))
