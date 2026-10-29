import sys
sys.dont_write_bytecode=True
import base64,copy,importlib.util,unittest
from pathlib import Path
import layers
HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('candidate_layer_roles',HERE/'candidate_worker_roles.py');role=importlib.util.module_from_spec(spec);spec.loader.exec_module(role)
ARN='arn:aws:lambda:us-west-1:356764711652:layer:qualified:1'
class Test(unittest.TestCase):
 def fixture(self):
  package='a'*64;expected={k:k for k in ('FunctionName','Runtime','Role','Handler','Timeout','MemorySize','Architectures','EphemeralStorage','Environment')};expected.update(MemorySize=1769,Layers=[ARN],CodeSha256=base64.b64encode(bytes.fromhex(package)).decode());actual=copy.deepcopy(expected);actual.update(Layers=[{'Arn':ARN,'CodeSize':42}],Version='1',State='Active',LastUpdateStatus='Successful');selected={'role':'output','package_sha256':package,'deployment':{'function_name':'f','version':'1','memory_mb':1769,'configuration':expected}};return actual,selected
 def test_raw_preserved_strict_validator_and_runtime_caller(self):
  actual,selected=self.fixture();before=copy.deepcopy(actual);role.verify_output_runtime_configuration(actual,selected);self.assertEqual(actual,before)
  class Client:
   def get_function_configuration(self,**kw):return actual
   def invoke(self,**kw):return kw
  result=role.invoke_selected(Client(),selected,payload=b'payload');self.assertEqual(result['Payload'],b'payload');self.assertEqual(actual,before)
 def test_layer_count_type_arn_duplicates_and_other_config_reject(self):
  for value in ([],[{'Arn':ARN},{'Arn':ARN}],['not-aws-dict'],[{}],[{'Arn':''}],[{'Arn':ARN+'wrong'}]):
   actual,selected=self.fixture();actual['Layers']=value
   with self.assertRaises(ValueError):role.verify_output_runtime_configuration(actual,selected)
  actual,selected=self.fixture();actual['Timeout']='different'
  with self.assertRaisesRegex(ValueError,'LIVE_CONFIGURATION_MISMATCH'):role.verify_output_runtime_configuration(actual,selected)
 def test_persisted_raw_expected_configuration_boundary(self):
  actual,selected=self.fixture();selected['deployment']['configuration']['Layers']=copy.deepcopy(actual['Layers']);role.verify_output_runtime_configuration(actual,selected)
if __name__=='__main__':unittest.main()
