"""Actual local fullGET proof path, backed by saved nonreserve protocol bytes/FakeS3."""
from pathlib import Path
import copy,importlib.util,json,shutil,unittest
from unittest.mock import patch
HERE=Path(__file__).resolve().parent;ROOT=next(p for p in HERE.parents if (p/'python/controller.py').is_file())
def load(name,path):
 spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
d=load('v10_machine_proofs_tested',HERE/'run_bounded_readiness.py')
fixtures=load('v10_actual_protocol_fixtures',ROOT/'evidence/qualification/partial-audit-continuation-v1/bounded-readiness-driver-v9/test_two_cell_actual_auto_proof.py')
class WorkerMachineProof(unittest.TestCase):
 def test_real_local_fullget_audit_report_valid_and_blobs_or_tampering_rejected(self):
  fixture=fixtures.ActualTwoCellBatchTests();fixture.setUp()
  try:
   p=fixture.root/'python/archive_auditor_binding.json';shutil.copyfile(ROOT/'python/archive_auditor_binding.json',p)
   report=fixtures.tool.audit_plan(fixture.root,fixture.plan,fixtures.SavedResultAudit(),fixture.binding,fixture.fake_s3,fixture.output_dir);report['audit_client_sha256']=d.ARCHIVE_CLIENT_SHA256
   class Controller:
    @staticmethod
    def ledger_path(root,block):return Path(root)/('evidence/raw/'+block+'.jsonl')
    @staticmethod
    def read_records(path):return [json.loads(line) for line in Path(path).read_bytes().splitlines() if line]
   analysis=Controller.read_records(fixture.analysis_path)
   with patch.object(d,'RECOVERY_WORKER_ID',fixture.query_ids[0]):
    d.validate_worker_recovery_audit(fixture.root,Controller,analysis,report)
    for variant in ('blob','missing-session','false-client','duplicate-query','bad-object-hash'):
     with self.subTest(variant=variant):
      changed=copy.deepcopy(report)
      if variant=='blob':changed={'status':'SYNTHETIC_FULLGET_PROOF'}
      if variant=='missing-session':changed['sessions']=[]
      if variant=='false-client':changed['audit_client_sha256']='wrong'
      if variant=='duplicate-query':changed['query_ids'].append(changed['query_ids'][0])
      if variant=='bad-object-hash':
       saved=fixture.root/changed['sessions'][0]['proof_path'];value=json.loads(saved.read_bytes());value['compatibility_validation_material']['objects'][0]['sha256']='0'*64;saved.write_text(json.dumps(value));changed['sessions'][0]['proof_sha256']=d.sha256(saved);changed['sessions'][0]['compatibility_validation_material']=value['compatibility_validation_material']
      with self.assertRaises(d.DriverError):d.validate_worker_recovery_audit(fixture.root,Controller,analysis,changed)
  finally:fixture.tearDown()
 def test_original_root_reconciled_schema_valid_without_fabricated_http(self):
  fixture=fixtures.ActualTwoCellBatchTests();fixture.setUp()
  try:
   raw=(ROOT/'evidence/qualification/in-region-archive-auditor-v1/deploy-stage-v1/analysis-ledger.jsonl').read_bytes();prefix=[];terminal=None
   for line in raw.splitlines(keepends=True):
    prefix.append(line);row=json.loads(line)
    if row.get('record_type')=='OUTCOME' and row.get('attempt_id')==fixture.sid:terminal=row;break
   self.assertIsNotNone(terminal);fixture.analysis_path.write_bytes(b''.join(prefix))
   source=ROOT/terminal['evidence_path'];destination=fixture.root/terminal['evidence_path'];destination.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(source,destination)
   report=json.loads(destination.read_bytes())
   for proof in report['objects']:
    target=fixture.root/proof['path'];target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(ROOT/proof['path'],target)
   p=fixture.root/'python/archive_auditor_binding.json';shutil.copyfile(ROOT/'python/archive_auditor_binding.json',p)
   class Controller:
    @staticmethod
    def ledger_path(root,block):return Path(root)/('evidence/raw/'+block+'.jsonl')
    @staticmethod
    def read_records(path):return [json.loads(line) for line in Path(path).read_bytes().splitlines() if line]
   analysis=Controller.read_records(fixture.analysis_path)
   with patch.object(d,'RECOVERY_WORKER_ID',fixture.query_ids[0]):
    d.validate_worker_recovery_audit(fixture.root,Controller,analysis,report)
    self.assertNotIn('lambda_status_code',report)
    wrong=copy.deepcopy(report);wrong['source_manifest_sha256']='wrong'
    with self.assertRaises(d.DriverError):d.validate_worker_recovery_audit(fixture.root,Controller,analysis,wrong)
  finally:fixture.tearDown()
if __name__=='__main__':unittest.main()
