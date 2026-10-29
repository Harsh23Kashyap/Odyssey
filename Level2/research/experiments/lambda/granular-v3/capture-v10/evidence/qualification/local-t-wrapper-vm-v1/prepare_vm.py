"""Prepare no-NIC standalone synthetic T VM only; never starts QEMU or AWS."""
import sys
sys.dont_write_bytecode=True
import argparse,hashlib,json,os,shlex,shutil,subprocess,uuid
from pathlib import Path
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
PINS={'binary':'4afe5b44d4b151a1d35875ada8ad74dc1ee7bdc237b055418552f550d0e55cb3','parent':'5a0a0321726472b76b64b16ec20838cf5d7410a1fbcf863e8719bbfbb831c5d7','seal':'1f76529994d8947ee269886c51c0345ba1fea486a948553b1550f31fed7e8021','image':'36074d65f9fc0e374385509d21ec732c3f56fe08aa38de5943e313ba32faf091','guard':'f9e90f4c8cdfc035c4a10227dbd26f2a943fd71fe0757a6c403ef351c687d2f7'}
IMAGE_ID='sha256:cf372407df7d815064757de1f75ed003d020d5255f77b963f2da7583d00fdaaa'
BINARY=ROOT/'evidence/qualification/local-t-wrapper-build-v1/build-r1/lambda/synthetic-local-t-stream-witness/bootstrap'
REFERENCE=ROOT/'evidence/qualification/local-t-stream-wrapper-v3/prepared-r1/synthetic-reference.json'
FLOOR=32*1024**3

def need(ok,code):
 if not ok:raise ValueError(code)
def sha(p):
 h=hashlib.sha256()
 with Path(p).open('rb') as f:
  for b in iter(lambda:f.read(1048576),b''):h.update(b)
 return h.hexdigest()
def safe(p):
 p=Path(p).absolute();need('..' not in p.parts,'TRAVERSAL');q=Path(p.anchor)
 for part in p.parts[1:]:q/=part;need(not q.is_symlink(),'SYMLINK')
 return p
def write(p,data,mode=0o600):
 with p.open('xb') as f:f.write(data);f.flush();os.fsync(f.fileno())
 p.chmod(mode)
