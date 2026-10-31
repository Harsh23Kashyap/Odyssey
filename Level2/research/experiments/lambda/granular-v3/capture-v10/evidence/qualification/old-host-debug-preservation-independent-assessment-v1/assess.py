"""Read-only complete archive stream and original preservation audit; no extraction or unlink."""
import hashlib,json,tarfile,stat,importlib.util
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
C=Path(__file__).resolve().parents[3];R=C.parents[5];Q=C/'evidence/qualification';D=Q/'old-host-debug-preservation-actual-v1'
def sha(path):
 h=hashlib.sha256()
 with path.open('rb')as f:
  for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
 return h.hexdigest()
def ref(path):return {'path':str(path.relative_to(R)),'bytes':path.stat().st_size,'sha256':sha(path)}
def verify(reference):
 p=R/reference['path'];assert not any(x.is_symlink()for x in [p,*p.parents]);assert ref(p)==reference;return p
plan=json.loads((Q/'old-host-debug-headroom-plan-v1/files.json').read_bytes());rows=[x for x in plan['files']if x['proposed_pack_selection']];assert len(rows)==8
receipt=json.loads((D/'archive-receipt.json').read_bytes());assert receipt['status']=='LOSSLESS_ARCHIVE_FULL_STREAM_VERIFIED_NO_DELETION'and receipt['selected_paths']==[x['path']for x in rows]and receipt['unique_objects']==6
archive=verify(receipt['archive_ref']);indexfile=verify(receipt['index_ref']);before=(archive.stat(),indexfile.stat(),(D/'archive-receipt.json').read_bytes());index=json.loads(indexfile.read_bytes());assert len(index['rows'])==8
for x,row in zip(index['rows'],rows):assert x=={'path':row['path'],'bytes':row['stat']['bytes'],'mode':stat.S_IMODE(row['stat']['mode']),'sha256':row['sha256'],'original_stat':row['stat']}
expected={x['sha256']:x for x in index['rows']};assert len(expected)==6

def decode():
 seen=set();index_seen=False;total=0
 with tarfile.open(archive,mode='r|gz')as stream:
  for member in stream:
   assert member.isfile()and not member.issym()and not member.islnk()
   if member.name=='index.json':
    assert not index_seen and member.size==len(indexfile.read_bytes());assert stream.extractfile(member).read()==indexfile.read_bytes();index_seen=True;continue
   assert member.name.startswith('objects/');key=member.name[8:];assert key in expected and key not in seen
   row=expected[key];assert member.size==row['bytes']and member.mode==0o444
   size=0;h=hashlib.sha256()
   body=stream.extractfile(member)
   for b in iter(lambda:body.read(1024*1024),b''):
    size+=len(b);assert size<=row['bytes'];h.update(b)
   assert size==row['bytes']and h.hexdigest()==key;total+=size;seen.add(key)
 assert index_seen and seen==set(expected);return {'unique_payloads':len(seen),'decoded_payload_bytes':total,'unexpected_members':0,'stream_only_no_extraction':True}

def originals():
 s=importlib.util.spec_from_file_location('frozen_reclaim_state_only',Q/'old-host-debug-lossless-reclaim-tool-v3/tool.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
 observed=[]
 for row in rows:
  p=R/row['path'];assert m.state(p)==row['stat'];assert sha(p)==row['sha256'];assert m.state(p)==row['stat'];observed.append(row['path'])
 for reference in plan['current_protected_refs']:verify(reference)
 excluded=next(x for x in plan['files']if x['old_debug_relative']=='deps/local_run-3372a88fe8fd8170');assert not excluded['proposed_pack_selection']and (R/excluded['path']).is_file()
 return {'all_eight_original_bytes_modes_stats_preserved':True,'protected_refs_verified':plan['current_protected_refs'],'excluded_exporter_still_present':True,'files_removed':0}
with ThreadPoolExecutor(max_workers=2)as pool:
 a=pool.submit(decode);b=pool.submit(originals);decoded=a.result();preserved=b.result()
assert before==(archive.stat(),indexfile.stat(),(D/'archive-receipt.json').read_bytes())
terminal=C/'evidence/actions/8fa987d294824c9aad97d72e52337b49/terminal.json';t=json.loads(terminal.read_bytes());assert t['status']=='SUCCEEDED'and t['exit_code']==0
assessment={'status':'INDEPENDENTLY_VERIFIED_COMPLETE_LOSSLESS_ARCHIVE_ORIGINALS_PRESERVED_NO_RECLAIM_APPROVAL','archive_ref':receipt['archive_ref'],'index_ref':receipt['index_ref'],'receipt_ref':ref(D/'archive-receipt.json'),'pack_intent_ref':ref(D/'pack-intent.json'),'original_action_terminal_ref':ref(terminal),'decoded':decoded,'preservation':preserved,'selected_paths':receipt['selected_paths'],'logical_original_bytes':sum(x['stat']['bytes']for x in rows),'compressed_bytes':archive.stat().st_size,'full_compressed_hash_verified':True,'no_lock_or_unlink_performed':True,'physical_reclaim_measured':False,'separate_root_unlink_review_required':True}
p=Path(__file__).with_name('assessment.json');p.write_text(json.dumps(assessment,indent=2)+'\n');print('INDEPENDENT_FULL_STREAM_ARCHIVE_AND_EIGHT_ORIGINALS_PASS',p.stat().st_size,sha(p))
