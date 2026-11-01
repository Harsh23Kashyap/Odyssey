import importlib.util,io,tempfile,unittest,json,tarfile
from pathlib import Path
from unittest.mock import patch
s=importlib.util.spec_from_file_location('preserve',Path(__file__).with_name('preserve.py'));m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
class S3:
 def __init__(self):self.objects={};self.puts=0
 def put_object(self,**v):
  self.puts+=1
  if v['Key']in self.objects:raise ValueError('precondition')
  assert v['Bucket']==m.BUCKET and v['IfNoneMatch']=='*';self.objects[v['Key']]=v['Body'].read();return {'VersionId':'v1'}
 def get_object(self,**v):
  raw=self.objects[v['Key']];return {'ContentLength':len(raw),'VersionId':'v1','Body':io.BytesIO(raw),'ResponseMetadata':{'RequestId':'SYNTHETIC_ONLY'}}
class Preserve(unittest.TestCase):
 def fixture(self,root):
  rows=[]
  for i,name in enumerate(m.PATHS):
   p=root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes((b'original qcow bytes'+bytes([i]))*100);rows.append({'path':name,'stat':m.identity(p),'sha256':m.digest(p)})
  protected=root/'proof.json';protected.write_text('{}');return {'files':rows,'protected_refs':[m.ref(root,protected)]}
 def test_full_original_byte_archive_and_remote_fullget_decode(self):
  verifier=m.old_verifier(m.ROOT)
  with tempfile.TemporaryDirectory()as t:
   root=Path(t).resolve();plan=self.fixture(root);base=root/'evidence/qualification';free=lambda:64*1024**3
   with patch.object(m,'old_verifier',return_value=verifier):
    packed=m.pack(root,plan,base/'archive',free,inspect=lambda*r:{'synthetic':True});client=S3();receipt=m.offload(root,plan,packed,base/'remote',client,free,inspect=lambda*r:{'synthetic':True})
   self.assertEqual(client.puts,1);self.assertTrue(receipt['originals_preserved']);self.assertEqual(receipt['remote_full_get']['verification'],'DOWNLOADED_FULL_OBJECT_SHA256')
   for row in plan['files']:self.assertEqual(m.digest(root/row['path']),row['sha256'])
   index=json.loads((base/'archive/index.json').read_bytes());self.assertEqual(tuple(x['path']for x in index['rows']),m.PATHS)
 def test_cap_failure_preserves_all_originals(self):
  with tempfile.TemporaryDirectory()as t:
   root=Path(t).resolve();plan=self.fixture(root)
   with patch.object(m,'SPOOL_CAP',32):
    with self.assertRaises(ValueError):m.pack(root,plan,root/'evidence/qualification/out',lambda:64*1024**3,inspect=lambda*r:{})
   self.assertTrue(all((root/x).exists()for x in m.PATHS));self.assertTrue((root/'evidence/qualification/out/failure.json').exists())
 def test_wrong_scope_hardlink_and_symlink_refuse(self):
  import os
  with tempfile.TemporaryDirectory()as t:
   root=Path(t).resolve();plan=self.fixture(root);plan['files'][0]['path']='different'
   with self.assertRaises(ValueError):m.rows(plan)
   p=root/m.PATHS[0];os.link(p,root/'other')
   with self.assertRaises(ValueError):m.identity(p)
   (root/'link').symlink_to(p)
   with self.assertRaises(ValueError):m.safe(root,'link')
 def test_remote_length_version_body_mismatch_refuse(self):
  class Client:
   def __init__(self,version,raw,length):self.version,self.raw,self.length=version,raw,length
   def get_object(self,**args):return {'ContentLength':self.length,'VersionId':self.version,'Body':io.BytesIO(self.raw)}
  for v,raw,n in [('wrong',b'abc',3),('v1',b'bad',3),('v1',b'abc',4)]:
   with self.subTest(v=v,raw=raw,n=n),tempfile.TemporaryDirectory()as t:
    with self.assertRaises(ValueError):m.get_verified(Client(v,raw,n),m.BUCKET,'key','v1',Path(t)/'body',{'bytes':3,'sha256':__import__('hashlib').sha256(b'abc').hexdigest()},lambda:64*1024**3)
if __name__=='__main__':unittest.main()
