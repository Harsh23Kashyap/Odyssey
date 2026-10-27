from pathlib import Path
import importlib.util,json,tempfile,unittest,ast
from unittest.mock import Mock,patch
ROOT=next(p for p in Path(__file__).resolve().parents if (p/'python/controller.py').is_file());PATH=ROOT/'evidence/qualification/partial-audit-continuation-v1/auto-terminal-readiness-v2/audit_auto_terminal_sessions.py'
S=importlib.util.spec_from_file_location('profile_auditor_tested',PATH);tool=importlib.util.module_from_spec(S);S.loader.exec_module(tool)
class ConfiguredProfile(unittest.TestCase):
 def setup_root(self,root,profile='edinburgh-shyam'):
  p=root/'config/campaign.json';p.parent.mkdir();p.write_text(json.dumps({'aws':{'profile':profile,'account':'356764711652','region':'us-west-1'}}))
 def test_explicit_session_ignores_wrong_default_profile(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);self.setup_root(root);boto=Mock();boto.client.side_effect=AssertionError('ambient default client forbidden');session=Mock();sts=Mock();sts.get_caller_identity.return_value={'Account':'356764711652'};s3=Mock();session.client.side_effect=lambda name,**kw:sts if name=='sts' else s3;boto.Session.return_value=session
   with patch.dict('os.environ',{'AWS_PROFILE':'wrong-default-account'}):self.assertIs(tool.configured_s3_client(root,{'region':'us-west-1'},boto),s3)
   boto.Session.assert_called_once_with(profile_name='edinburgh-shyam',region_name='us-west-1');boto.client.assert_not_called();s3.get_object.assert_not_called();self.assertEqual([c.args[0] for c in session.client.call_args_list],['sts','s3'])
 def test_wrong_account_stops_before_s3_client_or_get(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);self.setup_root(root);boto=Mock();session=boto.Session.return_value;session.client.return_value.get_caller_identity.return_value={'Account':'000000000000'}
   with self.assertRaisesRegex(tool.TerminalAuditError,'ACCOUNT_MISMATCH'):tool.configured_s3_client(root,{'region':'us-west-1'},boto)
   self.assertEqual([c.args[0] for c in session.client.call_args_list],['sts']);session.client.return_value.get_object.assert_not_called();boto.client.assert_not_called()
 def test_missing_profile_or_wrong_region_never_creates_session(self):
  for profile,region in ((None,'us-west-1'),('','us-west-1'),('edinburgh-shyam','us-east-1')):
   with self.subTest(profile=profile,region=region),tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp);self.setup_root(root,profile);boto=Mock()
    with self.assertRaises(tool.TerminalAuditError):tool.configured_s3_client(root,{'region':region},boto)
    boto.Session.assert_not_called();boto.client.assert_not_called()
 def test_actual_cli_uses_configured_factory_not_default_boto_client(self):
  tree=ast.parse(PATH.read_text());cli=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='cli');calls=[n for n in ast.walk(cli) if isinstance(n,ast.Call)]
  self.assertEqual(sum(isinstance(n.func,ast.Name) and n.func.id=='configured_s3_client' for n in calls),1)
  self.assertFalse(any(isinstance(n.func,ast.Attribute) and isinstance(n.func.value,ast.Name) and n.func.value.id=='boto3' and n.func.attr=='client' for n in calls))
if __name__=='__main__':unittest.main()
