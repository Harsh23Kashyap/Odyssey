import base64
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from worker_roles import (load_output_role, select_worker_role,
                          verify_output_runtime_configuration, invoke_selected)

ROOT = Path(__file__).resolve().parents[4]
WORKLOADS = json.loads((ROOT / 'config/workloads.json').read_text())


def sha(data):
    return hashlib.sha256(data).hexdigest()


def put(root, rel, data):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return sha(data)


def make_role(root, *, status='QUALIFIED_OUTPUT_ONLY', main_identity=None, bad_function=False,
              wrong_catalog=False, symlink=False, duplicate_fixture=False, unversioned_fixture=False):
    root.mkdir(parents=True, exist_ok=True)
    campaign_bytes = (ROOT / 'config/campaign.json').read_bytes()
    campaign = json.loads(campaign_bytes)
    put(root, 'config/campaign.json', campaign_bytes)
    put(root, 'config/dataset-manifest.json', (ROOT / 'config/dataset-manifest.json').read_bytes())
    workload_bytes = (ROOT / 'config/workloads.json').read_bytes()
    put(root, 'config/workloads.json', workload_bytes)
    config = {'aws': {'account': campaign['aws']['account'], 'region': campaign['aws']['region'],
                      'function_prefix':campaign['aws']['function_prefix'], 'bucket':campaign['aws']['bucket'],
                      'artifact_prefix':campaign['aws']['artifact_prefix']}}
    package_sha = put(root, 'roles/output/worker.zip', b'output-package')
    source_sha = put(root, 'roles/output/source-freeze.json', b'{"artifacts":[]}')
    recipe_sha = put(root, 'roles/output/build-recipe.json', b'{"command":"cargo lambda build"}')
    build_doc = {'source_freeze_sha256': source_sha, 'package_sha256': package_sha, 'telemetry_layer_sha256':None}
    build_sha = put(root, 'roles/output/build-manifest.json', json.dumps(build_doc).encode())
    output_cells = WORKLOADS['output_cells']
    catalog_rows = []
    for cell in output_cells:
        row = {'cell_id': cell['cell_id'], 'format': cell['format'], 'row_count': cell['row_count'],
               'scale_factor': cell['scale_factor'], 'memory_mb': cell['memory_mb'],
               'target_partitions': cell['target_partitions'], 'fixture_id': f"W{cell['row_count']}"}
        catalog_rows.append(row)
    if wrong_catalog:
        catalog_rows[-1]['cell_id'] = 'operator-cell'
    catalog_sha = put(root, 'roles/output/catalog.json', json.dumps({'status':'ARCHIVED_VERIFIED', 'role':'output', 'cells':catalog_rows}).encode())
    fixture_manifest_path = ROOT / 'evidence/qualification/output-fixture-preparation-v1/actual-fixtures-r3/manifest.json'
    fixture_manifest_bytes = fixture_manifest_path.read_bytes()
    fixture_manifest = json.loads(fixture_manifest_bytes)
    fixture_manifest_sha = put(root, 'evidence/qualification/output-fixture-preparation-v1/actual-fixtures-r3/manifest.json', fixture_manifest_bytes)
    publisher_path = ROOT / 'evidence/qualification/fixture-archive-publisher-v2/publish_fixtures.py'
    put(root, 'evidence/qualification/fixture-archive-publisher-v2/publish_fixtures.py', publisher_path.read_bytes())
    publisher_sha = sha(publisher_path.read_bytes())
    config_sha = sha(campaign_bytes)
    fixture_rows=[]
    for prepared in fixture_manifest['fixtures']:
        key = config['aws']['artifact_prefix'].rstrip('/') + '/output-fixtures/sha256/' + prepared['artifact_sha256']
        version_id = None if unversioned_fixture else 'fixture-v1'
        mode = 'UNVERSIONED_CONTENT_ADDRESSED' if unversioned_fixture else 'VERSION_PINNED'
        state = 'UNVERSIONED' if unversioned_fixture else 'VERSIONED'
        etag = 'etag-' + prepared['identity']
        mutation_limit = ('Replacement remains technically possible; every fetch requires IfMatch and complete byte SHA256/length validation.'
                          if unversioned_fixture else None)
        body={'status':'FULL_OBJECT_GET_SHA256_MATCH','bucket':config['aws']['bucket'],'key':key,
              'version_id':version_id,'etag':etag,'version_state':state,'storage_identity_mode':mode,
              'http_status':200,'complete_get':True,'bytes':prepared['artifact_bytes'],'sha256':prepared['artifact_sha256'],
              'manifest_sha256':fixture_manifest_sha,'publisher_sha256':publisher_sha,'configuration_sha256':config_sha,
              'mutation_limit':mutation_limit,'publication_precondition':'IfNoneMatch:*',
              'conditional_put_outcome':'ACKNOWLEDGED','put_error':None}
        receipt_rel=f'evidence/qualification/output-fixture-preparation-v1/receipts/{prepared["identity"]}.json'
        receipt_sha=put(root,receipt_rel,json.dumps(body).encode())
        row={k:prepared[k] for k in ('identity','row_count','format','artifact_bytes','artifact_sha256','schema','native_types',
             'logical_digest','logical_digest_sha256','sql_sha256','reference_sha256')}
        row.update({k:fixture_manifest['source_pins'][k] for k in ('dataset_manifest_sha256','workload_catalog_sha256')})
        row.update(bucket=config['aws']['bucket'],key=key,version_id=version_id,etag=etag,version_state=state,
                   storage_identity_mode=mode,archive_receipt_path=receipt_rel,archive_receipt_sha256=receipt_sha)
        fixture_rows.append(row)
    if duplicate_fixture:
        fixture_rows.append(dict(fixture_rows[0]))
    fixture_catalog_sha=put(root,'config/output-fixture-catalog.json',
        json.dumps({'schema_version':1,'status':'ARCHIVED_FULL_OBJECT_GET_VERIFIED',
        'manifest_path':'evidence/qualification/output-fixture-preparation-v1/actual-fixtures-r3/manifest.json',
        'manifest_sha256':fixture_manifest_sha,'source_pins':fixture_manifest['source_pins'],'fixtures':fixture_rows}).encode())
    memories = sorted({x['memory_mb'] for x in output_cells})
    functions=[]
    for memory in memories:
        name=f'out-g-m{memory}'
        code_sha = base64.b64encode(bytes.fromhex('b' * 64 if bad_function else package_sha)).decode()
        functions.append({'role':'output','telemetry_layer_sha256':None,'telemetry_layer_arn':None,'memory_mb':memory,'function_name':name,'version':'4',
            'package_sha256':package_sha,'source_freeze_sha256':source_sha,'build_manifest_sha256':build_sha,
            'configuration':{'FunctionName':name,'CodeSha256':code_sha,'Runtime':'provided.al2023',
                'Handler':'bootstrap','Role':f"arn:aws:iam::{config['aws']['account']}:role/output-role",'MemorySize':memory,
                'Timeout':900,'Architectures':['x86_64'],'EphemeralStorage':{'Size':10240},
                'Environment':{'Variables':{'BUILD_ID':package_sha,'CONFIG_ID':'config','DATA_ID':'data'}},'Layers':[]}})
    index_sha = put(root, 'roles/output/index.json', json.dumps({'role':'output','function_prefix':'out-g','telemetry_layer_sha256':None,'telemetry_layer_arn':None,'package_sha256':package_sha,
       'source_freeze_sha256':source_sha,'build_manifest_sha256':build_sha,'catalog_sha256':catalog_sha,'fixture_catalog_sha256':fixture_catalog_sha,
       'account':config['aws']['account'],'region':config['aws']['region'],'functions':functions}).encode())
    receipt_sha = put(root, 'roles/output/qualification.json', json.dumps({'status':'OUTPUT_ROLE_QUALIFICATION_PASSED',
        'package_sha256':package_sha,'catalog_sha256':catalog_sha,'fixture_catalog_sha256':fixture_catalog_sha,
        'build_manifest_sha256':build_sha,'index_sha256':index_sha,'source_freeze_sha256':source_sha,
        'main_identity':main_identity or {'source_freeze_sha256':'c'*64,'build_manifest_sha256':'d'*64,'worker_package_sha256':'e'*64,'telemetry_layer_sha256':None,'telemetry_layer_arn':None},
        'telemetry_layer_sha256':None,'telemetry_layer_arn':None,
        'function_prefix':'out-g','telemetry_layer_sha256':None,'telemetry_layer_arn':None,'account':config['aws']['account'],'region':config['aws']['region']}).encode())
    manifest={'schema_version':1,'status':status,'role':'output',
        'scope':{'kind':'output_fixture_cells_only','cells':sorted(x['cell_id'] for x in output_cells)},
        'main_identity':main_identity or {'source_freeze_sha256':'c'*64,'build_manifest_sha256':'d'*64,'worker_package_sha256':'e'*64,'telemetry_layer_sha256':None,'telemetry_layer_arn':None},
        'telemetry_layer_sha256':None,'telemetry_layer_arn':None,
        'function_prefix':'out-g',
        'source_freeze_path':'roles/output/source-freeze.json','source_freeze_sha256':source_sha,
        'build_manifest_path':'roles/output/build-manifest.json','build_manifest_sha256':build_sha,
        'build_recipe_path':'roles/output/build-recipe.json','build_recipe_sha256':recipe_sha,
        'package_path':'roles/output/worker.zip','package_sha256':package_sha,
        'catalog_path':'roles/output/catalog.json','catalog_sha256':catalog_sha,
        'fixture_catalog_path':'config/output-fixture-catalog.json',
        'fixture_catalog_sha256':fixture_catalog_sha,
        'index_path':'roles/output/index.json','index_sha256':index_sha,
        'qualification_receipt_path':'roles/output/qualification.json','qualification_receipt_sha256':receipt_sha,
        'account':config['aws']['account'],'region':config['aws']['region']}
    manifest_path=root/'roles/output/role-manifest.json'; manifest_path.parent.mkdir(parents=True,exist_ok=True)
    manifest_path.write_text(json.dumps(manifest))
    if symlink:
        manifest_path.unlink(); manifest_path.symlink_to(root/'roles/output/role-manifest-real.json')
        (root/'roles/output/role-manifest-real.json').write_text(json.dumps(manifest))
    return config, Path('roles/output/role-manifest.json'), manifest


