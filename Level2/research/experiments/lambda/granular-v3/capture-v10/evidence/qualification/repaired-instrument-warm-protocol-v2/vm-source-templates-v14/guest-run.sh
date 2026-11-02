#!/bin/bash
set -Eeuo pipefail
umask 077
SCENARIO_ID=${SCENARIO_ID:?scenario id required}
case "$SCENARIO_ID" in on-warm20|off-warm20|on-fresh1|on-fresh2|off-fresh1|off-fresh2|failure-trace_cap|failure-collector_sink_failure) ;; *) echo invalid scenario >&2; exit 2;; esac
IMAGE=/mnt/qual-images/provided-al2023-linux-amd64-v1.tar
OVERLAY_SOURCE=/mnt/qual-overlay
INPUT_SOURCE=/mnt/qual-input
TOOLS_SOURCE=/mnt/qual-tools/verifiers
COPY_HELPER=/mnt/qual-tools/copy_guest_inputs.py
RESULTS_SHARE=/mnt/qual-output
SYSTEM_PYTHON=/usr/bin/python3
RUN_ID=$("$SYSTEM_PYTHON" -c 'import uuid;print(uuid.uuid4())')
STATE=/var/lib/warm-protocol-$SCENARIO_ID-$RUN_ID
TLS_WORK=$STATE/tls
INPUT_LOCAL=$STATE/qualification
TOOLS_LOCAL=$STATE/tools
CANDIDATE_LOCAL=$INPUT_LOCAL/candidate
OVERLAY_LOCAL=$STATE/python-overlay
RESULTS=$STATE/results
PHASE=guest_setup
CONTAINER_EXIT_CODE=not_started
CONTAINER_STARTED=false
OVERLAY_MEMBERS_VERIFIED=false
WORKLOAD_STARTED=false
test -x "$SYSTEM_PYTHON"
test -d "$RESULTS_SHARE"
test -z "$(find "$RESULTS_SHARE" -mindepth 1 -print -quit)"
test ! -e "$STATE"
mkdir -m 0700 -p "$STATE"
mkdir -m 0700 "$TLS_WORK" "$RESULTS"
finish() {
 rc=$?
 trap - EXIT
 set +e
 if test -d "$RESULTS"; then
  printf '%s
' "$rc" > "$RESULTS/guest-exit-code.txt"
  "$SYSTEM_PYTHON" - "$RESULTS/guest-exit-receipt.json" "$rc" "$CONTAINER_EXIT_CODE" "$PHASE" "$CONTAINER_STARTED" "$OVERLAY_MEMBERS_VERIFIED" "$WORKLOAD_STARTED" "$RESULTS" <<'PYRECEIPT'
import json,pathlib,sys
out,guest,container,phase,started,overlay,workload,results=sys.argv[1:]
workload=(pathlib.Path(results)/"workload-started.marker").is_file()
ok=(guest=="0" and container=="0" and started=="true" and overlay=="true" and workload and phase=="complete")
obj={"schema_version":1,"status":"GUEST_RUN_SUCCEEDED" if ok else "GUEST_RUN_FAILED","classification":"AL2023_WARM_PROTOCOL_LOCAL_FIXTURE_ONLY","guest_exit_code":int(guest),"container_exit_code":None if container=="not_started" else int(container),"container_started":started=="true","overlay_members_verified":overlay=="true","workload_started":workload,"failure_phase":None if ok else phase,"main_admission":False}
pathlib.Path(out).write_text(json.dumps(obj,indent=2,sort_keys=True)+"\n")
PYRECEIPT
  (cd "$RESULTS" && find . -type f ! -name artifact-hashes.tsv -print0 | sort -z | xargs -0 sha256sum) > "$RESULTS/artifact-hashes.tsv"
  cp -R "$RESULTS/." "$RESULTS_SHARE/"
  copy_rc=$?
  "$SYSTEM_PYTHON" - "$RESULTS_SHARE/results-copy-status.json" "$copy_rc" "$rc" "$CONTAINER_EXIT_CODE" <<'PYCOPY'
import json,pathlib,sys
out,copy_rc,guest_rc,container_rc=sys.argv[1:]
pathlib.Path(out).write_text(json.dumps({"results_copy_status":"COPIED" if copy_rc=="0" else "FAILED","copy_exit_code":int(copy_rc),"guest_exit_code":int(guest_rc),"container_exit_code":None if container_rc=="not_started" else int(container_rc)},sort_keys=True)+"\n")
PYCOPY
  rm -f "$TLS_WORK/server-key.pem"
  sync
 fi
 exit "$rc"
}
trap finish EXIT
PHASE=openssl_setup
OPENSSL=$(command -v openssl)
"$OPENSSL" version > "$RESULTS/outer-openssl-version.txt"
"$OPENSSL" req -x509 -newkey rsa:2048 -nodes -days 1 -subj /CN=127.0.0.1 -addext subjectAltName=IP:127.0.0.1,DNS:localhost -addext basicConstraints=critical,CA:FALSE -addext extendedKeyUsage=serverAuth -keyout "$TLS_WORK/server-key.pem" -out "$TLS_WORK/server-cert.pem" > "$RESULTS/tls-generation.stdout.log" 2> "$RESULTS/tls-generation.stderr.log"
"$OPENSSL" x509 -in "$TLS_WORK/server-cert.pem" -noout -text > "$RESULTS/tls-certificate-inspection.txt"
grep -Fq 'Public-Key: (2048 bit)' "$RESULTS/tls-certificate-inspection.txt"
grep -Fq 'IP Address:127.0.0.1' "$RESULTS/tls-certificate-inspection.txt"
grep -Fq 'DNS:localhost' "$RESULTS/tls-certificate-inspection.txt"
grep -Fq 'CA:FALSE' "$RESULTS/tls-certificate-inspection.txt"
grep -Fq 'TLS Web Server Authentication' "$RESULTS/tls-certificate-inspection.txt"
"$SYSTEM_PYTHON" - "$TLS_WORK/server-cert.pem" "$TLS_WORK/server-key.pem" "$TLS_WORK/openssl-setup.json" <<'PYTLS'
import hashlib,json,pathlib,sys
cert,key,out=map(pathlib.Path,sys.argv[1:])
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
out.write_text(json.dumps({'status':'OUTER_GUEST_OPENSSL_TLS_ASSETS_READY','public_certificate_sha256':sha(cert),'test_private_key_sha256':sha(key),'private_key_archived':False},sort_keys=True)+'\n')
PYTLS
PHASE=source_input_verification
test "$(sha256sum "$IMAGE" | awk '{print $1}')" = 36074d65f9fc0e374385509d21ec732c3f56fe08aa38de5943e313ba32faf091
test "$(sha256sum "$OVERLAY_SOURCE/overlay-files.sha256.json" | awk '{print $1}')" = 44773d5ce97f8f5c015d5ba75a4b1f5d52fdb5796d092081c06f1ed97f02ca04
test "$(sha256sum "$TOOLS_SOURCE/verify_python_overlay.py" | awk '{print $1}')" = 9a8510e6a4139f54d70a56ee167a1bc72c1fcaa07fb4044bab2d6b753bda94d6
test "$(sha256sum "$TOOLS_SOURCE/verify_python_overlay_members.py" | awk '{print $1}')" = 6bdd3cdbfac0f30cd3c87a8ddd44a404d2d44521fae9ce1bc54551e336ed286c
test "$(sha256sum "$COPY_HELPER" | awk '{print $1}')" = 881071a7ad45d778b4fed8b25f057b13ddd4429ead84fdb4b858241bb002e0f0
test "$(sha256sum "$INPUT_SOURCE/verify_input_bundle.py" | awk '{print $1}')" = c0fcff9925fce64ee6efeb9b1e55b20d43135673532e0e69bdf6275cca56295c
"$SYSTEM_PYTHON" "$INPUT_SOURCE/verify_input_bundle.py" "$INPUT_SOURCE" > "$RESULTS/input-source-verification.stdout.log" 2> "$RESULTS/input-source-verification.stderr.log"
"$SYSTEM_PYTHON" "$TOOLS_SOURCE/verify_python_overlay_members.py" --root "$OVERLAY_SOURCE" --output "$RESULTS/overlay-source-member-verification.json" > "$RESULTS/overlay-source-member-verification.stdout.log" 2> "$RESULTS/overlay-source-member-verification.stderr.log"
PHASE=private_copy_and_normalize
"$SYSTEM_PYTHON" "$COPY_HELPER" --input-source "$INPUT_SOURCE" --tools-source "$TOOLS_SOURCE" --overlay-source "$OVERLAY_SOURCE" --state "$STATE" --results "$RESULTS" --tls "$TLS_WORK" --uid 65534 --gid 65534 > "$RESULTS/private-copy.stdout.log" 2> "$RESULTS/private-copy.stderr.log"
PHASE=private_copy_verification
"$SYSTEM_PYTHON" "$INPUT_LOCAL/verify_input_bundle.py" "$INPUT_LOCAL" > "$RESULTS/input-copy-verification.stdout.log" 2> "$RESULTS/input-copy-verification.stderr.log"
"$SYSTEM_PYTHON" "$TOOLS_LOCAL/verify_python_overlay_members.py" --root "$OVERLAY_LOCAL" --output "$RESULTS/overlay-member-verification.json" > "$RESULTS/overlay-member-verification.stdout.log" 2> "$RESULTS/overlay-member-verification.stderr.log"
chown 65534:65534 "$RESULTS/overlay-member-verification.json"
chmod 0644 "$RESULTS/overlay-member-verification.json"
OVERLAY_MEMBERS_VERIFIED=true
PHASE=docker_load
docker load --input "$IMAGE" > "$RESULTS/docker-load.stdout.log" 2> "$RESULTS/docker-load.stderr.log"
IMAGE_ID=$(sed -n 's/^Loaded image ID: //p' "$RESULTS/docker-load.stdout.log" | tail -1)
test "$IMAGE_ID" = sha256:cf372407df7d815064757de1f75ed003d020d5255f77b963f2da7583d00fdaaa
"$SYSTEM_PYTHON" - "$RESULTS/base-command.json" <<'PYCOMMAND'
import json,sys
value=["/var/lang/bin/python3.12","/qualification/pressure_fixture.py","--binary","/candidate/telemetry-extension/bootstrap","--probe-binary","/qualification/probe/bootstrap","--supplemental-probe-source","/qualification/source/warm_protocol_probe.rs","--source-root","/qualification/source-root","--binding-plan","/qualification/current-binding-plan-v6.json","--launcher-binary","/candidate/telemetry-limit-launcher"]
with open(sys.argv[1],"x") as stream:json.dump(value,stream,separators=(",",":"));stream.write("\n")
PYCOMMAND
chown 65534:65534 "$RESULTS/base-command.json"
chmod 0644 "$RESULTS/base-command.json"
PHASE=container_run
CONTAINER_STARTED=true
WORKLOAD_STARTED=false
set +e
docker run --rm --pull=never --platform=linux/amd64 --network=none --read-only --memory=192m --memory-swap=192m --cpus=2 --pids-limit=96 --cap-drop=ALL --security-opt=no-new-privileges --user 65534:65534 --add-host=sandbox.localdomain:127.0.0.1 --tmpfs /tmp:rw,nosuid,nodev,size=96m --mount "type=bind,src=$OVERLAY_LOCAL,dst=/var/lang,readonly" --mount "type=bind,src=$CANDIDATE_LOCAL,dst=/candidate,readonly" --mount "type=bind,src=$CANDIDATE_LOCAL/telemetry-extension/bootstrap,dst=/opt/granular-telemetry/telemetry-extension,readonly" --mount "type=bind,src=$INPUT_LOCAL,dst=/qualification,readonly" --mount "type=bind,src=$TOOLS_LOCAL,dst=/tools,readonly" --mount "type=bind,src=$TLS_WORK,dst=/fixture-tls,readonly" --mount "type=bind,src=$RESULTS,dst=/output" --mount "type=bind,src=$RESULTS,dst=/output-root" --env QUALIFICATION_TLS_CERTIFICATE=/fixture-tls/server-cert.pem --env QUALIFICATION_TLS_PRIVATE_KEY=/fixture-tls/server-key.pem --env QUALIFICATION_TLS_SETUP_RECEIPT=/fixture-tls/openssl-setup.json --env QUALIFICATION_DEFAULT_CA_BUNDLE=/etc/pki/ca-trust/extracted/pem/tls-ca-bundle.pem --env PYTHONHOME=/var/lang --env LD_LIBRARY_PATH=/var/lang/lib --env PYTHONPATH=/qualification/source-root/python --env SCENARIO_ID="$SCENARIO_ID" --entrypoint /bin/sh "$IMAGE_ID" -euc 'python=/var/lang/bin/python3.12; "$python" /qualification/verify_input_bundle.py /qualification; test -s /output/overlay-member-verification.json; "$python" /tools/verify_python_overlay.py; cp /output-root/python-runtime-probe.json /output/python-runtime-probe-from-verified-overlay.json; "$python" -c "import platform;print(platform.platform());print(platform.libc_ver())" > /output/runtime-os.txt; ldd /candidate/telemetry-extension/bootstrap > /output/helper-ldd.txt 2>&1; printf "true
" > /output/workload-started.marker; "$python" /qualification/run_matrix.py --command-json /output/base-command.json --output-root /output/scenario --scenario-id "$SCENARIO_ID"' > "$RESULTS/container.stdout.log" 2> "$RESULTS/container.stderr.log"
CONTAINER_EXIT_CODE=$?
printf '%s
' "$CONTAINER_EXIT_CODE" > "$RESULTS/container-exit-code.txt"
set -e
if test "$CONTAINER_EXIT_CODE" -ne 0; then PHASE=container_failed; exit "$CONTAINER_EXIT_CODE"; fi
PHASE=complete
exit 0
