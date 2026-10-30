import sys
sys.dont_write_bytecode=True
import base64,copy,json,tempfile,types,unittest,uuid,shutil
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).resolve().parent;sys.path.insert(0,str(HERE));import capture as c
class Denied(Exception):
 def __init__(self):self.response={'Error':{'Code':'AccessDeniedException','Message':'SECRET https://presigned/?token=SECRET'},'ResponseMetadata':{'HTTPStatusCode':403,'RequestId':'safe-id'}}
class Client:
 def __init__(self):self.calls=[];self.deny=set();self.repeat=False;self.truncated=False
 def row(self,name,version='$LATEST'):
  arn=f'arn:aws:lambda:{c.REGION}:{c.ACCOUNT}:function:{name}'+(':'+version if version!='$LATEST'else'')
  return {'FunctionName':name,'FunctionArn':arn,'Version':version,'CodeSha256':base64.b64encode(b'a'*32).decode(),'MemorySize':1769,'Runtime':'provided.al2023','Layers':[{'Arn':'arn:aws:lambda:us-west-1:356764711652:layer:harsh-layer:1'}],'Environment':{'Variables':{'SECRET':'SENSITIVE'}},'CodeLocation':'https://presigned/?SECRET'}
 def list_functions(self,**kw):
  self.calls.append(('list_functions',kw));rows=[self.row('foreign-fn'),self.row('harsh-lambda-granular-v3-r10-main')]
  if 'Marker'not in kw:return {'Functions':rows,'NextMarker':'next'}
  return {'Functions':[self.row('harsh-lambda-v3-output-historical')],**({'NextMarker':'next'}if self.repeat else{}),**({'IsTruncated':True}if self.truncated else{})}
 def list_tags(self,**kw):
  self.calls.append(('list_tags',kw))
  if 'tags'in self.deny:raise Denied()
  return {'Tags':{'campaign':'lambda-granular-v3-capture-r10','source_freeze':'b'*64,'SECRET':'SENSITIVE'}}
 def get_function_configuration(self,**kw):
  self.calls.append(('get_function_configuration',kw));return self.row(kw['FunctionName'],kw.get('Qualifier','$LATEST'))
 def list_versions_by_function(self,**kw):
  self.calls.append(('list_versions_by_function',kw))
  if 'versions'in self.deny:raise Denied()
  return {'Versions':[self.row(kw['FunctionName'],'$LATEST'),self.row(kw['FunctionName'],'1')]}
 def list_aliases(self,**kw):
  self.calls.append(('list_aliases',kw))
  if 'aliases'in self.deny:raise Denied()
  name=kw['FunctionName'];return {'Aliases':[{'Name':'prod','AliasArn':f'arn:aws:lambda:{c.REGION}:{c.ACCOUNT}:function:{name}:prod','FunctionVersion':'1','Description':'SECRET','RoutingConfig':{'AdditionalVersionWeights':{'2':0.1}}}]}
