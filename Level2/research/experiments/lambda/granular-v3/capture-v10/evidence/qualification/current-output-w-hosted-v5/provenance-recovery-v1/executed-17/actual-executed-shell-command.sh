cat >/tmp/prepare_W_v5_setup.py <<'PY'
from pathlib import Path
import sys,os,json,hashlib,importlib.util
C=Path('Level2/research/experiments/lambda/granular-v3/capture-v10').resolve();sys.path.insert(0,str(C/'python'));import actions
N=C/'evidence/qualification/current-output-w-hosted-v5';O=C/'evidence/qualification/current-output-w-hosted-v4'
def ref(p):return {'path':str(p.relative_to(C)),'bytes':p.stat().st_size,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()}
def f(r):
 s=(O/'setup_read_secrets_v4.py').read_text().replace('inputs-v4.json','inputs-v5.json').replace('read-secret-setup-v4.json','read-secret-setup-v5.json').replace('CURRENT_OUTPUT_W_V4_BUILD','CURRENT_OUTPUT_W_V5_BUILD');p=N/'setup_read_secrets_v5.py';p.write_text(s)
 t='''import importlib.util,json,unittest
from pathlib import Path
HERE=Path(__file__).resolve().parent
s=importlib.util.spec_from_file_location('W5setup',HERE/'setup_read_secrets_v5.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
class Setup(unittest.TestCase):
 def test_actual_v5_contract_six_objects_validate_without_network(self):m.validate_expected_contract(json.loads((HERE/'inputs-v5.json').read_bytes()));self.assertEqual(m.URL_SECONDS,3600);self.assertEqual(m.MIN_REMAINING_SECONDS,600);self.assertEqual(m.RECEIPT,HERE/'read-secret-setup-v5.json')
 def test_changed_source_object_refuses(self):
  c=json.loads((HERE/'inputs-v5.json').read_bytes());c['objects']['source']['sha256']='0'*64
  with self.assertRaisesRegex(SystemExit,'EXACT_SIX_CONTRACT_OBJECTS_REQUIRED'):m.validate_expected_contract(c)
 def test_only_three_versioned_substitutions_from_preserved_v4(self):
  old=(HERE.parent/'current-output-w-hosted-v4/setup_read_secrets_v4.py').read_text();self.assertEqual((HERE/'setup_read_secrets_v5.py').read_text(),old.replace('inputs-v4.json','inputs-v5.json').replace('read-secret-setup-v4.json','read-secret-setup-v5.json').replace('CURRENT_OUTPUT_W_V4_BUILD','CURRENT_OUTPUT_W_V5_BUILD'))
if __name__=='__main__':unittest.main()
''';(N/'test_setup_v5.py').write_text(t);actions.subprocess_checked([sys.executable,'-B',str(N/'test_setup_v5.py')],C,r,name='setup-contract-tests',env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1'})
 draft=N/'root-execution-review-DRAFT-v1.json';audit=N/'recursive-contract-and-review-sparse-audit-v1.json';(r/'prior-draft.json').write_bytes(draft.read_bytes());(r/'prior-audit.json').write_bytes(audit.read_bytes());d=json.loads(draft.read_bytes());a=json.loads(audit.read_bytes());rows={x['path']:x for x in d['files']}
 for p in (N/'setup_read_secrets_v5.py',N/'test_setup_v5.py'):rows[str(p.relative_to(C))]=ref(p)
 a['files']=d['files']=sorted(rows.values(),key=lambda x:x['path']);a['count']=len(rows)
 for row in d['files']:
  p=C/row['path'];assert p.stat().st_size==row['bytes']and hashlib.sha256(p.read_bytes()).hexdigest()==row['sha256']
 audit.write_text(json.dumps(a,indent=2,sort_keys=True)+'\n');d.update(prior_preflight_failed_source_commit='9b03d7a34000a46e0071b1e839dd2ef4f9bac3ad',reviewed_against_failed_run='42251752090',prior_failure_stage='LIB_TEST_COMPILE_MISSING_REFERENCE_JSON_AFTER_BOOTSTRAP_BUILD_SUCCESS',secret_setup_sha256=ref(N/'setup_read_secrets_v5.py')['sha256'],secret_setup_allowed=False,all_recursive_contract_refs_audit_sha256=ref(audit)['sha256']);draft.write_text(json.dumps(d,indent=2,sort_keys=True)+'\n');return {'setup':ref(N/'setup_read_secrets_v5.py'),'draft':ref(draft),'audit':ref(audit),'refs':len(rows),'tests':3,'cloud_calls':0}
print(actions.run_action(C,'prepare-and-test-W-v5-exact-six-object-secret-setup-copy',['prepare-setup-v5'],f,inputs=[],why='Version-only installer adaptation; validate actual new contract offline, preserve old draft/audit and receipts; no secrets/cloud mutation.'))
PY
python3 -B /tmp/prepare_W_v5_setup.py