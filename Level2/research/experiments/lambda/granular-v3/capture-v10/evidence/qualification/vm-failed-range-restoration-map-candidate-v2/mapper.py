"""Offline reconstruction evidence only; never downloads, deletes or promotes GET success."""
import hashlib,json,os,stat
from pathlib import Path

def need(v,m):
 if not v: raise ValueError(m)
def identity(p):
 p=Path(p);need(not any(q.is_symlink() for q in [p,*p.parents]),'SYMLINK');s=p.stat();need(stat.S_ISREG(s.st_mode),'REGULAR');return(s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns)
def sha(p):
 h=hashlib.sha256()
 with Path(p).open('rb')as f:
  while b:=f.read(1024*1024):h.update(b)
 return h.hexdigest()
def checked(root,ref):
 p=Path(root)/ref['path'];need('..'not in Path(ref['path']).parts and p.resolve().is_relative_to(Path(root).resolve()),'CONTAINMENT');before=identity(p);need(before[2]==ref['bytes']and sha(p)==ref['sha256'],'REF');need(before==identity(p),'DRIFT');return p

def derive_intervals(intent,rows,size):
 specs={i:(s,e)for i,s,e in intent['ranges']};need(len(specs)==len(intent['ranges']),'SPEC_DUPLICATE');out=[];seen=set()
 for row in rows:
  i=row['index'];need(type(i)is int and i in specs and i not in seen,'RANGE_DUPLICATE');seen.add(i);s,e=specs[i];start=row['started'];response=row['response'];end=row['terminal'];need(start['request']['Range']==f'bytes={s}-{e}','REQUEST');need(response['ContentRange']==f'bytes {s}-{e}/{size}'and response['ContentLength']==e-s+1,'RESPONSE');need(response['ResponseMetadata']['HTTPStatusCode']==206 and response['ResponseMetadata']['RetryAttempts']==0 and response['ResponseMetadata']['RequestId'],'HTTP');need(response.get('ETag')==intent['head_identity']['ETag']and response.get('VersionId')==intent['head_identity']['VersionId'],'OBJECT_IDENTITY')
  need(end['index']==i,'TERMINAL_INDEX')
  if 'completed_prefix_bytes'in end:
   need(end.get('status')=='FAILED_RANGE_NOT_RETRIED'and end.get('type')in ('ValueError','ReadTimeoutError','ResponseStreamingError','IncompleteReadError')and 'SHORT_POSITIONAL_WRITE'not in end.get('message',''),'UNSUPPORTED_FAILURE');n=end['completed_prefix_bytes'];digest=None
  else:
   need(end['start']==s and end['end']==e and end['bytes']==e-s+1,'FINISHED');n=end['bytes'];digest=end['sha256']
  need(type(n)is int and 0<=n<=e-s+1,'PREFIX');
  if n:out.append((s,s+n,digest))
 out.sort();need(all(0<=s<e<=size for s,e,h in out)and all(a[1]<=b[0]for a,b in zip(out,out[1:])),'OVERLAP');return out

def stream_map(original,sparse,intervals,original_ref):
 before=identity(sparse);ob=identity(original);size=before[2];need(ob[2]==size,'SIZE');need(sha(original)==original_ref['sha256']and size==original_ref['bytes'],'ORIGINAL');h=hashlib.sha256();ranges=[];gaps=[];pos=0
 with Path(original).open('rb')as source,Path(sparse).open('rb')as target:
  for s,e,expected in [*intervals,(size,size,None)]:
   need(s>=pos and e<=size,'INTERVAL')
   if s>pos:
    gaps.append({'offset':pos,'bytes':s-pos});left=s-pos
    while left:
     b=target.read(min(left,1024*1024));need(b and not any(b),'NONZERO_UNKNOWN');h.update(b);left-=len(b)
   rh=hashlib.sha256();source.seek(s);left=e-s
   while left:
    b=target.read(min(left,1024*1024));a=source.read(len(b));need(b and a==b,'WRITTEN_MISMATCH');rh.update(b);h.update(b);left-=len(b)
   if e>s:
    digest=rh.hexdigest();need(expected is None or digest==expected,'FINISHED_HASH');ranges.append({'source_offset':s,'destination_offset':s,'bytes':e-s,'sha256':digest})
   pos=e
  need(target.read(1)==b'','EXTRA')
 need(before==identity(sparse)and ob==identity(original),'IDENTITY_CHANGED')
 return {'status':'FAILED_SPARSE_RECONSTRUCTIBLE_NOT_GET_SUCCESS','original_object_ref':original_ref,'logical_bytes':size,'sha256':h.hexdigest(),'ranges':ranges,'zero_gaps':gaps,'sparse_identity':list(before)}

