import base64,hashlib,importlib.util,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
p=Path(__file__).with_name('evict_archives.py');s=importlib.util.spec_from_file_location('mixed',p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
def proof(key,h,n,request=True):
 v={'key':key,'sha256':h,'bytes':n,'etag':'"e"','version_id':None,'checksum_type':'FULL_OBJECT','service_sha256_base64':base64.b64encode(bytes.fromhex(h)).decode()}
 if request:v['head_request_id']='actual-request'
 return v
def fixture(root,bad=None):
 row={'archive_sha256':hashlib.sha256(b'abcdef').hexdigest(),'archive_bytes':6,'archive_path':str(root/'archive')};(root/'archive').write_bytes(b'abcdef');d=root/('parts-'+row['archive_sha256']);d.mkdir();parts=[]
 for i,h in enumerate((hashlib.sha256(b'abc').hexdigest(),hashlib.sha256(b'def').hexdigest())):
  part={'index':i,'offset':i*3,**proof(m.CHUNK_PREFIX+h,h,3,False)};parts.append(part);local={**part,'head_request_id':'request-'+str(i)}
  if bad=='missingrequest'and i==1:local.pop('head_request_id')
  (d/f'part-{i:05}.json').write_text(json.dumps({'status':'PART_SERVICE_VERIFIED','part':local}))
 if bad=='coverage':parts[1]['offset']=4
 index={'schema_version':1,'status':'CHUNKED_ARCHIVE_RECONSTRUCTION_INDEX','original_archive_sha256':row['archive_sha256'],'original_archive_bytes':6,'parts':parts,'whole_remote_archive_sha256_verified':False};raw=(json.dumps(index,sort_keys=True,separators=(',',':'))+'\n').encode();(d/'index.json').write_bytes(raw);h=hashlib.sha256(raw).hexdigest();v={'status':'CHUNKED_ARCHIVE_PARTS_AND_INDEX_SERVICE_SHA256_VERIFIED','original_archive_sha256':row['archive_sha256'],'original_archive_bytes':6,'whole_remote_archive_sha256_verified':False,'independent_download_verification':False,'parts':2,'index_service_proof':proof(m.CHUNK_PREFIX+'indices/'+h,h,len(raw))}
 if bad=='indexsha':v['index_service_proof']['sha256']='f'*64
 (d/'receipt.json').write_text(json.dumps(v));return row
class Tests(unittest.TestCase):
 def test_index_withoutvolatile_requestids_requires_actual_part_receipts(self):
  with tempfile.TemporaryDirectory()as d:
   root=Path(d);row=fixture(root)
   with patch.object(m,'CHUNK_ROOT',root),patch.object(m,'safe',side_effect=lambda p:p):
    path,v=m.chunked(row);self.assertEqual(v['kind'],'CHUNKED_SERVICE_VERIFIED_RECONSTRUCTION');self.assertFalse(v['whole_remote_archive_sha256_verified'])
 def test_badcoverage_indexsha_missingactualrequest_refuse(self):
  for bad in ('coverage','indexsha','missingrequest'):
   with self.subTest(bad=bad),tempfile.TemporaryDirectory()as d:
    root=Path(d);row=fixture(root,bad)
    with patch.object(m,'CHUNK_ROOT',root),patch.object(m,'safe',side_effect=lambda p:p):
     with self.assertRaises(ValueError):m.chunked(row)
if __name__=='__main__':unittest.main()
