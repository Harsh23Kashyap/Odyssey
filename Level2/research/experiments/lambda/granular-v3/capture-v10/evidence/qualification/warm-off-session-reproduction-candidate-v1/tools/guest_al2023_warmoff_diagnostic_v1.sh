#!/bin/bash
set -Eeuo pipefail
umask 077

IMAGE_ROOT=${1:?usage: guest_al2023_pressure_runtime_v2.sh IMAGE_ROOT PYTHON_OVERLAY OVERLAY_MANIFEST_SHA CANDIDATE_ROOT RESULTS_SHARE}
OVERLAY=${2:?missing extracted Python overlay}
OVERLAY_MANIFEST_SHA=${3:?missing reviewed overlay manifest SHA}
CANDIDATE=${4:?missing staged candidate root}
RESULTS_SHARE=${5:?missing unique 9P result directory}
DIAGNOSTIC=${6:?missing read-only warm-off diagnostic packet}
IMAGE_ARCHIVE="$IMAGE_ROOT/provided-al2023-linux-amd64-v1.tar"
IMAGE_ALIAS_PIN='sha256:cf372407df7d815064757de1f75ed003d020d5255f77b963f2da7583d00fdaaa'
IMAGE_ARCHIVE_SHA='36074d65f9fc0e374385509d21ec732c3f56fe08aa38de5943e313ba32faf091'
CANDIDATE_SHA='368b75dddac42bc6750299c096ad2226ba50359f16a94d2cb0ea41f34c5a3888'
OVERLAY_SHA='44773d5ce97f8f5c015d5ba75a4b1f5d52fdb5796d092081c06f1ed97f02ca04'
HELPER_SHA='197369b9434606ae21c5221d56aa7a613d9122f45bd9ef048c6773e6e2702219'
LAUNCHER_SHA='13b78ffc7cca4c437eca8d863d86effc230761a7c8f14d1d5296ddccbb9875bb'
WARM20_PROBE_SHA='15334f6e0c3cf502f994aa86734017d40151dbb1c5e1ca4aedef3ac2ea75be27'
PROTOCOL_SHA='184c7d2a9235d697251870ecf306fea6c793a9a5ed54826b5133e4cb4fbc5684'
CA_SHA='9c927a9eefb9117fce0228bc5e4c859e9342ef9e6be8fd44246273c54ce69abb'
CA_PATH='/etc/pki/ca-trust/extracted/pem/tls-ca-bundle.pem'
CA_ALIAS='/etc/pki/tls/cert.pem'
CONTAINER_REF='public.ecr.aws/lambda/provided@sha256:612c98f126c2a95e77a016d56fed50a83055e11d636132ee6ebdd461f01b9617'

[[ "$CANDIDATE_SHA" =~ ^[0-9a-f]{64}$ && "$OVERLAY_SHA" =~ ^[0-9a-f]{64}$ ]] || { echo 'invalid reviewed content pin' >&2; exit 2; }
[ "$OVERLAY_MANIFEST_SHA" = "$OVERLAY_SHA" ] || { echo 'overlay manifest argument differs from baked pin' >&2; exit 2; }
[ -f "$IMAGE_ARCHIVE" ] && [ "$(sha256sum "$IMAGE_ARCHIVE" | awk '{print $1}')" = "$IMAGE_ARCHIVE_SHA" ] || { echo 'pinned AL2023 image archive mismatch' >&2; exit 2; }
[ "$(sha256sum "$CANDIDATE/candidate-manifest.json" | awk '{print $1}')" = "$CANDIDATE_SHA" ] || { echo 'candidate manifest SHA mismatch' >&2; exit 2; }
[ "$(sha256sum "$CANDIDATE/binaries/telemetry-extension" | awk '{print $1}')" = "$HELPER_SHA" ] || { echo 'pinned helper binary SHA mismatch' >&2; exit 2; }
[ "$(sha256sum "$CANDIDATE/binaries/telemetry-limit-launcher" | awk '{print $1}')" = "$LAUNCHER_SHA" ] || { echo 'pinned launcher binary SHA mismatch' >&2; exit 2; }
[ "$(sha256sum "$OVERLAY/overlay-files.sha256.json" | awk '{print $1}')" = "$OVERLAY_SHA" ] || { echo 'Python overlay manifest SHA mismatch' >&2; exit 2; }

