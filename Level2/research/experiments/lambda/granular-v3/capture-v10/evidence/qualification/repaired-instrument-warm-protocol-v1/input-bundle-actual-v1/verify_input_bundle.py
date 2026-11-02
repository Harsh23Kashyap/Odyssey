#!/usr/bin/env python3
"""Verify a staged qualification input bundle against its bounded manifest."""
import hashlib,json,sys
from pathlib import Path
root=Path(sys.argv[1])
manifest_path=root/'input-manifest.json'
if manifest_path.is_symlink() or not manifest_path.is_file():raise SystemExit('INPUT_MANIFEST_MISSING')
raw=manifest_path.read_bytes()
if len(raw)>2*1024*1024:raise SystemExit('INPUT_MANIFEST_OVERSIZE')
manifest=json.loads(raw)
if manifest.get('status')!='INPUT_BUNDLE_STAGED_NOT_RUN':raise SystemExit('INPUT_BUNDLE_STATUS')
rows=manifest.get('files')
if not isinstance(rows,list) or len(rows)>2048:raise SystemExit('INPUT_BUNDLE_ROWS')
expected={'input-manifest.json'}
for row in rows:
 rel=row.get('path'); size=row.get('bytes'); digest=row.get('sha256')
 if not isinstance(rel,str) or rel.startswith('/') or '..' in Path(rel).parts or rel in expected:raise SystemExit('INPUT_BUNDLE_PATH')
 p=root/rel
 if p.is_symlink() or not p.is_file() or p.stat().st_size!=size:raise SystemExit('INPUT_BUNDLE_TYPE_SIZE:'+rel)
 h=hashlib.sha256()
 with p.open('rb') as f:
  for b in iter(lambda:f.read(1048576),b''):h.update(b)
 if h.hexdigest()!=digest:raise SystemExit('INPUT_BUNDLE_HASH:'+rel)
 expected.add(rel)
seen=set()
for p in root.rglob('*'):
 if p.is_symlink():raise SystemExit('INPUT_BUNDLE_SYMLINK')
 if p.is_file():seen.add(str(p.relative_to(root)))
if seen!=expected:raise SystemExit('INPUT_BUNDLE_FILESET')
print(json.dumps({'status':'INPUT_BUNDLE_VERIFIED','files':len(rows),'manifest_sha256':hashlib.sha256(raw).hexdigest()},sort_keys=True))
