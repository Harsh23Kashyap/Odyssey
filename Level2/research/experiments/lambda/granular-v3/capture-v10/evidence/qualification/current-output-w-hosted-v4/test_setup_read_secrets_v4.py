import copy,datetime,importlib.util,json,unittest
from pathlib import Path
HERE=Path(__file__).parent;s=importlib.util.spec_from_file_location('secret_setup',HERE/'setup_read_secrets_v4.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
class Test(unittest.TestCase):
 def dt(self,h):return datetime.datetime(2026,11,6,h,tzinfo=datetime.timezone.utc)
 def url(self,h=10,ttl=3600):return 'https://example.invalid/?X-Amz-Date=20261106T'+str(h).zfill(2)+'0000Z&X-Amz-Expires='+str(ttl)
 def test_long_credentials_cannot_overstate_url_ttl(self):
  effective,url=m.effective_expiry(self.dt(15),[self.url(10),self.url(11)]);self.assertEqual(effective,self.dt(11));self.assertEqual(url,self.dt(11))
 def test_short_credentials_bound_url(self):
  effective,url=m.effective_expiry(self.dt(10),[self.url(10)]);self.assertEqual(effective,self.dt(10));self.assertEqual(url,self.dt(11))
 def test_missing_or_wrong_url_ttl_refused(self):
  for urls in ([],['https://example.invalid/'],[self.url(ttl=7200)]):
   with self.assertRaises(SystemExit):m.effective_expiry(self.dt(15),urls)
 def test_exact_contract_and_foreign_object_refusal(self):
  c=json.loads((HERE/'inputs-v4.json').read_bytes());m.validate_expected_contract(c);bad=copy.deepcopy(c);bad['objects']['source']['key']='foreign/key'
  with self.assertRaisesRegex(SystemExit,'EXACT_SIX'):m.validate_expected_contract(bad)
  bad=copy.deepcopy(c);del bad['objects']['fixture_W1000']
  with self.assertRaisesRegex(SystemExit,'EXACT_SIX'):m.validate_expected_contract(bad)

class ShortSessionTest(unittest.TestCase):
 def test_real_short_session_margin_and_versioned_receipt(self):self.assertEqual(m.MIN_REMAINING_SECONDS,600);self.assertEqual(m.RECEIPT.name,'read-secret-setup-v4.json')
