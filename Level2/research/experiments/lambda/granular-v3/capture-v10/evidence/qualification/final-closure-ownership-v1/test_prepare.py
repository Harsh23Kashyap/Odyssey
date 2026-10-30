import sys
sys.dont_write_bytecode=True
import base64,copy,hashlib,importlib.util,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).resolve().parent;sys.path.insert(0,str(HERE));import prepare as p
class Tests(unittest.TestCase):
 def docs(self):
  layer='arn:aws:lambda:us-west-1:356764711652:layer:harsh-known:1';code='a'*64
  def row(name):return {'function_name':name,'version':'1','package_sha256':code,'source_freeze_sha256':'b'*64,'build_manifest_sha256':'c'*64,'telemetry_layer_arn':layer,'configuration':{'FunctionName':name,'Version':'1','FunctionArn':f'arn:aws:lambda:us-west-1:356764711652:function:{name}:1','CodeSha256':base64.b64encode(bytes.fromhex(code)).decode()}}
  main={'account':p.ACCOUNT,'functions':[row('harsh-lambda-granular-v3-r10-g8e9c080bdedb-223b10ea-m'+str(m))for m in[1769,3072,6144,10240]],'telemetry_layer':{'arn':layer,'layer_name':'harsh-known','version':1,'package_sha256':'d'*64}}
  out={'account':p.ACCOUNT,'region':p.REGION,'functions':[row('harsh-lambda-v3-output-bc925309-10f7ff0e-m'+str(m))for m in[1769,10240]],'telemetry_layer_arn':layer,'telemetry_layer_sha256':'d'*64}
  q={'qualification_scope':'LOCAL_LINUX_X86_AND_DEPLOYMENT_METADATA','deployed_execution':'NOT_EXERCISED','output_worker_invocation_count':0};b={'binding':{'function_arn':'arn:aws:lambda:us-west-1:356764711652:function:harsh-lambda-granular-v3-r10-analysis-d4565f00e98f:1','version':'1','campaign_id':p.CAMPAIGN,'code_sha256':'d4565f00e98f95e80cab5c7cbe627030cdeaed3bf60ebbc579bfa2a0958c0639','source_sha256':'e'*64,'session_runtime_source_sha256':'f'*64}};return main,out,q,b
 def test_known7_layer_consumers_pending_only(self):
  x=p.ownership(*self.docs());self.assertEqual(len(x['known_functions']),7);self.assertEqual(len(x['known_layer']['known_saved_consumers']),6);self.assertFalse(x['delete_operations_implemented']);self.assertTrue(all(r['cleanup_authorized']is False for r in x['known_functions']))
 def test_wrong_account_code_scope_name_and_layer_refused(self):
  for mutation in [lambda a,b,c,d:b.update(account='foreign'),lambda a,b,c,d:a['functions'][0]['configuration'].update(CodeSha256=base64.b64encode(b'x'*32).decode()),lambda a,b,c,d:c.update(deployed_execution='EXERCISED'),lambda a,b,c,d:b['functions'][0].update(function_name='harsh-foreign'),lambda a,b,c,d:b.update(telemetry_layer_arn='foreign')]:
   docs=self.docs();mutation(*docs)
   with self.assertRaises(ValueError):p.ownership(*docs)
 def test_collect_metadata_only_and_full_binding_recheck(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td).resolve();main,out,q,b=self.docs()
   docs={p.MAIN:main,p.OUTPUT:out,p.OUTPUT_QUAL:q,p.BINDING:b,**{rel:{}for rel in p.METADATA}}
   docs['config/campaign.json']={'campaign_id':p.CAMPAIGN,'aws':{'account':p.ACCOUNT,'region':p.REGION}}
   for rel,d in docs.items():f=root/rel;f.parent.mkdir(parents=True,exist_ok=True);f.write_text(json.dumps(d))
   q['index_sha256']=p.sha(root/p.OUTPUT);(root/p.OUTPUT_QUAL).write_text(json.dumps(q));(root/'evidence/build/manifest.json').write_text(json.dumps({'source_freeze_sha256':p.sha(root/'evidence/source/freeze.json')}))
   archive,cleanup=p.collect(root);self.assertFalse(archive['protected_payloads_opened']);self.assertEqual(len(cleanup['known_functions']),7)
   (root/p.OUTPUT).write_text('{}')
   with self.assertRaises(ValueError):p.collect(root)
 def test_path_and_output_guards_no_protected_read_no_overwrite(self):
  with tempfile.TemporaryDirectory()as td:
   root=Path(td).resolve()
   for rel in ['../secret','evidence/raw/reserve.jsonl','evidence/raw/confirmation.jsonl']:
    with self.assertRaises(ValueError):p.safe(root,rel)
   (root/'link').symlink_to('/tmp')
   with self.assertRaises(ValueError):p.safe(root,'link/file')
   with self.assertRaises(ValueError):p.output_path(root/'outside')
   with tempfile.TemporaryDirectory(dir=HERE)as exists:
    with self.assertRaises(ValueError):p.publish(Path(exists),{}, {})
 def test_default_cli_opens_no_authority(self):
  with patch.object(sys,'argv',['prepare.py']),patch.object(p,'collect',side_effect=AssertionError('MUST_NOT_OPEN')):p.main()
if __name__=='__main__':unittest.main()
