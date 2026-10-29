"""Verify explicit synthetic T evidence; never benchmark or bootstrap qualification."""
import sys
sys.dont_write_bytecode=True
import argparse,hashlib,importlib.util,json,os
from pathlib import Path
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
def need(ok,code):
 if not ok:raise ValueError(code)
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def verify(output,reference,trace_reader):
 need((output/'guest-exit-code.txt').read_text().strip()=='0' and (output/'final-exit-code.txt').read_text().strip()=='0','GUEST_FAILED');envelope=json.loads((output/'synthetic-result/synthetic-witness-result.json').read_bytes());expected=json.loads(reference.read_bytes())
 need(envelope['scope']=='SYNTHETIC_LOCAL_OPERATOR_CODEPATH_WITNESS' and envelope['benchmark_cell_executed'] is False and envelope['tpch_scale_factor'] is None and envelope['aws_invocations']==0,'SYNTHETIC_SCOPE_CHANGED');result=envelope['result'];need(result['query_success'] is True and result['correctness_success'] is True,'T_STREAM_FAILED');need(envelope.get('input_verification') is not None,'INPUT_VERIFICATION_MISSING')
 summary=json.loads((output/'synthetic-result/synthetic-trace-summary.json').read_bytes());need(summary['enabled'] is True and summary['complete'] is True and summary['failure_reasons']==[] and summary['rejected_events']==0 and summary['open_spans']==0 and summary['written_events']>0,'TRACE_SUMMARY_INCOMPLETE')
 spec=importlib.util.spec_from_file_location('pinned_local_t_trace_reader',trace_reader);reader=importlib.util.module_from_spec(spec);spec.loader.exec_module(reader);audit=reader.inspect(output/'synthetic-result/trace',integrity_only=True);need(audit['complete'] is True and audit['errors']==[],'TRACE_FULL_AUDIT_FAILED')
 for line in (output/'artifact-hashes.tsv').read_text().splitlines():
  digest,rel=line.split('  ',1);rel=Path(rel.removeprefix('./'));need(not rel.is_absolute() and '..' not in rel.parts,'ARTIFACT_PATH');p=output
  for part in rel.parts:p/=part;need(not p.is_symlink(),'ARTIFACT_SYMLINK')
  need(sha(p)==digest,'ARTIFACT_HASH_CHANGED')
 return {'status':'SYNTHETIC_LOCAL_OPERATOR_CODEPATH_WITNESS_PASSED','reference_sha256':sha(reference),'expected_rows':expected['digest']['rows'],'trace_audit':audit,'bootstrap_helper_memory_qualified':False,'benchmark_cell_executed':False,'tpch_scale_factor':None,'aws_calls':0}
def main():
 p=argparse.ArgumentParser();p.add_argument('--output-share',type=Path,required=True);p.add_argument('--destination',type=Path,required=True);a=p.parse_args();output=a.output_share.resolve();need(output.parent==HERE and not a.destination.exists(),'SCOPED_FRESH_OUTPUT')
 source=ROOT/'evidence/qualification/output-only-deployment-v2/source-candidates/output-digest-windowed-r1';manifest=json.loads((source/'SOURCE-CANDIDATE-MANIFEST.json').read_bytes());row=next(r for r in manifest['files'] if r['path']=='python/trace_reader.py');reader=source/'python/trace_reader.py';need(sha(reader)==row['sha256'],'TRACE_READER_CHANGED');result=verify(output,ROOT/'evidence/qualification/local-t-stream-wrapper-v3/prepared-r1/synthetic-reference.json',reader)
 with a.destination.open('x') as f:json.dump(result,f,sort_keys=True,indent=2);f.flush();os.fsync(f.fileno())
 print(json.dumps(result,sort_keys=True))
if __name__=='__main__':main()
