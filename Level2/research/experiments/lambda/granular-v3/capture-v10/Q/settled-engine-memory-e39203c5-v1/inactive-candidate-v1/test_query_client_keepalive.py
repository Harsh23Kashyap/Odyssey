"""Offline SDK-client checks; never sends a request to Lambda or STS."""
from pathlib import Path
import unittest,sys,socket
from unittest.mock import patch,Mock
CAP=Path(__file__).resolve().parents[3];sys.path.insert(0,str(CAP/'python'))
import boto3
RealSession=boto3.Session
namespace={};exec(compile(Path(__file__).with_name('candidate_session_clients.py').read_text(),'candidate_session_clients.py','exec'),namespace)
class QueryClientTests(unittest.TestCase):
 def setUp(self):
  self.config={'aws':{'profile':'synthetic-test-only','region':'us-west-1','account':'000000000000'},'controls':{'controller_connect_timeout_seconds':7,'controller_read_timeout_seconds':900,'s3_max_attempts':3}}
  self.calls=[];self.lambda_client=None;self.account='000000000000';self.used=False
 def factory(self,**kwargs):
  parent=self
  class FakeSession:
   def client(self,service,**options):
    parent.calls.append((service,options))
    if service=='sts':
     stub=Mock();stub.get_caller_identity.return_value={'Account':parent.account};return stub
    if service=='lambda':
     client=RealSession(aws_access_key_id='test-only',aws_secret_access_key='test-only',region_name='us-west-1').client('lambda',endpoint_url='http://127.0.0.1:1',config=options['config'])
     parent.lambda_client=client;parent.addCleanup(client.close)
     if parent.used:client._endpoint.http_session._manager.connection_from_url('http://127.0.0.1:1')
     return client
    return Mock()
  return FakeSession()
 def call(self):
  with patch('boto3.Session',side_effect=self.factory):return namespace['session_clients'](self.config)
 def test_unused_real_sdk_client_gets_keepalive_and_single_attempt(self):
  session,client,s3,identity=self.call();options=client._endpoint.http_session._socket_options
  idle=getattr(socket,'TCP_KEEPIDLE',getattr(socket,'TCP_KEEPALIVE',None))
  for setting in [(socket.SOL_SOCKET,socket.SO_KEEPALIVE,1),(socket.IPPROTO_TCP,idle,30),(socket.IPPROTO_TCP,socket.TCP_KEEPINTVL,10),(socket.IPPROTO_TCP,socket.TCP_KEEPCNT,5)]:self.assertIn(setting,options)
  self.assertEqual(client.meta.config.retries['total_max_attempts'],1);self.assertEqual(client.meta.config.read_timeout,900);self.assertEqual(client.meta.config.connect_timeout,7)
  self.assertEqual([x[0] for x in self.calls],['sts','lambda','s3'])
  s3_config=self.calls[-1][1]['config'];self.assertEqual(s3_config.s3,{'addressing_style':'path'});self.assertEqual(s3_config.retries,{'total_max_attempts':3,'mode':'standard'})
  self.assertFalse(client._endpoint.http_session._manager.pools)
 def test_wrong_account_stops_before_lambda_client(self):
  self.account='111111111111'
  with self.assertRaisesRegex(ValueError,'AWS_ACCOUNT_MISMATCH'):self.call()
  self.assertEqual([x[0] for x in self.calls],['sts'])
 def test_used_sdk_client_cannot_be_reconfigured(self):
  self.used=True
  with self.assertRaisesRegex(RuntimeError,'UNUSED_SUPPORTED_CLIENT'):self.call()
  self.assertEqual([x[0] for x in self.calls],['sts','lambda'])
if __name__=='__main__':unittest.main(verbosity=2)