RUN_LABEL=$(basename "$RESULTS_SHARE")
[[ "$RUN_LABEL" =~ ^warm-off-run[0-9]{3}$ ]] || { echo 'invalid results label' >&2; exit 2; }
RUN_ID="al2023-$RUN_LABEL-$(cat /proc/sys/kernel/random/uuid)"
RESULTS_LOCAL="/var/tmp/$RUN_ID-results"
TLS_WORK="/var/tmp/$RUN_ID-tls"
[ ! -e "$RESULTS_LOCAL" ] && [ ! -e "$TLS_WORK" ] || { echo 'refusing to overwrite local guest inputs/results' >&2; exit 2; }
mkdir -m 0700 "$RESULTS_LOCAL" "$TLS_WORK"
mkdir -p "$RESULTS_SHARE"
exec >> "$RESULTS_LOCAL/guest-run.log" 2>&1

finish() {
  rc=$?
  trap - EXIT
  set +e
  printf '%s\n' "$rc" > "$RESULTS_LOCAL/guest-exit-code.txt"
  (cd "$RESULTS_LOCAL" && find . -type f ! -name artifact-hashes.tsv -print0 | sort -z | xargs -0 sha256sum) > "$RESULTS_LOCAL/artifact-hashes.tsv"
  bytes=$(du -sb "$RESULTS_LOCAL" | awk '{print $1}')
  cp -R "$RESULTS_LOCAL/." "$RESULTS_SHARE/"
  copy_rc=$?
  printf '{"results_copy_status":"%s","bytes":%s,"guest_exit_code":%s}\n' "$([ "$copy_rc" -eq 0 ] && echo COPIED || echo FAILED)" "$bytes" "$rc" > "$RESULTS_SHARE/results-copy-status.json"
  sync
  touch "/var/lib/al2023-$RUN_LABEL-test-done"
  systemctl poweroff
  exit "$rc"
}
trap finish EXIT