def generate(root,subject):
 """Subject must be independently root-reviewed; no default actual paths/authority."""
 validate_authority(root,subject)
 original=checked(root,subject['original_object_ref']);sparse=Path(root)/subject['sparse_path'];identity(sparse)
 refs=subject['protocol_refs'];need(refs and len(refs)<=32,'PROTOCOL');[checked(root,r)for r in refs]
 action=subject['action'];docs={k:json.loads(checked(root,v).read_bytes())for k,v in action.items()if k in ('started','terminal','child_started','child_exit')};t=docs['terminal'];s=docs['started'];cs=docs['child_started'];ce=docs['child_exit'];need(t['schema_version']==3 and t['status']=='FAILED'and t['exit_code']!=0 and t['action_id']==s['action_id']and t['argv']==s['argv']==cs['argv']==ce['argv']==subject['expected_argv']and t['exit_code']==ce['exit_code'],'FAILED_ACTION');need(checked(root,action['stdout']).name and action['stdout']['sha256']==ce['stdout_sha256']and action['stderr']['sha256']==ce['stderr_sha256'],'LOGS');checked(root,action['stderr'])
 intent_path=checked(root,subject['intent_ref']);intent=json.loads(intent_path.read_bytes());rows=[]
 failure=json.loads(checked(root,subject['failure_ref']).read_bytes());need(failure['status']=='FAILED_FRESH_RANGE_RECOVERY_NO_SUCCESS_OR_UNLINK','RECOVERY_FAILURE')
 declared={str((Path(root)/row[k]['path']).resolve())for row in subject['range_rows']for k in ('started','response','terminal')};actual={str(x.resolve())for x in intent_path.parent.glob('range-*.json')};need(actual==declared,'UNKNOWN_OR_MISSING_RANGE_METADATA')
 need(not (intent_path.parent/'range-proof.json').exists(),'SUCCESS_CONFLICT')
 for row in subject['range_rows']:
  rows.append({'index':row['index'],**{k:json.loads(checked(root,row[k]).read_bytes())for k in ('started','response','terminal')}})
 need(len(rows)==subject['expected_started_ranges']==5,'FIVE_STARTED');need(sorted(failure['finished_range_ids'])==sorted(row['index']for row in rows if 'completed_prefix_bytes'not in row['terminal']),'FINISHED_SET');out=stream_map(original,sparse,derive_intervals(intent,rows,subject['original_object_ref']['bytes']),subject['original_object_ref']);out['provenance_subject']=subject;return out


def validate_authority(root,subject):
 """Verify the recorded CLI/root-review/runtime source-pin chain, not invented inputs."""
 refs=subject['recovery_authority'];sp=checked(root,refs['subject_ref']);rp=checked(root,refs['review_ref']);doc=json.loads(sp.read_bytes());review=json.loads(rp.read_bytes());tool=refs['tool_ref'];ranges=refs['range_tool_ref']
 checked(root,tool);checked(root,ranges)
 need(doc['tool_ref']==review['tool_ref']==tool and doc['range_tool_ref']==review['range_tool_ref']==ranges,'SOURCE_CHAIN')
 need(review['status']=='ROOT_APPROVED_EXACT_FRESH_RANGE_VM_READ_RECOVERY_NOT_UNLINK'and review['subject_ref']==refs['subject_ref'],'RECOVERY_ROOT_REVIEW')
 need(doc['archive_ref']==subject['original_object_ref'],'ARCHIVE_CHAIN')
 argv=subject['expected_argv']
 def flag(name):
  need(argv.count(name)==1,'CLI_FLAG');i=argv.index(name);need(i+1<len(argv),'CLI_VALUE');return argv[i+1]
 need(flag('--subject')==refs['subject_ref']['path']and flag('--subject-sha256')==refs['subject_ref']['sha256']and flag('--review')==refs['review_ref']['path'],'CLI_CHAIN')
 need(argv.count(tool['path'])==1 and flag('--output')==str(Path(subject['sparse_path']).parent),'CLI_TOOL_OUTPUT')
 source=checked(root,tool).read_text();need(("RANGES_SHA='"+ranges['sha256']+"'")in source and "RANGE_SOURCE_CHANGED"in source,'RUNTIME_SOURCE_PIN')
 need(tool in subject['protocol_refs']and ranges in subject['protocol_refs'],'PROTOCOL_REFS')
 for ref in refs.get('additional_source_refs',[]):checked(root,ref)
 return True

def reviewed_generate(root,subject_ref,review_ref):
 subject=json.loads(checked(root,subject_ref).read_bytes());review=json.loads(checked(root,review_ref).read_bytes())
 need(review.get('status')=='ROOT_APPROVED_EXACT_FAILED_SPARSE_BYTE_MAPPING_NOT_UNLINK'and review.get('subject_ref')==subject_ref,'MAP_ROOT_REVIEW')
 tool=review['mapper_ref'];need(checked(root,tool).resolve()==Path(__file__).resolve(),'MAPPER_IDENTITY')
 result=generate(root,subject);result['mapping_authority']={'subject_ref':subject_ref,'review_ref':review_ref,'mapper_ref':tool};return result

if __name__=='__main__':
 import argparse
 parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--root',type=Path,required=True);parser.add_argument('--subject-ref',required=True);parser.add_argument('--review-ref',required=True);parser.add_argument('--output',type=Path,required=True);args=parser.parse_args();root=args.root.resolve();output=args.output if args.output.is_absolute()else root/args.output
 need('..'not in args.output.parts and output.resolve().is_relative_to(root/'evidence/qualification/vm-failed-range-restoration-maps'),'OUTPUT_NAMESPACE');need(not output.exists()and not any(x.is_symlink()for x in [output,*output.parents]),'OUTPUT_EXISTS_OR_SYMLINK')
 value=reviewed_generate(root,json.loads(args.subject_ref),json.loads(args.review_ref));output.parent.mkdir(parents=True,exist_ok=True)
 with output.open('xb')as f:f.write((json.dumps(value,sort_keys=True,indent=2)+'\n').encode());f.flush();os.fsync(f.fileno())
