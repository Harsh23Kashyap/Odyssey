import hashlib,importlib.util,io,json,os,tarfile,tempfile,types,unittest
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).parent;s=importlib.util.spec_from_file_location('W_reuse',HERE/'qualify_existing_W_v2.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
class Reuse(unittest.TestCase):
 def test_qualification_mount_matches_actual_compat_sources_frontdoor(self):
  with tempfile.TemporaryDirectory()as td:
   stage=Path(td).resolve();commands=[]
   def restore(stage,artifact,c):
    for name in ('results','tools','source','binaries'):(stage/name).mkdir()
    (stage/'source/SOURCE-CANDIDATE-MANIFEST.json').write_text('{}');(stage/'binaries/bootstrap').write_bytes(b'synthetic-worker');(stage/'image').write_bytes(b'image');(stage/'overlay').write_bytes(b'overlay')
   def checked(args,cwd,logs,name,*a,**kw):
    commands.append(args)
    if name=='tls-setup':Path(args[args.index('-keyout')+1]).write_bytes(b'synthetic-private-test-key');Path(args[args.index('-out')+1]).write_bytes(b'synthetic-public-cert')
    if name=='functional-W-matrix':(stage/'results/fixture/summary.json').write_text(json.dumps({'status':'SUCCESS','positive_cases':6,'negative_cases':5,'lambda_memory_qualification':False}))
   c={'objects':{n:{'filename':n,'bytes':len(n),'sha256':hashlib.sha256(n.encode()).hexdigest()}for n in ('image','overlay')},'control_refs':{'runtime_stager':{}},'overlay_manifest_ref':{},'image_id':'sha256:synthetic','_original_parent':{'run_id':'42231803352'},'_reuse_contract_sha256':'a'*64,'_reuse_review_sha256':'b'*64};c['objects']['python_overlay']=c['objects'].pop('overlay')
   stager=types.SimpleNamespace(extract_overlay_tar=lambda archive,out,manifest:out.mkdir())
   with patch.object(m,'restore_handoff',restore),patch.object(m,'checked',checked),patch.object(m,'load',return_value=stager),patch.object(m,'pin',return_value=stage/'overlay'),patch.object(m.subprocess,'run',return_value=types.SimpleNamespace(returncode=0)),patch.dict(os.environ,{'GITHUB_RUN_ID':'NEW-QUALIFICATION','GITHUB_RUN_ATTEMPT':'1','GITHUB_SHA':'new-head'}):m.execute_qualification(stage,stage,c,9999999999,stage/'artifact')
   cmd=next(x for x in commands if '/tools/fixture_runner.py'in x);self.assertIn('type=bind,src='+str(stage/'source')+',dst=/sources,readonly',cmd);self.assertIn('PYTHONPATH=/sources/python',cmd);self.assertEqual(cmd[cmd.index('--source-root')+1],'/sources');self.assertNotIn('PYTHONPATH=/source/python',cmd);self.assertNotIn('--source-root /source',' '.join(cmd).replace('--source-root /sources',''))
   terminal=json.loads((stage/'results/terminal.json').read_bytes());self.assertEqual(terminal['original_build_parent']['run_id'],'42231803352');self.assertEqual(terminal['qualification_execution']['run_id'],'NEW-QUALIFICATION');self.assertFalse(terminal['native_rebuilt']);self.assertFalse((stage/'private-tls').exists())
 def handoff(self,stage,parent,inner_parent=None):
  rows=[];bodies={'binaries/telemetry-extension':b'helper','binaries/telemetry-limit-launcher':b'launcher','results/telemetry-layer.zip':b'layer'}
  for name,data in bodies.items():rows.append({'path':name,'bytes':len(data),'sha256':hashlib.sha256(data).hexdigest(),'mode':0o755})
  manifest=dict(inner_parent or parent,rows=rows);raw=m.enc(manifest);artifact=stage/'artifact';artifact.mkdir();archive=artifact/'build-fixture-handoff.tar.gz'
  with tarfile.open(archive,'w:gz')as tf:
   h=tarfile.TarInfo('handoff-manifest.json');h.size=len(raw);tf.addfile(h,io.BytesIO(raw))
   for row in rows:
    h=tarfile.TarInfo(row['path']);h.size=row['bytes'];tf.addfile(h,io.BytesIO(bodies[row['path']]))
  receipt=dict(parent,archive_bytes=archive.stat().st_size,archive_sha256=m.digest(archive),manifest_sha256=hashlib.sha256(raw).hexdigest());(artifact/'handoff.json').write_bytes(m.enc(receipt));return artifact
 def test_original_parent_is_preserved_not_spoofed_to_new_job(self):
  with tempfile.TemporaryDirectory()as td:
   r=Path(td).resolve();parent={'run_id':'42231803352','run_attempt':'1','head_sha':'original-build-head','contract_sha256':'a'*64,'root_review_sha256':'b'*64};artifact=self.handoff(r,parent);stage=r/'stage';stage.mkdir()
   with patch.object(m,'HELPER',hashlib.sha256(b'helper').hexdigest()),patch.object(m,'LAUNCHER',hashlib.sha256(b'launcher').hexdigest()),patch.object(m,'LAYER',hashlib.sha256(b'layer').hexdigest()),patch.dict(os.environ,{'GITHUB_RUN_ID':'different-new-run'}):m.restore_handoff(stage,artifact,{'_original_parent':parent,'objects':{'image':{'filename':'image'},'python_overlay':{'filename':'overlay'}}});self.assertEqual(os.environ['GITHUB_RUN_ID'],'different-new-run')
   self.assertEqual(json.loads((stage/'results/handoff-verification.json').read_bytes())['run_id'],parent['run_id'])
 def test_changed_inner_original_parent_refused(self):
  with tempfile.TemporaryDirectory()as td:
   r=Path(td).resolve();parent={'run_id':'original'};artifact=self.handoff(r,parent,{'run_id':'wrong'});stage=r/'stage';stage.mkdir()
   with self.assertRaisesRegex(m.Refused,'INNER_HANDOFF_ORIGINAL_PARENT_BINDING'):m.restore_handoff(stage,artifact,{'_original_parent':parent,'objects':{'image':{'filename':'image'},'python_overlay':{'filename':'overlay'}}})
 def test_qualifier_has_no_build_entrypoint(self):
  self.assertFalse(hasattr(m,'execute_build'));self.assertFalse(hasattr(m,'restore_tools'));self.assertFalse(hasattr(m,'materialize'))

 def test_optional_raw_archive_retention_full_get_hash(self):
  with tempfile.TemporaryDirectory()as td:
   r=Path(td).resolve();archive=r/'raw.zip';archive.write_bytes(b'known-full-raw-archive');results=r/'results';results.mkdir();c={'artifact':{'bytes':archive.stat().st_size,'sha256':m.digest(archive)},'archive_s3_key':'campaigns/lambda-granular-v3-capture-r10/qualification/current-output-W-build-results/run-42231803352/artifact-13512313460.zip'}
   def fake(argv,url,cap,deadline,consume,header_path=None):
    if '--upload-file'in argv:consume(b'HTTP/1.1 200 OK\r\nETag: "synthetic"\r\n');return 41
    header_path.write_bytes(b'HTTP/1.1 200 OK\r\nETag: "synthetic"\r\nx-amz-request-id: actual-get-request\r\nx-amz-id-2: actual-extended-id\r\n');consume(archive.read_bytes());return archive.stat().st_size
   with patch.object(m,'scoped_archive_urls',return_value=['synthetic-put','synthetic-get']),patch.object(m,'bounded_curl',side_effect=fake),patch.object(m,'effective_archive_expiry',return_value=m.time.time()+900):proof=m.preserve_original_archive(archive,c,results,9999999999)
   self.assertTrue(proof['full_get_verified']);self.assertEqual(proof['remote']['full_get']['sha256'],m.digest(archive));self.assertEqual(proof['put_condition'],'If-None-Match:*');self.assertEqual(proof['put_attempts'],1)
 def test_optional_url_scope_refuses_foreign_key_without_network(self):
  with self.assertRaisesRegex(m.Refused,'EXACT_ORIGINAL_BUILD_RETENTION_KEY'):m.scoped_archive_urls({'archive_s3_key':'foreign-key'})


 def test_observed_GET_ETag_mismatch_refuses_despite_correct_body(self):
  with tempfile.TemporaryDirectory()as td:
   r=Path(td).resolve();archive=r/'raw.zip';archive.write_bytes(b'full-body');results=r/'results';results.mkdir();c={'artifact':{'bytes':archive.stat().st_size,'sha256':m.digest(archive)},'archive_s3_key':'synthetic-reviewed-key'}
   def fake(argv,url,cap,deadline,consume,header_path=None):
    if '--upload-file'in argv:consume(b'HTTP/1.1 200 OK\r\nETag: "PUT-etag"\r\n');return 40
    header_path.write_bytes(b'HTTP/1.1 200 OK\r\nETag: "DIFFERENT-GET-etag"\r\nx-amz-request-id: actual-get\r\nx-amz-id-2: actual-extended\r\n');consume(archive.read_bytes());return archive.stat().st_size
   with patch.object(m,'scoped_archive_urls',return_value=['put','get']),patch.object(m,'effective_archive_expiry',return_value=m.time.time()+900),patch.object(m,'bounded_curl',side_effect=fake):
    with self.assertRaisesRegex(m.Refused,'ACTUAL_GET_ETAG_DIFFERS_FROM_PUT'):m.preserve_original_archive(archive,c,results,9999999999)
   fields=m.preservation_failure_fields(results);self.assertTrue(fields['aws_preservation_attempted']);self.assertFalse(fields['aws_preservation_full_get_verified']);self.assertEqual(fields['qualification_aws_calls'],0);self.assertFalse(fields['lambda_invoked']);self.assertFalse((results/'original-archive-preservation.json').exists())
 def test_later_qualification_failure_keeps_verified_preservation_state(self):
  with tempfile.TemporaryDirectory()as td:
   r=Path(td);(r/'original-archive-preservation-started.json').write_text('{}');(r/'original-archive-preservation.json').write_text(json.dumps({'status':'ORIGINAL_BUILD_RAW_ZIP_FULL_S3_READBACK_VERIFIED','full_get_verified':True}));fields=m.preservation_failure_fields(r);self.assertTrue(fields['aws_called']);self.assertTrue(fields['aws_preservation_full_get_verified']);self.assertEqual(fields['aws_preservation_status'],'FULL_READBACK_VERIFIED');self.assertEqual(fields['qualification_aws_calls'],0)
 def test_effective_expiry_is_min_credential_and_both_URL_TTL(self):
  from datetime import datetime,timezone
  from urllib.parse import urlencode
  epoch=datetime(2030,1,1,tzinfo=timezone.utc).timestamp();url=lambda secs:'https://synthetic.invalid/?'+urlencode({'X-Amz-Date':'20300101T000000Z','X-Amz-Expires':str(secs)})
  with patch.dict(os.environ,{'CURRENT_W_BUILD_ARCHIVE_CREDENTIAL_EXPIRY_UTC':'2030-01-01T00:15:00Z','CURRENT_W_BUILD_ARCHIVE_EFFECTIVE_EXPIRY_UTC':'2030-01-01T00:10:00Z'}):self.assertEqual(m.effective_archive_expiry([url(1200),url(600)]),epoch+600)
  with patch.dict(os.environ,{'CURRENT_W_BUILD_ARCHIVE_CREDENTIAL_EXPIRY_UTC':'2030-01-01T00:15:00Z','CURRENT_W_BUILD_ARCHIVE_EFFECTIVE_EXPIRY_UTC':'2030-01-01T00:20:00Z'}):
   with self.assertRaisesRegex(m.Refused,'EFFECTIVE_EXPIRY_MUST_MATCH_MIN'):m.effective_archive_expiry([url(1200),url(600)])
  with patch.object(m.time,'time',return_value=epoch+200):
   with self.assertRaisesRegex(m.Refused,'EFFECTIVE_EXPIRY_TOO_SHORT'):m.require_archive_lifetime(epoch+600,480)

if __name__=='__main__':unittest.main()
