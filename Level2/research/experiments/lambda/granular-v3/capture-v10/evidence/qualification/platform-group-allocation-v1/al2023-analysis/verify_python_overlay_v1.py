#!/usr/bin/env python3
"""Independently verify the extracted AL2023 Python overlay against its plan."""
from __future__ import annotations
import argparse,hashlib,json,os,stat
from pathlib import Path,PurePosixPath

def sha(path):
 h=hashlib.sha256()
 with path.open('rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
 return h.hexdigest()
def main():
 ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--overlay-dir',type=Path,required=True);ap.add_argument('--overlay-plan',type=Path,required=True);ap.add_argument('--output-receipt',type=Path,required=True);a=ap.parse_args()
 root=a.overlay_dir.expanduser().resolve(strict=True);plan=json.loads(a.overlay_plan.read_text());mp=root/'overlay-files.sha256.json';m=json.loads(mp.read_text());out=a.output_receipt.expanduser().absolute()
 if out.exists() or out.is_symlink():raise FileExistsError('refusing to overwrite '+str(out))
 if plan.get('status')!='SELECTED_OVERLAY_PLAN_READY_FOR_REVIEW' or m.get('status')!='SELECTED_PYTHON_OVERLAY_EXTRACTED_HASHED':raise ValueError('unexpected plan/overlay status')
 if m.get('overlay_plan_sha256')!=sha(a.overlay_plan) or m.get('donor_archive_sha256')!=plan.get('donor_archive_sha256'):raise ValueError('overlay plan/archive binding mismatch')
 expected=[];expected_files={};expected_dir_modes={}
 for row in plan['selected_entries']:
  rel=str(PurePosixPath(row['overlay_path']))
  if row['type'] not in ('file','directory'):raise ValueError('unsupported selected member type')
  expected.append((rel,row['type'],row['mode'],row['bytes']))
  if row['type']=='directory':expected_dir_modes[rel]=row['mode']
  else:
   expected_files[rel]=row
   p=PurePosixPath(rel).parent
   while str(p)!='.':expected_dir_modes.setdefault(str(p),'0o755');p=p.parent
 actual=[(r['path'],r['type'],r['mode'],r['bytes']) for r in m['entries']]
 if sorted(actual)!=sorted(expected):raise ValueError('extraction manifest entries differ from reviewed plan')
 seen_files=set();seen_dirs=set()
 for current,dirs,files in os.walk(root,topdown=True,followlinks=False):
  here=Path(current)
  for name in list(dirs):
   p=here/name
   if p.is_symlink() or not p.is_dir():raise ValueError('directory symlink/type mismatch: '+str(p))
   rel=str(p.relative_to(root));seen_dirs.add(rel)
   row=next((r for r in plan['selected_entries'] if r['type']=='directory' and r['overlay_path']==rel),None)
   if rel not in expected_dir_modes:raise ValueError('unplanned directory: '+rel)
   if stat.S_IMODE(p.stat().st_mode)!=int(expected_dir_modes[rel],8):raise ValueError('directory mode mismatch: '+rel)
  for name in files:
   p=here/name
   if p==mp:continue
   if p.is_symlink() or not p.is_file():raise ValueError('non-regular overlay file: '+str(p))
   rel=str(p.relative_to(root));row=expected_files.get(rel)
   if row is None:raise ValueError('unplanned overlay file: '+rel)
   if p.stat().st_size!=row['bytes'] or stat.S_IMODE(p.stat().st_mode)!=int(row['mode'],8):raise ValueError('size or mode mismatch: '+rel)
   actual_sha=sha(p)
   manifest_row=next((x for x in m['entries'] if x['path']==rel and x['type']=='file'),None)
   if manifest_row is None or manifest_row['sha256']!=actual_sha:raise ValueError('file SHA mismatch: '+rel)
   seen_files.add(rel)
 if seen_files!=set(expected_files) or seen_dirs!=set(expected_dir_modes):raise ValueError('overlay path set differs from plan')
 result={'schema_version':1,'status':'INDEPENDENT_SELECTED_OVERLAY_HASH_VERIFICATION_PASSED','overlay_dir':str(root),'overlay_plan_sha256':sha(a.overlay_plan),'overlay_manifest_sha256':sha(mp),'donor_archive_sha256':m['donor_archive_sha256'],'verified_file_count':len(seen_files),'verified_directory_count':len(seen_dirs),'verified_file_bytes':sum(r['bytes'] for r in expected_files.values()),'files':sorted([{'path':r['path'],'bytes':r['bytes'],'sha256':r['sha256'],'mode':r['mode']} for r in m['entries'] if r['type']=='file'],key=lambda x:x['path']),'symlink_count':0}
 out.parent.mkdir(parents=True,exist_ok=True)
 with out.open('x') as f:json.dump(result,f,indent=2,sort_keys=True);f.write('\n')
 print(json.dumps({k:result[k] for k in ('status','verified_file_count','verified_directory_count','verified_file_bytes','overlay_manifest_sha256')},sort_keys=True))
if __name__=='__main__':main()