def q(p):return shlex.quote(str(p))
def guest_script(image_name):
 return '''#!/bin/bash
set -euo pipefail
umask 077
RESULTS=/var/tmp/synthetic-t-witness-results
mkdir "$RESULTS"
finish() { rc=$?; trap - EXIT; set +e; printf '%s\\n' "$rc" > "$RESULTS/guest-exit-code.txt"; (cd "$RESULTS" && find . -type f ! -name artifact-hashes.tsv -print0 | sort -z | xargs -0 sha256sum) > "$RESULTS/artifact-hashes.tsv"; cp -R "$RESULTS/." /mnt/output/; copy_rc=$?; if [ "$copy_rc" -ne 0 ]; then rc=74; fi; printf '%s\\n' "$rc" > /mnt/output/final-exit-code.txt; sync; systemctl poweroff; exit "$rc"; }
trap finish EXIT
[ ! -e /mnt/output/guest-exit-code.txt ]
docker load -i /mnt/images/'''+q(image_name)+''' > "$RESULTS/docker-load.log" 2>&1
docker image inspect '''+q(IMAGE_ID)+''' > "$RESULTS/docker-image.json"
docker run --rm --pull=never --platform=linux/amd64 --network=none --read-only --memory=2g --cpus=2 --pids-limit=512 --tmpfs /tmp:rw,size=1073741824 --mount type=bind,src=/mnt/bin,dst=/witness-bin,readonly --mount type=bind,src=/mnt/input,dst=/witness-input,readonly --mount type=bind,src="$RESULTS",dst=/witness-output --env GRANULAR_LOCAL_T_WITNESS_ROOT=/witness-output/synthetic-result --env GRANULAR_LOCAL_T_WITNESS_REFERENCE=/witness-input/reference.json --entrypoint /witness-bin/witness '''+q(IMAGE_ID)+''' > "$RESULTS/wrapper.stdout.log" 2> "$RESULTS/wrapper.stderr.log"
'''
def prepare(parent,seal,image,guard,work,output):
 paths={k:safe(p) for k,p in [('binary',BINARY),('parent',parent),('seal',seal),('image',image),('guard',guard)]}
 for k,p in paths.items():need(p.is_file() and sha(p)==PINS[k],'INPUT_PIN_CHANGED:'+k)
 reference=safe(REFERENCE);ref=json.loads(reference.read_bytes());need(ref.get('witness_identity')=='SYNTHETIC_LOCAL_OPERATOR_CODEPATH_WITNESS' and ref.get('not_tpch_scale_factor') is True and ref.get('not_campaign_cell') is True and ref['digest']['rows']==257,'SYNTHETIC_REFERENCE_INVALID')
 config=ROOT/'config/campaign.json';need(sha(config)=='68d26e8c6a005fe9054bf40c4bb4b0dccb923c082979c867f2401735563e43da' and json.loads(config.read_bytes())['local_archive_cache']['min_free_bytes']==48*1024**3,'AWS_FLOOR_CHANGED')
 work=safe(work);output=safe(output);need(work.parent==HERE and output.parent==HERE and work!=output and not work.exists() and not output.exists(),'FRESH_SCOPED_OUTPUT_REQUIRED');need(shutil.disk_usage(ROOT).free>=FLOOR+1024**3,'LOCAL32_HEADROOM')
 seal_value=json.loads(paths['seal'].read_bytes());need(seal_value['status']=='POWERED_OFF_AND_SEALED' and seal_value['parent_disk_sha256']==PINS['parent'],'PARENT_NOT_SEALED')
 work.mkdir();output.mkdir();bins=work/'bin';tools=work/'tools';inputs=work/'input';seed=work/'seed'
 for p in (bins,tools,inputs,seed):p.mkdir()
 write(bins/'witness',paths['binary'].read_bytes(),0o555);write(inputs/'reference.json',reference.read_bytes());script=tools/'run-guest.sh';write(script,guest_script(paths['image'].name).encode(),0o555)
 rid=uuid.uuid4().hex;qmp=Path('/tmp')/f'edinburgh-qual-output-linux-{rid}.sock';pointer=work/'qmp-path.txt';write(pointer,(str(qmp)+'\n').encode())
 mount_cmd='mkdir -p /mnt/bin /mnt/input /mnt/tools /mnt/images /mnt/output && '+ ' && '.join('mount -t 9p -o trans=virtio,version=9p2000.L'+(',ro' if tag!='output' else '')+' qual-'+tag+' /mnt/'+tag for tag in ('bin','input','tools','images','output'))+' && exec bash /mnt/tools/run-guest.sh'
 cloud='#cloud-config\nruncmd:\n  - [ bash, -lc, '+json.dumps(mount_cmd)+' ]\npower_state:\n  mode: poweroff\n  timeout: 30\n  condition: true\n';write(seed/'user-data',cloud.encode());write(seed/'meta-data',f'instance-id: synthetic-t-{rid}\nlocal-hostname: synthetic-t-witness\n'.encode());iso=work/'seed.iso';subprocess.run(['hdiutil','makehybrid','-o',str(iso),'-iso','-joliet','-default-volume-name','CIDATA',str(seed)],check=True,capture_output=True);overlay=work/'fresh-overlay.qcow2';subprocess.run(['qemu-img','create','-f','qcow2','-F','qcow2','-b',str(paths['parent']),str(overlay),'16G'],check=True,capture_output=True)
 command='#!/bin/bash\nset -euo pipefail\nexec qemu-system-x86_64 -machine q35 -accel tcg,thread=multi -cpu max -smp 2 -m 2G -drive file='+q(overlay)+',if=virtio,format=qcow2 -drive file='+q(iso)+',media=cdrom,readonly=on '
 for p,tag in [(bins,'bin'),(inputs,'input'),(tools,'tools'),(paths['image'].parent,'images'),(output,'output')]:command+='-virtfs local,path='+q(p)+',mount_tag=qual-'+tag+',security_model=none'+(',readonly=on' if tag!='output' else '')+' '
 command+='-nic none -nographic -monitor none -qmp unix:'+q(qmp)+',server=on,wait=off -serial file:'+q(work/'serial.log')+'\n';launch=work/'run-qemu.sh';write(launch,command.encode(),0o555);guarded=work/'launch-through-guard.sh';write(guarded,('#!/bin/bash\nset -euo pipefail\nexec python3 '+q(paths['guard'])+' --phase synthetic-t-witness --work '+q(work)+' --max-seconds 1800 --qmp-path-file '+q(pointer)+' -- '+q(launch)+'\n').encode(),0o555)
 need(shutil.disk_usage(ROOT).free>=FLOOR,'LOCAL32_HEADROOM_AFTER')
 result={'status':'PREPARED_NOT_LAUNCHED','scope':'SYNTHETIC_LOCAL_OPERATOR_CODEPATH_WITNESS','binary_sha256':PINS['binary'],'reference_sha256':sha(reference),'input_pins':PINS,'image_id':IMAGE_ID,'work':str(work),'output_share':str(output),'qmp_socket':str(qmp),'local_floor_bytes':FLOOR,'aws_floor_bytes':48*1024**3,'guest':{'vcpus':2,'memory_bytes':2*1024**3,'nic':'none'},'generated_files':{str(p.relative_to(work)):sha(p) for p in [bins/'witness',inputs/'reference.json',script,seed/'user-data',seed/'meta-data',pointer,launch,guarded]},'vm_started':False,'aws_calls':0,'production_bootstrap_helper_qualification':False};write(work/'preparation.json',(json.dumps(result,sort_keys=True,indent=2)+'\n').encode());return result

def main():
 p=argparse.ArgumentParser()
 for n in ('parent-disk','parent-seal','image-archive','host-guard','work-dir','output-share'):p.add_argument('--'+n,type=Path,required=True)
 a=p.parse_args();print(json.dumps(prepare(a.parent_disk,a.parent_seal,a.image_archive,a.host_guard,a.work_dir,a.output_share),sort_keys=True))
if __name__=='__main__':main()
