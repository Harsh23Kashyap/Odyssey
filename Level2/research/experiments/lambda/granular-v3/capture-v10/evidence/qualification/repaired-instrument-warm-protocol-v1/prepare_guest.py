#!/usr/bin/env python3
"""Prepare no-NIC AL2023 warm-protocol job contracts; never stage or launch."""
from __future__ import annotations
import hashlib, json, os
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
Q=ROOT/'evidence/qualification'
HERE=Path(__file__).resolve().parent
PLAN=HERE/'current-binding-plan-v6.json'
BUILD=HERE/'build-actual-v1/build-result.json'
EXPECTED={'build':'0e6407e2ea1166faad0e02eae50fda4177fc3460cc875f6a9ec7d57e12c01715','freeze':'0f600b9cf95860030e78cbe7e6185b48375ae82c8960982322393a0e19f6c039','helper':'8fbd1ad2b3e62b2ce728d6b416e423027529eacc7b89f10786154b59305bd1e9','launcher':'171b69ce291245c2585ee45546f4e2e77bdbced1dd27a58ad0c16190d269989b','probe':'70f472385f710d88d938b2d9f298f15a75232be36eac7703b545f334850f6abe','al2023':'36074d65f9fc0e374385509d21ec732c3f56fe08aa38de5943e313ba32faf091','overlay':'44773d5ce97f8f5c015d5ba75a4b1f5d52fdb5796d092081c06f1ed97f02ca04','vm_guard':'f9e90f4c8cdfc035c4a10227dbd26f2a943fd71fe0757a6c403ef351c687d2f7'}
def sha(p):
 h=hashlib.sha256()
 with Path(p).open('rb') as f:
  for b in iter(lambda:f.read(1048576),b''):h.update(b)
 return h.hexdigest()
def command(mode,rounds,fresh=False,fault=None):
 if mode not in ('on','off'):raise ValueError('trace mode')
 if fault not in (None,'trace_cap','collector_sink_failure'):raise ValueError('fault')
 if fault and (rounds!=1 or not fresh):raise ValueError('fault requires one fresh round')
 if (fresh and rounds!=1) or (not fresh and rounds!=20):raise ValueError('invalid rounds/process contract')
 args=['python3','/qualification/pressure_fixture.py','--binary','/candidate/telemetry-extension/bootstrap','--probe-binary','/qualification/probe/bootstrap','--supplemental-probe-source','/qualification/source/warm_protocol_probe.rs','--source-root','/qualification/source-root','--binding-plan','/qualification/current-binding-plan-v6.json','--launcher-binary','/candidate/telemetry-limit-launcher','--trace-mode',mode,'--rounds',str(rounds)]
 if fresh:args.append('--fresh-process')
 if fault:args+=['--fault-case',fault]
 return args
def build_plan(root=ROOT):
 root=Path(root).resolve();plan=json.loads(PLAN.read_text());result=json.loads(BUILD.read_text())
 if (result.get('sha256'),result.get('bytes'),result.get('status'))!=(EXPECTED['probe'],891120,'CURRENT_PROTOCOL_PROBE_BUILT_NOT_EXECUTED'):raise ValueError('ACTUAL_PROBE_RECEIPT_MISMATCH')
 paths={'probe':root/result['path'],'helper':root/'evidence/build/artifacts'/EXPECTED['freeze']/'lambda/telemetry-extension/bootstrap','launcher':root/'evidence/build/artifacts'/EXPECTED['freeze']/'telemetry-limit-launcher','al2023_tar':Q/'platform-group-allocation-v1/al2023-analysis/preflight-run009-work/input-images/provided-al2023-linux-amd64-v1.tar','overlay_manifest':Q/'platform-group-allocation-v1/al2023-analysis/images/python312-overlay-run001/overlay-files.sha256.json','vm_guard':Q/'memory-probe/full-system-x86-v1/vm_guard.py'}
 pins={'probe':'probe','helper':'helper','launcher':'launcher','al2023_tar':'al2023','overlay_manifest':'overlay','vm_guard':'vm_guard'}
 for key,path in paths.items():
  if path.is_symlink() or not path.is_file() or sha(path)!=EXPECTED[pins[key]]:raise ValueError('PIN_MISMATCH:'+key)
 if sha(root/'evidence/source/freeze.json')!=EXPECTED['freeze']:raise ValueError('PIN_MISMATCH:freeze')
 if plan['current_binaries']['helper']['sha256']!=EXPECTED['helper'] or plan['current_binaries']['launcher']['sha256']!=EXPECTED['launcher']:raise ValueError('CURRENT_PLAN_BINARY_MISMATCH')
 jobs=[]
 for mode in ('on','off'):
  jobs.append({'id':mode+'-warm20','argv':command(mode,20),'max_seconds':440})
  for i in (1,2):jobs.append({'id':f'{mode}-fresh{i}','argv':command(mode,1,True),'max_seconds':193})
 for fault in ('trace_cap','collector_sink_failure'):jobs.append({'id':'failure-'+fault,'argv':command('on',1,True,fault),'max_seconds':193,'expected_fault':fault})
 return {'schema_version':1,'status':'PREPARATION_SOURCE_ONLY_NOT_STAGED_NOT_LAUNCHED','job_count':len(jobs),'bindings':{k:{'path':str(v.relative_to(root)),'sha256':EXPECTED[pins[k]],'bytes':v.stat().st_size} for k,v in paths.items()},'fixture_driver':{'path':str((HERE/'source/pressure_fixture.py').relative_to(root)),'sha256':sha(HERE/'source/pressure_fixture.py')},'matrix':jobs,'envelope':plan['fixed_envelope'],'guest':{'runtime':'provided AL2023 x86_64','network':'none','container_network':'none','vm_guard_seconds':1800,'scenario_budget_seconds_max':440,'storage_floor_bytes':51539607552,'record_os_release_glibc_and_helper_elf_dynamic_dependencies_before_fixture':True},'output_namespace':str((HERE/'warm-protocol-run001').relative_to(root)),'scope':{'large_copy':False,'vm_boot':False,'cloud':False,'canonical_sources_modified':False}}
def main():
 out=HERE/'guest-launch-plan-v1.json'
 if out.exists():raise SystemExit('refusing overwrite')
 obj=build_plan()
 with out.open('x') as f:json.dump(obj,f,indent=2,sort_keys=True);f.write('\n');f.flush();os.fsync(f.fileno())
 print(json.dumps({'status':obj['status'],'jobs':obj['job_count'],'output':str(out.relative_to(ROOT))},sort_keys=True))
if __name__=='__main__':main()