class FakeLambdaClient:
    def __init__(self, configs):
        self.configs = configs
        self.calls = []
    def get_function_configuration(self, *, FunctionName, Qualifier):
        self.calls.append(('get', FunctionName, Qualifier))
        return self.configs[FunctionName]
    def invoke(self, **kwargs):
        self.calls.append(('invoke', kwargs['FunctionName'], kwargs['Qualifier']))
        return {'StatusCode': 200}


class WorkerRoleTests(unittest.TestCase):
    def test_put_error_receipt_binding_rejects_inconsistent_ack_and_accepts_bounded_unknown(self):
        from worker_roles import _put_error_valid
        self.assertTrue(_put_error_valid({'conditional_put_outcome':'ACKNOWLEDGED','put_error':None}))
        self.assertFalse(_put_error_valid({'conditional_put_outcome':'ACKNOWLEDGED',
                                           'put_error':{'error_class':'ReadTimeoutError',
                                                        'error_code':None,'http_status':None}}))
        self.assertTrue(_put_error_valid({'conditional_put_outcome':'PUT_ACK_UNKNOWN_RECONCILED_BY_FULL_GET',
                                          'put_error':{'error_class':'ReadTimeoutError',
                                                       'error_code':None,'http_status':None}}))
        self.assertFalse(_put_error_valid({'conditional_put_outcome':'PUT_ACK_UNKNOWN_RECONCILED_BY_FULL_GET',
                                           'put_error':None}))

    def test_output_cells_select_only_output_role_and_binding(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); config,path,role_manifest=make_role(root)
            role=load_output_role(root,config,path,main_identity=role_manifest['main_identity'])
            main={1769:{'function_name':'main-m1769','version':'2','package_sha256':'1'*64},
                  10240:{'function_name':'main-m10240','version':'2','package_sha256':'1'*64}}
            cell=next(x for x in WORKLOADS['output_cells'] if x['cell_id']=='Wparquet-10000-m1769')
            selected=select_worker_role(cell,WORKLOADS,main,role)
            self.assertEqual(selected['role'],'output')
            self.assertEqual(selected['deployment']['function_name'],'out-g-m1769')
            self.assertEqual(selected['package_sha256'],role_manifest['package_sha256'])
            self.assertEqual(selected['fixture']['version_id'],'fixture-v1')
            actual=dict(selected['deployment']['configuration'],Version='4',State='Active',LastUpdateStatus='Successful')
            self.assertTrue(verify_output_runtime_configuration(actual,selected))
            sdk=FakeLambdaClient({selected['deployment']['function_name']:actual})
            self.assertEqual(invoke_selected(sdk,selected)['StatusCode'],200)
            self.assertEqual(sdk.calls,[('get','out-g-m1769','4'),('invoke','out-g-m1769','4')])
            actual['CodeSha256']=base64.b64encode(bytes.fromhex('1'*64)).decode()
            with self.assertRaisesRegex(ValueError,'OUTPUT_ROLE_LIVE_CONFIGURATION_MISMATCH'):
                verify_output_runtime_configuration(actual,selected)
            sdk.configs[selected['deployment']['function_name']]=actual
            sdk.calls.clear()
            with self.assertRaisesRegex(ValueError,'OUTPUT_ROLE_LIVE_CONFIGURATION_MISMATCH'):
                invoke_selected(sdk,selected)
            self.assertEqual([call[0] for call in sdk.calls],['get'])
            expected=selected['deployment']['configuration']
            for key,bad_value in [('Timeout',899),('MemorySize',10240),
                                  ('Environment',{'Variables':{'BUILD_ID':'wrong'}}),
                                  ('EphemeralStorage',{'Size':512})]:
                malformed=dict(expected,Version='4',State='Active',LastUpdateStatus='Successful')
                malformed[key]=bad_value
                sdk.configs[selected['deployment']['function_name']]=malformed
                sdk.calls.clear()
                with self.assertRaisesRegex(ValueError,'OUTPUT_ROLE_LIVE_CONFIGURATION_MISMATCH'):
                    invoke_selected(sdk,selected)
                self.assertEqual([call[0] for call in sdk.calls],['get'])

    def test_every_nonoutput_template_stays_on_main_role(self):
        main={1769:{'function_name':'main-m1769','version':'2','package_sha256':'1'*64},
              10240:{'function_name':'main-m10240','version':'2','package_sha256':'1'*64}}
        for operator in WORKLOADS['operator_templates']:
            cell={'cell_id':operator['template_id']+'-sf1-m1769-n1','query':operator['template_id'],
                  'memory_mb':1769,'scale_factor':1,'target_partitions':1}
            chosen=select_worker_role(cell,WORKLOADS,main,None)
            self.assertEqual(chosen['role'],'main')
            self.assertEqual(chosen['deployment'],main[1769])
        ordinary={'cell_id':'Q1-sf1-m1769-n1','memory_mb':1769}
        self.assertEqual(select_worker_role(ordinary,WORKLOADS,main,None)['role'],'main')


    def test_all_twelve_output_cells_and_all_operator_cells_route_by_catalog_membership(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); config,path,manifest=make_role(root)
            role=load_output_role(root,config,path,main_identity=manifest['main_identity'])
            main={1769:{'function_name':'main-m1769','version':'2','package_sha256':'1'*64},
                  10240:{'function_name':'main-m10240','version':'2','package_sha256':'1'*64}}
            for cell in WORKLOADS['output_cells']:
                self.assertEqual(select_worker_role(cell,WORKLOADS,main,role)['role'],'output')
            for cell in WORKLOADS['operator_cells']:
                self.assertEqual(select_worker_role(cell,WORKLOADS,main,role)['role'],'main')

    def test_output_fails_closed_without_qualified_role(self):
        cell=WORKLOADS['output_cells'][0]
        main={cell['memory_mb']:{'function_name':'main','version':'1','package_sha256':'1'*64}}
        with self.assertRaisesRegex(ValueError,'OUTPUT_ROLE_NOT_QUALIFIED'):
            select_worker_role(cell,WORKLOADS,main,None)
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); config,path,manifest=make_role(root,status='PENDING_OUTPUT_ROLE_QUALIFICATION')
            with self.assertRaisesRegex(ValueError,'OUTPUT_ROLE_NOT_QUALIFIED'):
                load_output_role(root,config,path,main_identity=manifest['main_identity'])


    def test_literal_pending_sidecar_has_complete_schema_and_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            pending=json.loads((ROOT/'evidence/qualification/output-only-deployment-v2/output-role.json').read_text())
            target=root/'evidence/qualification/output-only-deployment-v2/output-role.json'
            target.parent.mkdir(parents=True,exist_ok=True); target.write_text(json.dumps(pending))
            config={'aws':{'account':pending['account'],'region':pending['region'],'function_prefix':'main'}}
            with self.assertRaisesRegex(ValueError,'OUTPUT_ROLE_NOT_QUALIFIED'):
                load_output_role(root,config,Path('evidence/qualification/output-only-deployment-v2/output-role.json'),
                                 main_identity=pending['main_identity'])

    def test_output_role_requires_exact_main_identity(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); config,path,manifest=make_role(root)
            different=dict(manifest['main_identity'],worker_package_sha256='f'*64)
            with self.assertRaisesRegex(ValueError,'OUTPUT_ROLE_MAIN_IDENTITY_MISMATCH'):
                load_output_role(root,config,path,main_identity=different)

    def test_output_role_rejects_mixed_package_configuration(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); config,path,manifest=make_role(root,bad_function=True)
            with self.assertRaisesRegex(ValueError,'OUTPUT_ROLE_CONFIGURATION_MISMATCH'):
                load_output_role(root,config,path,main_identity=manifest['main_identity'])


    def test_output_role_rejects_duplicate_fixture_catalog_identity(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); config,path,manifest=make_role(root,duplicate_fixture=True)
            with self.assertRaisesRegex(ValueError,'OUTPUT_ROLE_FIXTURE_CATALOG_COVERAGE'):
                load_output_role(root,config,path,main_identity=manifest['main_identity'])

    def test_output_role_accepts_only_explicit_etag_guarded_unversioned_archive(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); config,path,manifest=make_role(root,unversioned_fixture=True)
            role=load_output_role(root,config,path,main_identity=manifest['main_identity'])
            self.assertEqual(set(role['fixture_catalog']),{'W1000','W10000','W100000'})
            for fixture in role['fixture_catalog'].values():
                self.assertEqual(fixture['storage_identity_mode'],'UNVERSIONED_CONTENT_ADDRESSED')
                self.assertEqual(fixture['version_state'],'UNVERSIONED')
                self.assertIsNone(fixture['version_id'])
                self.assertTrue(fixture['etag'])

    def test_output_role_rejects_wrong_catalog_scope(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); config,path,manifest=make_role(root,wrong_catalog=True)
            with self.assertRaisesRegex(ValueError,'OUTPUT_ROLE_CATALOG_CELL_SET_MISMATCH'):
                load_output_role(root,config,path,main_identity=manifest['main_identity'])

    def test_output_role_rejects_manifest_symlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); config,path,manifest=make_role(root,symlink=True)
            with self.assertRaisesRegex(ValueError,'OUTPUT_ROLE_MANIFEST_SYMLINK'):
                load_output_role(root,config,path,main_identity=manifest['main_identity'])


if __name__ == '__main__':
    unittest.main()