class Tests(unittest.TestCase):
 def saved(self):
  names=['harsh-lambda-granular-v3-r10-main',*['harsh-lambda-v3-output-saved'+str(i)for i in range(6)]]
  return {'known_functions':[{'function_name':n,'qualified_arn':f'arn:aws:lambda:{c.REGION}:{c.ACCOUNT}:function:{n}:1','published_version':'1','package_sha256':(b'a'*32).hex(),'source_freeze_sha256':'b'*64}for n in names]}
 def test_pagination_filter_and_allowlist_no_secrets_no_write_api(self):
  client=Client();r=c.reconcile(client,self.saved());text=json.dumps(r);self.assertEqual(len(r['phase_functions']),2);self.assertNotIn('SECRET',text);self.assertNotIn('SENSITIVE',text);self.assertNotIn('Environment',text);self.assertNotIn('presigned',text);self.assertNotIn('foreign-fn',text)
  self.assertEqual(r['list_functions_pagination']['pages_observed'],2);self.assertFalse(r['cleanup_authorized']);self.assertEqual(r['write_api_calls'],0)
  self.assertTrue(all(name in ['list_functions','list_tags','get_function_configuration','list_versions_by_function','list_aliases']for name,_ in client.calls));self.assertFalse(any('foreign-fn'in str(k)for _,k in client.calls));self.assertEqual(r['phase_functions'][1]['scope'],'DISCOVERED_PHASE_PREFIX_UNRESOLVED')
 def test_permission_denied_typed_and_saved_version_still_checked(self):
  client=Client();client.deny={'tags','versions','aliases'};r=c.reconcile(client,self.saved());row=r['phase_functions'][0];self.assertEqual(row['tags']['status'],'PERMISSION_DENIED');self.assertEqual(row['published_versions']['pagination']['status'],'PERMISSION_DENIED');self.assertEqual(row['aliases']['pagination']['status'],'PERMISSION_DENIED');self.assertEqual(row['saved_version_observation']['status'],'OBSERVED');self.assertNotIn('SECRET',json.dumps(r))
 def test_repeated_marker_and_truncation_not_complete(self):
  for flag in ['repeat','truncated']:
   client=Client();setattr(client,flag,True);rows,state=c.pages(client.list_functions,'Functions',project=lambda items:[c.safe_config(x)for x in items if c.owned_name(x['FunctionName'])]);self.assertEqual(state['status'],'TRUNCATED')
 def test_denied_function_listing_is_not_absence_and_repeated_page_retained(self):
  client=Client()
  with patch.object(client,'list_functions',side_effect=Denied()):
   r=c.reconcile(client,self.saved());self.assertEqual(r['list_functions_pagination']['status'],'PERMISSION_DENIED');self.assertTrue(all(v['status']=='NOT_LISTED_NOT_PROVEN_ABSENT'for v in r['saved_subjects_not_listed']))
  client=Client();client.repeat=True;r=c.reconcile(client,self.saved());self.assertEqual(r['list_functions_pagination']['status'],'TRUNCATED');self.assertEqual(len(r['phase_functions']),2)
  self.assertFalse(c.owned_name('harsh-lambda-granular-v30-foreign'))
 def test_versions_and_aliases_paginate(self):
  client=Client();oldv=client.list_versions_by_function;olda=client.list_aliases
  def versions(**kw):
   if 'Marker'not in kw:return {'Versions':[client.row(kw['FunctionName'],'1')],'NextMarker':'v2'}
   return {'Versions':[client.row(kw['FunctionName'],'2')]}
  def aliases(**kw):
   r=olda(**kw)
   if 'Marker'not in kw:r['NextMarker']='a2'
   else:r['Aliases']=[]
   return r
  with patch.object(client,'list_versions_by_function',side_effect=versions),patch.object(client,'list_aliases',side_effect=aliases):
   r=c.reconcile(client,self.saved());row=r['phase_functions'][0];self.assertEqual(row['published_versions']['pagination']['pages_observed'],2);self.assertEqual([v['Version']for v in row['published_versions']['items']],['1','2']);self.assertEqual(row['aliases']['pagination']['pages_observed'],2)
 def test_exact_saved_config_comparison(self):
  client=Client();saved=self.saved()['known_functions'][0];observed=client.row(saved['function_name'],'1');expected=c.safe_config(observed);r=c.compare(saved,observed,{},expected);self.assertTrue(all(r['field_matches'].values()));self.assertTrue(all(r['saved_configuration_matches'].values()))
  observed['MemorySize']=10240;r=c.compare(saved,observed,{},expected);self.assertFalse(r['saved_configuration_matches']['MemorySize']);self.assertEqual(r['status'],'SAVED_SUBJECT_MISMATCH')
 def test_capture_failure_never_persists_raw_sdk_message(self):
  out=HERE/('test-only-'+uuid.uuid4().hex)
  try:
   with tempfile.TemporaryDirectory()as td:
    root=Path(td).resolve();path=root/c.SAVED;path.parent.mkdir(parents=True);path.write_text(json.dumps(dict(self.saved(),account=c.ACCOUNT,region=c.REGION)))
    with patch.object(c,'SAVED_SHA',c.sha(path)),patch.object(c,'CONFIG_AUTHORITIES',{}),patch.object(c,'make_clients',side_effect=Denied()):
     with self.assertRaisesRegex(c.GuardError,'SAFE_ERROR')as raised:c.capture(root,out)
    self.assertTrue(raised.exception.__suppress_context__);text=(out/'failure.json').read_text();self.assertNotIn('SECRET',text);self.assertNotIn('presigned',text);self.assertIn('PERMISSION_DENIED',text)
  finally:
   if out.exists():shutil.rmtree(out)
 def test_checked_account_before_lambda_and_sdk_one(self):
  calls=[]
  class Session:
   def __init__(self,**kw):calls.append(('session',kw))
   def client(self,name,**kw):
    calls.append((name,kw));return types.SimpleNamespace(get_caller_identity=lambda:{'Account':'wrong'})
  with patch.dict(sys.modules,{'boto3':types.SimpleNamespace(Session=Session),'botocore':types.ModuleType('botocore'),'botocore.config':types.SimpleNamespace(Config=lambda **kw:kw)}):
   with self.assertRaisesRegex(ValueError,'ACCOUNT'):c.make_clients()
  self.assertFalse(any(n=='lambda'for n,_ in calls));self.assertEqual(calls[0][1],{'profile_name':c.PROFILE,'region_name':c.REGION});self.assertEqual(calls[1][1]['config']['retries']['total_max_attempts'],1)
 def test_default_no_reads_and_fresh_output(self):
  with patch.object(sys,'argv',['capture.py']),patch.object(c,'make_clients',side_effect=AssertionError('SDK forbidden')),patch.object(c,'safe_file',side_effect=AssertionError('read forbidden')):c.main()
  with tempfile.TemporaryDirectory(dir=HERE)as td:
   with self.assertRaises(ValueError):c.destination(td)
  with self.assertRaises(ValueError):c.destination('/tmp/outside')
if __name__=='__main__':unittest.main()