test "$(uname -m)" = x86_64
OPENSSL_PATH=$(command -v openssl)
OPENSSL_REAL=$(readlink -f "$OPENSSL_PATH")
[ -f "$OPENSSL_REAL" ] && [ -x "$OPENSSL_REAL" ] || { echo 'outer guest openssl executable unavailable' >&2; exit 2; }
"$OPENSSL_REAL" version > "$RESULTS_LOCAL/outer-openssl-version.stdout.log" 2> "$RESULTS_LOCAL/outer-openssl-version.stderr.log"
OPENSSL_VERSION=$(cat "$RESULTS_LOCAL/outer-openssl-version.stdout.log")
OPENSSL_SHA=$(sha256sum "$OPENSSL_REAL" | awk '{print $1}')
TLS_CERT="$TLS_WORK/server-cert.pem"
TLS_KEY="$TLS_WORK/server-key.pem"
TLS_SETUP="$TLS_WORK/openssl-setup.json"
OPENSSL_ARGV=("$OPENSSL_REAL" req -x509 -newkey rsa:2048 -nodes -days 1 -subj /CN=127.0.0.1 -addext subjectAltName=IP:127.0.0.1,DNS:localhost -addext basicConstraints=critical,CA:FALSE -addext extendedKeyUsage=serverAuth -keyout "$TLS_KEY" -out "$TLS_CERT")
"${OPENSSL_ARGV[@]}" > "$RESULTS_LOCAL/outer-openssl-generation.stdout.log" 2> "$RESULTS_LOCAL/outer-openssl-generation.stderr.log"
"$OPENSSL_REAL" x509 -in "$TLS_CERT" -noout -text > "$RESULTS_LOCAL/public-certificate-inspection.txt" 2> "$RESULTS_LOCAL/public-certificate-inspection.stderr.log"
grep -Fq 'Public-Key: (2048 bit)' "$RESULTS_LOCAL/public-certificate-inspection.txt"
grep -Fq 'IP Address:127.0.0.1' "$RESULTS_LOCAL/public-certificate-inspection.txt"
grep -Fq 'DNS:localhost' "$RESULTS_LOCAL/public-certificate-inspection.txt"
grep -Fq 'CA:FALSE' "$RESULTS_LOCAL/public-certificate-inspection.txt"
grep -Fq 'TLS Web Server Authentication' "$RESULTS_LOCAL/public-certificate-inspection.txt"
python3 - "$OPENSSL_REAL" "$OPENSSL_VERSION" "$OPENSSL_SHA" "$TLS_CERT" "$TLS_KEY" "$TLS_SETUP" "$RESULTS_LOCAL" "${OPENSSL_ARGV[@]:1}" <<'PYSETUP'
import hashlib,json,pathlib,ssl,sys
executable,version,binary_sha,cert_arg,key_arg,setup_arg,out_arg,*argv=sys.argv[1:]
cert=pathlib.Path(cert_arg);key=pathlib.Path(key_arg);out=pathlib.Path(out_arg)
def sha(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
 return h.hexdigest()
ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.load_cert_chain(str(cert),str(key))
text=(out/'public-certificate-inspection.txt').read_text()
checks={'rsa_2048':'Public-Key: (2048 bit)' in text,'san_ip_loopback':'IP Address:127.0.0.1' in text,'san_localhost':'DNS:localhost' in text,'basic_constraints_ca_false':'CA:FALSE' in text,'extended_key_usage_server_auth':'TLS Web Server Authentication' in text,'ssl_context_loaded_cert_and_key':True}
if not all(checks.values()):raise SystemExit('generated TLS certificate profile/pair failed')
receipt={'schema_version':1,'status':'OUTER_GUEST_OPENSSL_TLS_ASSETS_READY','classification':'SYNTHETIC_LOCAL_TLS_FIXTURE_ASSET_ONLY','openssl_cli_path':executable,'openssl_version':version,'openssl_binary_sha256':binary_sha,'openssl_exact_argv':[executable,*argv],'openssl_generation_stderr_path':'outer-openssl-generation.stderr.log','openssl_generation_stderr_sha256':sha(out/'outer-openssl-generation.stderr.log'),'openssl_generation_stderr_bytes':(out/'outer-openssl-generation.stderr.log').stat().st_size,'public_certificate_path':'public-certificate.pem','public_certificate_sha256':sha(cert),'public_certificate_bytes':cert.stat().st_size,'test_private_key_sha256':sha(key),'test_private_key_bytes':key.stat().st_size,'private_key_archived':False,'expected_profile_checks':checks,'tls_assets_workdir_guest_local':True,'generated_before_container_and_helper':True,'network':'none'}
pathlib.Path(setup_arg).write_text(json.dumps(receipt,indent=2,sort_keys=True)+'\n')
(out/'outer-openssl-setup.json').write_text(json.dumps(receipt,indent=2,sort_keys=True)+'\n')
(out/'public-certificate.pem').write_bytes(cert.read_bytes())
PYSETUP

docker load --input "$IMAGE_ARCHIVE" > "$RESULTS_LOCAL/docker-load.stdout.log" 2> "$RESULTS_LOCAL/docker-load.stderr.log"
LOADED_ID=$(sed -n 's/^Loaded image ID: //p' "$RESULTS_LOCAL/docker-load.stdout.log" | tail -n 1)
[[ "$LOADED_ID" =~ ^sha256:[0-9a-f]{64}$ && "$LOADED_ID" = "$IMAGE_ALIAS_PIN" ]] || { echo "unexpected Docker-loaded AL2023 image alias: $LOADED_ID" >&2; exit 2; }
docker image inspect "$LOADED_ID" > "$RESULTS_LOCAL/docker-image-inspect.json"
python3 - "$RESULTS_LOCAL/docker-image-inspect.json" <<'PY'
import json,sys
x=json.load(open(sys.argv[1]))
if not isinstance(x,list) or len(x)!=1 or x[0].get('Id')!='sha256:cf372407df7d815064757de1f75ed003d020d5255f77b963f2da7583d00fdaaa' or x[0].get('Architecture')!='amd64' or x[0].get('Os')!='linux': raise SystemExit('loaded image inspect identity mismatch')
PY

IMAGE_ID="$LOADED_ID"
docker run --rm --pull=never --platform=linux/amd64 --network=none --read-only \
  --memory=192m --memory-swap=192m --cpus=2 --pids-limit=96 \
  --cap-drop=ALL --security-opt=no-new-privileges --user "$(id -u):$(id -g)" \
  --add-host=sandbox.localdomain:127.0.0.1 \
  --tmpfs /tmp:rw,nosuid,nodev,size=96m \
  --mount "type=bind,src=$OVERLAY,dst=/var/lang,readonly" \
  --mount "type=bind,src=$CANDIDATE,dst=/candidate,readonly" \
  --mount "type=bind,src=$DIAGNOSTIC,dst=/diagnostic,readonly" \
  --mount "type=bind,src=$CANDIDATE/binaries/telemetry-extension,dst=/opt/granular-telemetry/telemetry-extension,readonly" \
  --mount "type=bind,src=$TLS_WORK,dst=/fixture-tls,readonly" \
  --mount "type=bind,src=$RESULTS_LOCAL,dst=/output" \
  --env PYTHONHOME=/var/lang --env PYTHONPATH=/diagnostic/fixture:/diagnostic/tools:/candidate/source/python \
  --env PYTHONDONTWRITEBYTECODE=1 --env LD_LIBRARY_PATH=/var/lang/lib \
  --env QUALIFICATION_DEFAULT_CA_BUNDLE="$CA_PATH" \
  --env QUALIFICATION_CONTAINER_IMAGE="$CONTAINER_REF" \
  --env QUALIFICATION_TLS_CERTIFICATE=/fixture-tls/server-cert.pem \
  --env QUALIFICATION_TLS_PRIVATE_KEY=/fixture-tls/server-key.pem \
  --env QUALIFICATION_TLS_SETUP_RECEIPT=/fixture-tls/openssl-setup.json \
  --env AL2023_OVERLAY_MANIFEST_SHA256="$OVERLAY_SHA" \
  --env AL2023_PRESSURE_CANDIDATE_SHA256="$CANDIDATE_SHA" \
  --entrypoint /bin/sh "$IMAGE_ID" -euc '
    python=/var/lang/bin/python3.12
    "$python" - "$AL2023_PRESSURE_CANDIDATE_SHA256" "$AL2023_OVERLAY_MANIFEST_SHA256" "$QUALIFICATION_DEFAULT_CA_BUNDLE" <<"PYVERIFY"
import hashlib,importlib,json,os,pathlib,ssl,stat,sys
candidate=pathlib.Path("/candidate")
manifest_bytes=(candidate/"candidate-manifest.json").read_bytes()
if hashlib.sha256(manifest_bytes).hexdigest()!=sys.argv[1]: raise SystemExit("candidate manifest SHA mismatch inside container")
m=json.loads(manifest_bytes)
if m.get("status")!="STAGED_NOT_VM_PREPARED_NOT_RUN" or m.get("classification")!="LOCAL_AL2023_WARM20_HELPER_RETENTION_DIAGNOSTIC_ONLY" or m.get("admission_eligible") is not False or m.get("candidate_id")!="al2023-warm20-helper-retention-diagnostic-run011" or m.get("limits",{}).get("helper_address_space_bytes")!=41943040 or m.get("limits",{}).get("fixture_rounds")!=20: raise SystemExit("candidate classification, round count, or memory cap mismatch")
candidate_expected={r["path"] for r in m.get("files",[])}|{"candidate-manifest.json"};candidate_seen=set()
for root,dirs,files in os.walk(candidate,followlinks=False):
 for name in dirs:
  if (pathlib.Path(root)/name).is_symlink(): raise SystemExit("candidate directory symlink detected")
 for name in files:
  p=pathlib.Path(root)/name
  if p.is_symlink() or not p.is_file(): raise SystemExit("candidate non-regular file")
  rel=str(p.relative_to(candidate))
  if rel not in candidate_expected: raise SystemExit("unindexed candidate file: "+rel)
  candidate_seen.add(rel)
if candidate_seen!=candidate_expected: raise SystemExit("candidate file set differs from manifest")
for row in m.get("files",[]):
 p=candidate/row["path"]
 if p.is_symlink() or not p.is_file() or p.stat().st_size!=row["bytes"]: raise SystemExit("candidate file type/size mismatch: "+row["path"])
 h=hashlib.sha256()
 with p.open("rb") as f:
  for b in iter(lambda:f.read(1024*1024),b""): h.update(b)
 if h.hexdigest()!=row["sha256"]: raise SystemExit("candidate file SHA mismatch: "+row["path"])
required={"binaries/telemetry-extension":"197369b9434606ae21c5221d56aa7a613d9122f45bd9ef048c6773e6e2702219","binaries/telemetry-limit-launcher":"13b78ffc7cca4c437eca8d863d86effc230761a7c8f14d1d5296ddccbb9875bb","supplemental/warm20-pressure-probe-x86_64":"15334f6e0c3cf502f994aa86734017d40151dbb1c5e1ca4aedef3ac2ea75be27"}
rows={r["path"]:r["sha256"] for r in m["files"]}
if any(rows.get(k)!=v for k,v in required.items()): raise SystemExit("candidate binary pin mismatch")
overlay_path=pathlib.Path("/var/lang/overlay-files.sha256.json")
overlay_bytes=overlay_path.read_bytes()
if hashlib.sha256(overlay_bytes).hexdigest()!=sys.argv[2]: raise SystemExit("overlay manifest SHA mismatch inside container")
overlay=json.loads(overlay_bytes);expected={}
for row in overlay["entries"]:
 if row["type"]=="file": expected[row["path"]]=row
 elif row["type"]!="directory": raise SystemExit("unexpected overlay entry type")
seen=set()
for root,dirs,files in os.walk("/var/lang",followlinks=False):
 for name in dirs:
  if (pathlib.Path(root)/name).is_symlink(): raise SystemExit("overlay symlink detected")
 for name in files:
  p=pathlib.Path(root)/name
  if p==overlay_path: continue
  if p.is_symlink() or not p.is_file(): raise SystemExit("non-regular overlay file")
  rel=str(p.relative_to("/var/lang")); row=expected.get(rel)
  if row is None: raise SystemExit("unindexed overlay file: "+rel)
  h=hashlib.sha256(p.read_bytes()).hexdigest()
  if p.stat().st_size!=row["bytes"] or h!=row["sha256"] or stat.S_IMODE(p.stat().st_mode)!=int(row["mode"],8): raise SystemExit("overlay content/mode mismatch: "+rel)
  seen.add(rel)
if seen!=set(expected): raise SystemExit("overlay file set differs from manifest")
ca=pathlib.Path(sys.argv[3]);expected_ca=pathlib.Path("/etc/pki/ca-trust/extracted/pem/tls-ca-bundle.pem");alias=pathlib.Path("/etc/pki/tls/cert.pem")
if ca!=expected_ca or not ca.is_file() or ca.is_symlink(): raise SystemExit("target AL2023 CA regular-file target not present as expected")
if not alias.is_symlink() or alias.resolve(strict=True)!=ca: raise SystemExit("target AL2023 CA alias does not resolve to the pinned regular file")
ca_bytes=ca.read_bytes();ca_sha=hashlib.sha256(ca_bytes).hexdigest();ca_count=ca_bytes.count(b"-----BEGIN CERTIFICATE-----")
if ca_sha!="9c927a9eefb9117fce0228bc5e4c859e9342ef9e6be8fd44246273c54ce69abb" or ca_count!=143: raise SystemExit("target CA identity changed")
if os.environ.get("QUALIFICATION_CONTAINER_IMAGE")!="public.ecr.aws/lambda/provided@sha256:612c98f126c2a95e77a016d56fed50a83055e11d636132ee6ebdd461f01b9617": raise SystemExit("fixture container identity is not the pinned AL2023 image reference")
for mod in ("ssl","urllib.request","exporter_memory_fixture","helper_capture","telemetry_memory_fixture","remote_trace_protocol_fixture","warm_off_protocol_fixture"): importlib.import_module(mod)
print(json.dumps({"python":sys.version,"openssl":ssl.OPENSSL_VERSION,"ca_alias":str(alias),"ca_alias_is_symlink":alias.is_symlink(),"ca_alias_target":str(alias.resolve(strict=True)),"ca_path":str(ca),"ca_sha256":ca_sha,"ca_certificate_count":ca_count,"overlay_manifest_sha256":hashlib.sha256(overlay_bytes).hexdigest(),"overlay_files_verified":len(seen),"candidate_manifest_sha256":hashlib.sha256(manifest_bytes).hexdigest(),"candidate_files_verified":len(m["files"])},sort_keys=True))
PYVERIFY
    set +e
    "$python" /diagnostic/fixture/warm_off_protocol_fixture.py \
      --binary /candidate/binaries/telemetry-limit-launcher \
      --probe-binary /diagnostic/probe/build-lambda/warm-off-session-probe/bootstrap \
      --supplemental-probe-source /diagnostic/probe/src/main.rs \
      --source-root /candidate/source --output /output/warm-off-session \
      --timeout-seconds 120 --rounds 20
    warm_rc=$?
    printf '%s\n' "$warm_rc" > /output/warm-fixture-exit-code.txt
    "$python" /diagnostic/fixture/warm_off_protocol_fixture.py \
      --binary /candidate/binaries/telemetry-limit-launcher \
      --probe-binary /diagnostic/probe/build-lambda/warm-off-session-probe/bootstrap \
      --supplemental-probe-source /diagnostic/probe/src/main.rs \
      --source-root /candidate/source --output /output/fresh-process-control \
      --timeout-seconds 120 --rounds 2
    fresh_rc=$?
    printf '%s\n' "$fresh_rc" > /output/fresh-control-exit-code.txt
    set -e
    "$python" /diagnostic/tools/compare_reports.py \
      /output/warm-off-session/evidence.json \
      /output/fresh-process-control/evidence.json \
      /output/warm-off-comparison.json
  ' > "$RESULTS_LOCAL/full-helper-pressure.stdout.log" 2> "$RESULTS_LOCAL/full-helper-pressure.stderr.log"
