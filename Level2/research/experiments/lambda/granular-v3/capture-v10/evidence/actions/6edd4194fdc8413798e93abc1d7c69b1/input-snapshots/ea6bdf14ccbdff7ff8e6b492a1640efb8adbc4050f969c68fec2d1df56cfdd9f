"""Explicit immutable storage for original epoch references; no gate issuance."""
import hashlib
from pathlib import Path

PROTECTED={'reserve','sealed-reserve','confirmation'}

def need(ok,code):
    if not ok: raise ValueError(code)

def relative(root,path):
    path=Path(path)
    if path.is_absolute():
        need(path.is_relative_to(root),'RUNTIME_REFERENCE_OUTSIDE_ROOT')
        path=path.relative_to(root)
    need(bool(path.parts) and '..' not in path.parts and not any(p in PROTECTED for p in path.parts),'RUNTIME_REFERENCE_SCOPE')
    return str(path)

class OriginalReferenceMap:
    """Map a finite original document set to separately stored identical bytes.

    Caller must bind this map's bytes in the reviewed current source closure.
    This validates storage integrity only and never establishes admission.
    """
    def __init__(self,root,rows):
        self.root=Path(root).resolve(strict=True)
        need(isinstance(rows,list) and 0<len(rows)<=100000,'RUNTIME_REFERENCE_COUNT')
        self.rows={}
        for row in rows:
            need(isinstance(row,dict) and set(row)=={'original','snapshot'},'RUNTIME_REFERENCE_FIELDS')
            original=row['original'];snapshot=row['snapshot']
            for ref in (original,snapshot):
                need(isinstance(ref,dict) and set(ref)=={'path','bytes','sha256'},'RUNTIME_REFERENCE_FORMAT')
                need(type(ref['bytes']) is int and ref['bytes']>=0 and isinstance(ref['sha256'],str) and len(ref['sha256'])==64 and all(c in '0123456789abcdef' for c in ref['sha256']),'RUNTIME_REFERENCE_IDENTITY')
            key=relative(self.root,original['path'])
            storage=Path(relative(self.root,snapshot['path']))
            need(storage.is_relative_to('evidence/source/objects') or storage.is_relative_to('evidence/qualification/calibration-epoch-runtime-bridge-v1/snapshots'),'RUNTIME_STORAGE_NAMESPACE')
            need(original['sha256']==snapshot['sha256'] and original['bytes']==snapshot['bytes'],'RUNTIME_SNAPSHOT_NOT_IDENTICAL')
            need(key not in self.rows,'RUNTIME_REFERENCE_DUPLICATE')
            self.rows[key]=row
    def read_original(self,reference):
        key=relative(self.root,reference['path']);row=self.rows.get(key)
        need(row is not None,'RUNTIME_REFERENCE_NOT_MAPPED')
        expected=row['original']
        need(reference.get('sha256')==expected['sha256'] and ('bytes' not in reference or reference['bytes']==expected['bytes']),'RUNTIME_ORIGINAL_IDENTITY_CHANGED')
        path=self.root
        for part in Path(row['snapshot']['path']).parts:
            path/=part;need(not path.is_symlink(),'RUNTIME_STORAGE_SYMLINK')
        raw=path.read_bytes()
        need(len(raw)==expected['bytes'] and hashlib.sha256(raw).hexdigest()==expected['sha256'],'RUNTIME_SNAPSHOT_BYTES_CHANGED')
        return raw
    def mapped_ref(self,reference):
        self.read_original(reference)
        return dict(self.rows[relative(self.root,reference['path'])]['snapshot'])
