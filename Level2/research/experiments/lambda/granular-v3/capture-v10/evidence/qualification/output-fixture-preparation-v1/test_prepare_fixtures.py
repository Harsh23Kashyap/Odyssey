import copy,hashlib,json,tempfile,unittest
from pathlib import Path
import prepare_fixtures as p
class ManifestValidationTests(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.project=Path(self.temp.name).resolve();self.root=self.project/'fixtures';self.root.mkdir();self.config=self.project/'config';self.config.mkdir();self.refs=self.project/'evidence/references/auxiliary';self.refs.mkdir(parents=True)
  self.input=self.project/'lineitem.parquet';self.input.write_bytes(b'local input');binary=self.project/'local-run';binary.write_bytes(b'pinned native binary')
  dataset={'files':[{'scale_factor':1,'table':'lineitem','local_path':str(self.input),'sha256':p.sha256(self.input),'size_bytes':self.input.stat().st_size}]};self.dataset=self.config/'dataset-manifest.json';self.dataset.write_bytes(p.canonical_json(dataset));workload={'output_cells':[{'row_count':n,'format':'ipc','memory_mb':1769,'fixture_sql':p.SQL.format(count=n)} for n in p.SIZES]};self.workload=self.config/'workloads.json';self.workload.write_bytes(p.canonical_json(workload))
  names=['l_orderkey','l_linenumber','l_quantity','l_extendedprice','l_shipdate'];schema=[{'name':n,'family':f} for n,f in zip(names,['integer','integer','decimal','decimal','date'])];native=['BIGINT','INTEGER','DECIMAL(15,2)','DECIMAL(15,2)','DATE'];entries=[];input_id=p.file_identity(self.input,p.sha256(self.input))
  for n in p.SIZES:
   sql=p.SQL.format(count=n);digest={'rows':n,'schema':copy.deepcopy(schema),'sum_sha256_mod_2_256':'1'*64,'second_sum_sha256_mod_2_256':'2'*64,'sorted_row_hashes_sha256':'3'*64,'ordered_sha256':'4'*64,'algorithm':'synthetic-exact','float_policy':'none','sorted_hash_protocol':'synthetic','validation_strength':'synthetic-only'}
   ref={'identity':f'W{n}','scale_factor':1,'sql_sha256':hashlib.sha256(sql.encode()).hexdigest(),'input_manifest_sha256':p.sha256(self.dataset),'inputs':[{'table':'lineitem','sha256':p.sha256(self.input),'bytes':self.input.stat().st_size}],'native_types':native,'digest':digest};rp=self.refs/f'W{n}.json';rp.write_bytes(p.canonical_json(ref));artifact=self.root/f'artifacts/W{n}.arrow';artifact.parent.mkdir(exist_ok=True);artifact.write_bytes(f'synthetic artifact{n}'.encode());h=p.sha256(artifact)
   entries.append({'identity':f'W{n}','row_count':n,'format':'arrow_ipc_file','artifact_path':f'artifacts/W{n}.arrow','artifact_bytes':artifact.stat().st_size,'artifact_sha256':h,'artifact_version':'sha256:'+h,'object_version_id':None,'reference_path':str(rp),'reference_sha256':p.sha256(rp),'sql':sql,'sql_sha256':ref['sql_sha256'],'logical_digest':copy.deepcopy(digest),'logical_digest_sha256':hashlib.sha256(p.canonical_json(digest)).hexdigest(),'schema':copy.deepcopy(schema),'native_types':native.copy(),'source_input':input_id,'source_input_version_id':None})
  self.manifest={'schema_version':1,'status':'OFFLINE_FIXTURES_CREATED_AND_VERIFIED','source_pins':{'dataset_manifest_path':str(self.dataset),'dataset_manifest_sha256':p.sha256(self.dataset),'workload_catalog_path':str(self.workload),'workload_catalog_sha256':p.sha256(self.workload),'native_binary_path':str(binary),'native_binary_sha256':p.sha256(binary),'generator_path':str(Path(p.__file__).resolve()),'generator_sha256':p.sha256(Path(p.__file__))},'input_source_validation':input_id,'fixtures':entries}
 def tearDown(self):self.temp.cleanup()
 def validate(self):p.validate_manifest(self.manifest,self.root,self.project)
 def test_exact_full_provenance_validates(self):self.validate()
 def test_artifact_changed_missing_size_escape_and_wrong_rows(self):
  for fault in ('bytes','missing-size','escape','rows'):
   with self.subTest(fault=fault):
    original=copy.deepcopy(self.manifest);artifact=self.root/'artifacts/W1000.arrow';raw=artifact.read_bytes()
    if fault=='bytes':artifact.write_bytes(raw+b'changed')
    elif fault=='missing-size':self.manifest['fixtures'].pop()
    elif fault=='escape':self.manifest['fixtures'][0]['artifact_path']='../outside'
    else:self.manifest['fixtures'][0]['logical_digest']['rows']=999
    with self.assertRaises(ValueError):self.validate()
    self.manifest=original;artifact.write_bytes(raw)
 def test_sql_digest_schema_native_source_and_pin_mutations(self):
  for fault in ('sql','sql-hash','digest-value','digest-sha','schema','native','source-entry','source-bytes','generator-pin'):
   with self.subTest(fault=fault):
    original=copy.deepcopy(self.manifest);raw=self.input.read_bytes();e=self.manifest['fixtures'][0]
    if fault=='sql':e['sql']+=' LIMIT 1'
    elif fault=='sql-hash':e['sql_sha256']='0'*64
    elif fault=='digest-value':e['logical_digest']['algorithm']='changed'
    elif fault=='digest-sha':e['logical_digest_sha256']='0'*64
    elif fault=='schema':e['schema'][0]['name']='changed'
    elif fault=='native':e['native_types'][0]='VARCHAR'
    elif fault=='source-entry':e['source_input']={**e['source_input'],'sha256':'0'*64}
    elif fault=='source-bytes':self.input.write_bytes(b'changed')
    else:self.manifest['source_pins']['generator_sha256']='0'*64
    with self.assertRaises(ValueError):self.validate()
    self.manifest=original;self.input.write_bytes(raw)
 def test_reference_bytes_and_rehashed_inconsistent_schema_rejected(self):
  e=self.manifest['fixtures'][0];rp=Path(e['reference_path']);raw=rp.read_bytes();rp.write_bytes(raw+b' ')
  with self.assertRaisesRegex(ValueError,'SHA256_MISMATCH'):self.validate()
  ref=json.loads(raw);ref['native_types'][0]='VARCHAR';e['native_types'][0]='VARCHAR';rp.write_bytes(p.canonical_json(ref));e['reference_sha256']=p.sha256(rp)
  with self.assertRaisesRegex(ValueError,'SCHEMA_OR_NATIVE_TYPE'):self.validate()
 def test_symlink_components_and_source_path_escape_rejected(self):
  artifacts=self.root/'artifacts';real=self.root/'real';artifacts.rename(real);artifacts.symlink_to(real,target_is_directory=True)
  with self.assertRaisesRegex(ValueError,'SYMLINK'):self.validate()
  artifacts.unlink();real.rename(artifacts);refdir=self.refs;realrefs=refdir.with_name('real-refs');refdir.rename(realrefs);refdir.symlink_to(realrefs,target_is_directory=True)
  with self.assertRaisesRegex(ValueError,'SYMLINK'):self.validate()
  refdir.unlink();realrefs.rename(refdir);other=self.project/'other-dataset.json';other.write_bytes(self.dataset.read_bytes());self.manifest['source_pins']['dataset_manifest_path']=str(other)
  with self.assertRaisesRegex(ValueError,'SOURCE_PATH_IDENTITY'):self.validate()
 def test_atomic_create_never_overwrites_and_rejects_parent_symlink(self):
  target=self.root/'existing.arrow';target.write_bytes(b'original')
  with self.assertRaises(FileExistsError):p.atomic_create(target,b'changed')
  self.assertEqual(target.read_bytes(),b'original');link=self.root/'linked';link.symlink_to(self.root/'artifacts',target_is_directory=True)
  with self.assertRaisesRegex(ValueError,'SYMLINK'):p.atomic_create(link/'new.arrow',b'changed')
if __name__=='__main__':unittest.main()
