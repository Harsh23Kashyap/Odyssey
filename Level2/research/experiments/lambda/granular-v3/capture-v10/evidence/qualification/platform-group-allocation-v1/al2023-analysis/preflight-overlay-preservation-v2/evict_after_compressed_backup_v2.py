#!/usr/bin/env python3
"""Dry-run by default; delete only six old leaves after raw restore proof.

Never deletes the sealed parent, datasets, sidecars, guard logs, or other runs.
"""
import argparse, hashlib, json, subprocess, os
from pathlib import Path

HERE=Path(__file__).resolve().parent
PROJECT=HERE.parents[4]
OLD=HERE.parent/'preflight-overlay-preservation-v1'
INVENTORY=OLD/'inventory-v1.json'
PLAN=HERE/'selection-manifest-v2.json'
BACKUP=HERE/'remote-backup-v2'
PARENT=PROJECT/'evidence/qualification/memory-probe/full-system-x86-v1/run-003/offline-run.qcow2'
PARENT_SHA='5a0a0321726472b76b64b16ec20838cf5d7410a1fbcf863e8719bbfbb831c5d7'
RUNS={'003','005','006','007','008','009'}
def sha(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for b in iter(lambda:f.read(8*1024*1024),b''):h.update(b)
 return h.hexdigest()
def load(p):
 if p.is_symlink() or not p.is_file() or p.stat().st_size>32*1024*1024:raise ValueError('unsafe evidence JSON '+str(p))
 return json.loads(p.read_text())
def qinfo(p):
 r=subprocess.run(['qemu-img','info','--output=json',str(p)],capture_output=True,text=True)
 if r.returncode:raise ValueError('qemu-img info failed '+str(p))
 return json.loads(r.stdout)
def main():
 ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--apply',action='store_true');ap.add_argument('--expected-upload-verification-sha256');a=ap.parse_args()
 inv=load(INVENTORY);plan=load(PLAN);receipt=load(BACKUP/'upload-receipt-v2.json');verify=load(BACKUP/'upload-verification-v2.json')
 inv_sha=sha(INVENTORY);plan_sha=sha(PLAN);verify_sha=sha(BACKUP/'upload-verification-v2.json')
 if inv_sha!=plan.get('inventory_sha256') or inv.get('parent',{}).get('sha256')!=PARENT_SHA or inv.get('children_referencing_preflight_leaves')!=[]:raise SystemExit('inventory/plan/parent binding mismatch')
 if a.apply and a.expected_upload_verification_sha256!=verify_sha:raise SystemExit('apply requires exact reviewed v2 verification SHA')
 if receipt.get('status')!='PREFLIGHT_OVERLAY_COMPRESSED_BACKUP_FULL_GET_AND_RAW_ROUNDTRIP_VERIFIED' or receipt.get('selection_manifest_sha256')!=plan_sha or receipt.get('inventory_sha256')!=inv_sha:raise SystemExit('backup receipt not bound to current v2 plan')
 if (receipt.get('destination',{}).get('account'),receipt.get('destination',{}).get('bucket'),receipt.get('destination',{}).get('region'))!=('356764711652','harsh-lambda-full-v1-356764711652','us-west-1'):raise SystemExit('backup destination mismatch')
 if verify.get('status')!='ALL_COMPRESSED_FULL_GETS_AND_RAW_ROUNDTRIPS_VERIFIED' or verify.get('eviction_authorized') is not False:raise SystemExit('compressed/raw round-trip verification missing')
 if a.apply and (verify.get('receipt_sha256')!=sha(BACKUP/'upload-receipt-v2.json') or verify.get('all_compressed_full_get_sha_length_verified') is not True or verify.get('all_decompressed_raw_sha_length_verified') is not True):raise SystemExit('verification does not bind exact complete receipt')
 objects={x.get('run'):x for x in receipt.get('compressed_overlay_objects',[])}
 if len(plan.get('selected_files',[]))!=9 or len(objects)!=9:raise SystemExit('expected exactly nine selected and backed up leaves')
 for row in plan['selected_files']:
  remote=objects.get(row['run'],{}).get('remote',{})
  if (objects.get(row['run'],{}).get('raw_sha256'),objects.get(row['run'],{}).get('raw_bytes'))!=(row['raw_sha256'],row['raw_bytes']) or remote.get('compressed_full_get_sha256_verified') is not True or remote.get('decompressed_full_get_raw_identity_verified') is not True or (remote.get('decompressed_raw_sha256'),remote.get('decompressed_raw_bytes'))!=(row['raw_sha256'],row['raw_bytes']):raise SystemExit('full remote compressed GET and raw restore proof missing for '+row['run'])
 if sha(PARENT)!=PARENT_SHA:raise SystemExit('sealed parent changed')
 procs=subprocess.run(['ps','-axo','pid=,command='],capture_output=True,text=True,check=True).stdout
 live=[line.strip() for line in procs.splitlines() if 'qemu-system-x86_64' in line and 'rg ' not in line]
 if live:raise SystemExit('live QEMU blocks cache eviction')
 targets={str((PROJECT/x['path']).resolve()):x['run'] for x in inv['preflight_leaves']}
 child_refs=[]
 for directory, dirs, files in os.walk(PROJECT/'evidence', followlinks=False):
  dirs[:]=[d for d in dirs if 'reserve' not in d.lower() and not (Path(directory)/d).is_symlink()]
  for name in files:
   if not name.endswith('.qcow2'):continue
   child=Path(directory)/name
   if child.is_symlink():continue
   info=qinfo(child);back=info.get('full-backing-filename') or info.get('backing-filename')
   if back:
    bp=Path(back);resolved=str((bp if bp.is_absolute() else child.parent/bp).resolve())
    if resolved in targets:child_refs.append({'child':str(child),'leaf_run':targets[resolved]})
 if child_refs:raise SystemExit('qcow child references remain: '+json.dumps(child_refs))
 chosen=[];before=0
 for row in plan['selected_files']:
  if row['run'] not in RUNS:continue
  p=PROJECT/row['path']
  expected=HERE.parent/f"preflight-run{row['run']}-work"/f"al2023-preflight-overlay-preflight-run{row['run']}.qcow2"
  if p.absolute()!=expected.absolute():raise SystemExit('path outside exact selected preflight leaves')
  if p.is_symlink() or not p.is_file() or (sha(p),p.stat().st_size)!=(row['raw_sha256'],row['raw_bytes']):raise SystemExit('leaf changed since plan: '+row['path'])
  qi=qinfo(p)
  if (qi.get('full-backing-filename') or qi.get('backing-filename'))!=str(PARENT) or qi.get('backing-filename-format')!='qcow2':raise SystemExit('leaf parent identity changed: '+row['path'])
  old=next(x for x in inv['preflight_leaves'] if x['run']==row['run'])
  if old.get('host_guard_status')!='PROCESS_EXITED' or old.get('host_process_exit_code')!=0 or old.get('host_process_reaped') is not True or old.get('candidate_for_bounded_cache_eviction_after_verified_backup') is not True:raise SystemExit('run lacks clean reaped guest proof '+row['run'])
  chosen.append((p,row));before+=p.stat().st_blocks*512
 if {x['run'] for _,x in chosen}!=RUNS:raise SystemExit('exact six leaf targets not found')
 result={'schema_version':2,'status':'EVICTION_DRY_RUN_READY' if not a.apply else 'EVICTION_IN_PROGRESS','classification':'BOUNDED_LOCAL_QCOW_LEAF_CACHE_EVICTION_AFTER_COMPRESSED_RESTORE','inventory_sha256':inv_sha,'selection_manifest_sha256':plan_sha,'upload_verification_sha256':verify_sha,'target_runs':sorted(RUNS),'target_paths':[str(p.relative_to(PROJECT)) for p,_ in chosen],'target_count':len(chosen),'allocated_bytes_before':before,'no_parent_or_dataset_deletion':True,'no_live_qemu':True,'no_qcow_children':True,'compressed_remote_full_get_verified':True,'decompressed_raw_identity_verified':True,'dry_run':not a.apply}
 if not a.apply:print(json.dumps(result,sort_keys=True));return
 result_path=HERE/'eviction-result-v2.json'
 if result_path.exists() or result_path.is_symlink():raise SystemExit('v2 eviction result exists; refusing repeat deletion')
 removed=[]
 result_path.write_text(json.dumps(result,indent=2,sort_keys=True)+'\n')
 try:
  for p,row in chosen:
   live_now=subprocess.run(['pgrep','-f','^.*qemu-system-x86_64'],capture_output=True,text=True)
   if live_now.returncode!=1:raise RuntimeError('QEMU presence or lookup failure blocks eviction')
   p.unlink();removed.append({'run':row['run'],'path':row['path'],'raw_sha256':row['raw_sha256'],'raw_bytes':row['raw_bytes'],'unlinked':not p.exists()})
 except Exception as e:
  result.update({'status':'EVICTION_PARTIAL_FAILURE','removed':removed,'error':str(e)});result_path.write_text(json.dumps(result,indent=2,sort_keys=True)+'\n');raise
 result.update({'status':'EVICTION_COMPLETED','removed':removed,'filesystem_available_1k_blocks_after':int(subprocess.run(['df','-k',str(PROJECT)],capture_output=True,text=True,check=True).stdout.splitlines()[-1].split()[3])})
 result_path.write_text(json.dumps(result,indent=2,sort_keys=True)+'\n');print(json.dumps({'status':result['status'],'deleted_leaves':len(removed),'parent_deleted':False},sort_keys=True))
if __name__=='__main__':main()
