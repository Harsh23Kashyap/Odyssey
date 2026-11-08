from pathlib import Path
import ctypes,tempfile,json,os,hashlib
r=Path(__file__).resolve().parents[1];q=r/'Q/clonefile-backend-fixture-v1';q.mkdir()
lib=ctypes.CDLL('/usr/lib/libSystem.B.dylib',use_errno=True);fn=lib.clonefile;fn.argtypes=[ctypes.c_char_p,ctypes.c_char_p,ctypes.c_int];fn.restype=ctypes.c_int
with tempfile.TemporaryDirectory(prefix='edinburgh-clonefile-',dir='/tmp') as d:
 a=Path(d)/'source';b=Path(d)/'clone';raw=b'bounded-clone-fixture\n'*8192;a.write_bytes(raw)
 status=fn(os.fsencode(a),os.fsencode(b),0);assert status==0,(status,ctypes.get_errno());assert a.read_bytes()==b.read_bytes()==raw
 assert a.stat().st_ino!=b.stat().st_ino and a.stat().st_nlink==b.stat().st_nlink==1
 b.write_bytes(b'changed clone only\n');assert a.read_bytes()==raw
 x={'status':'KERNEL_CLONE_AND_INDEPENDENT_WRITE_VERIFIED','clonefile_return_code':status,'fallback_used':False,'distinct_inodes':True,'original_sha256':hashlib.sha256(raw).hexdigest(),'source_unchanged_after_clone_write':True,'fixture_cleaned_by_temporary_directory':True,'query_invoked':False,'reserve_access':False}
(q/'result.json').write_text(json.dumps(x,indent=2)+'\n');print(json.dumps(x))
