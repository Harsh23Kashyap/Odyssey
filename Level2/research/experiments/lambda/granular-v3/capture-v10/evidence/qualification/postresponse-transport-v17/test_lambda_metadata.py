import json,pathlib,sys,types,unittest
from unittest.mock import Mock,patch
HERE=pathlib.Path(__file__).resolve().parent;sys.path.insert(0,str(HERE));sys.path.insert(0,str(HERE.parents[2]/'python'))
import controller
from lambda_metadata import installed_metadata_clients,metadata_client,MetadataRoute
from botocore.exceptions import ReadTimeoutError
class MetadataTests(unittest.TestCase):
 def config(self):return {'aws':{'profile':'named','region':'us-west-1','account':'123'},'controls':{'controller_connect_timeout_seconds':5,'controller_read_timeout_seconds':930,'s3_max_attempts':3}}
 def test_real_session_factory_original_invoke930_one_attempt_metadata10_three(self):
  cfg=self.config();boto=Mock();session=boto.Session.return_value;created=[];original=controller.session_clients;events=[]
  invoke=Mock();invoke.invoke.return_value={'original_invoke':True};meta=Mock();expected={'FunctionArn':'arn:f','Version':'1','CodeSha256':'code','Environment':{'Variables':{'SECRET':'do-not-log'}},'ResponseMetadata':{'HTTPStatusCode':200,'RetryAttempts':0}};meta.get_function_configuration.return_value=expected
  def client(service,*args,**kwargs):
   sdk=kwargs.get('config');created.append((service,sdk))
   if service=='sts':return Mock(get_caller_identity=lambda:{'Account':'123'})
   if service=='lambda':return meta if sdk.read_timeout==10 else invoke
   return 'original-s3'
  session.client.side_effect=client
  with patch('boto3.Session',side_effect=boto.Session),installed_metadata_clients(controller,cfg,events.append,factory=lambda c:metadata_client(c,boto)):
   wrapped_session,worker,s3,identity=controller.session_clients(cfg)
   self.assertIs(worker.get_function_configuration(FunctionName='worker',Qualifier='1'),expected)
   self.assertEqual(worker.invoke(FunctionName='worker'),{'original_invoke':True})
   auditor=wrapped_session.client('lambda',config=__import__('botocore.config',fromlist=['Config']).Config(read_timeout=900,retries={'total_max_attempts':1}))
   self.assertIs(auditor.get_function_configuration(FunctionName='auditor'),expected)
   self.assertEqual(invoke.invoke.call_count,1);invoke.get_function_configuration.assert_not_called();meta.invoke.assert_not_called();self.assertEqual(s3,'original-s3');self.assertEqual(identity['Account'],'123')
  self.assertIs(controller.session_clients,original)
  lambda_configs=[c for service,c in created if service=='lambda'];self.assertEqual([(c.read_timeout,c.retries['total_max_attempts'])for c in lambda_configs],[(930,1),(10,3),(900,1)])
  self.assertTrue(all(call.kwargs=={'profile_name':'named','region_name':'us-west-1'}for call in boto.Session.call_args_list));self.assertNotIn('do-not-log',json.dumps(events));self.assertEqual(len([e for e in events if e['event']=='LAMBDA_METADATA_SUCCEEDED']),2)
 def test_metadata_error_unchanged_and_context_restored(self):
  original=controller.session_clients;metadata=Mock();error=ReadTimeoutError(endpoint_url='lambda');metadata.get_function_configuration.side_effect=error;events=[]
  with self.assertRaises(ReadTimeoutError)as caught:
   with installed_metadata_clients(controller,self.config(),events.append,factory=lambda c:metadata):
    # Route directly to avoid unrelated account setup in this error-path check.
    MetadataRoute(self.config(),events.append,lambda c:metadata).get_function_configuration(FunctionName='worker')
  self.assertIs(caught.exception,error);self.assertIs(controller.session_clients,original);self.assertEqual(metadata.get_function_configuration.call_count,1);metadata.invoke.assert_not_called();self.assertEqual(events[-1]['event'],'LAMBDA_METADATA_FAILED')
 def test_named_sdk_config_and_changed_factory_config_rejected(self):
  boto=Mock();metadata_client(self.config(),boto);boto.Session.assert_called_once_with(profile_name='named',region_name='us-west-1');sdk=boto.Session.return_value.client.call_args.kwargs['config'];self.assertEqual((sdk.connect_timeout,sdk.read_timeout,sdk.retries['total_max_attempts']),(5,10,3))
  cfg=self.config()
  with installed_metadata_clients(controller,cfg,lambda e:None,factory=lambda c:None):
   with self.assertRaisesRegex(RuntimeError,'CONFIG_CHANGED'):controller.session_clients({**cfg,'changed':True})
if __name__=='__main__':unittest.main()

class ProductionConfigurationIntegrationTests(unittest.TestCase):
 def test_scope_uses_real_production_augmented_configuration_for_both_guards(self):
  import campaign,postresponse_scope,remote_archive,tempfile
  root=HERE.parents[2]
  raw=json.loads((root/'config/campaign.json').read_bytes())
  config=campaign.configuration(root)
  self.assertNotEqual(config,raw);self.assertIn('_config_sha256',config);self.assertIn('_data_sha256',config);self.assertIn('approved_cell_caps',config['blocks']['readiness'])
  factory=Mock(return_value=None);session_factory=Mock(return_value=(Mock(),Mock(),'original-s3',{'Account':config['aws']['account']}));old_verifier=remote_archive.verify_remote_reference
  with tempfile.TemporaryDirectory()as tmp,patch.object(controller,'create_archive_auditor_client',factory),patch.object(controller,'session_clients',session_factory):
   with postresponse_scope.installed(root,['--root',str(root),'stress','--limit','1'],pathlib.Path(tmp)/'events.jsonl'):
    controller.session_clients(config)
    self.assertIsNone(controller.create_archive_auditor_client(root,config,object(),'stress'))
    self.assertEqual(factory.call_count,1);self.assertEqual(session_factory.call_count,1)
    with self.assertRaisesRegex(RuntimeError,'METADATA_CONFIG_CHANGED'):controller.session_clients(raw)
    with self.assertRaisesRegex(RuntimeError,'FACTORY_SCOPE'):controller.create_archive_auditor_client(root,raw,object(),'stress')
  self.assertIs(remote_archive.verify_remote_reference,old_verifier)
