#!/bin/bash
set -Eeuo pipefail
umask 077
SCENARIO_ID=${SCENARIO_ID:?scenario id required}
case "$SCENARIO_ID" in on-warm20|off-warm20|on-fresh1|on-fresh2|off-fresh1|off-fresh2|failure-trace_cap|failure-collector_sink_failure) ;; *) echo invalid scenario >&2; exit 2;; esac
IMAGE=/mnt/qual-images/provided-al2023-linux-amd64-v1.tar
OVERLAY=/mnt/qual-overlay
CANDIDATE=/mnt/qual-candidate
INPUT=/mnt/qual-input
RESULTS=/mnt/qual-output
TOOLS=/mnt/qual-tools
SYSTEM_PYTHON=/usr/bin/python3
TLS_WORK=/var/tmp/warm-protocol-$SCENARIO_ID-tls
test ! -e "$TLS_WORK"
mkdir -m 0700 "$TLS_WORK"
OPENSSL=$(command -v openssl)
"$OPENSSL" version > "$RESULTS/outer-openssl-version.txt"
"$OPENSSL" req -x509 -newkey rsa:2048 -nodes -days 1 -subj /CN=127.0.0.1 -addext subjectAltName=IP:127.0.0.1,DNS:localhost -addext basicConstraints=critical,CA:FALSE -addext extendedKeyUsage=serverAuth -keyout "$TLS_WORK/server-key.pem" -out "$TLS_WORK/server-cert.pem" > "$RESULTS/tls-generation.stdout.log" 2> "$RESULTS/tls-generation.stderr.log"
"$OPENSSL" x509 -in "$TLS_WORK/server-cert.pem" -noout -text > "$RESULTS/tls-certificate-inspection.txt"
grep -Fq 'Public-Key: (2048 bit)' "$RESULTS/tls-certificate-inspection.txt"
grep -Fq 'IP Address:127.0.0.1' "$RESULTS/tls-certificate-inspection.txt"
grep -Fq 'DNS:localhost' "$RESULTS/tls-certificate-inspection.txt"
grep -Fq 'CA:FALSE' "$RESULTS/tls-certificate-inspection.txt"
grep -Fq 'TLS Web Server Authentication' "$RESULTS/tls-certificate-inspection.txt"
python3 - "$TLS_WORK/server-cert.pem" "$TLS_WORK/server-key.pem" "$TLS_WORK/openssl-setup.json" <<'PYTLS'
import hashlib,json,pathlib,sys
cert,key,out=map(pathlib.Path,sys.argv[1:])
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
out.write_text(json.dumps({'status':'OUTER_GUEST_OPENSSL_TLS_ASSETS_READY','public_certificate_sha256':sha(cert),'test_private_key_sha256':sha(key),'private_key_archived':False},sort_keys=True)+'\n')
PYTLS
test "$(sha256sum "$IMAGE" | awk '{print $1}')" = 36074d65f9fc0e374385509d21ec732c3f56fe08aa38de5943e313ba32faf091
test "$(sha256sum "$OVERLAY/overlay-files.sha256.json" | awk '{print $1}')" = 44773d5ce97f8f5c015d5ba75a4b1f5d52fdb5796d092081c06f1ed97f02ca04
test -x "$SYSTEM_PYTHON"
test "$(sha256sum "$TOOLS/verify_python_overlay.py" | awk '{print $1}')" = 9a8510e6a4139f54d70a56ee167a1bc72c1fcaa07fb4044bab2d6b753bda94d6
test "$(sha256sum "$TOOLS/verify_python_overlay_members.py" | awk '{print $1}')" = 6bdd3cdbfac0f30cd3c87a8ddd44a404d2d44521fae9ce1bc54551e336ed286c
"$SYSTEM_PYTHON" "$TOOLS/verify_python_overlay_members.py" --root "$OVERLAY" --output "$RESULTS/overlay-member-verification.json" > "$RESULTS/overlay-member-verification.stdout.log" 2> "$RESULTS/overlay-member-verification.stderr.log"
test -s "$RESULTS/overlay-member-verification.json"
docker load --input "$IMAGE" > "$RESULTS/docker-load.stdout.log" 2> "$RESULTS/docker-load.stderr.log"
IMAGE_ID=$(sed -n 's/^Loaded image ID: //p' "$RESULTS/docker-load.stdout.log" | tail -1)
test "$IMAGE_ID" = sha256:cf372407df7d815064757de1f75ed003d020d5255f77b963f2da7583d00fdaaa
printf '%s' '["/var/lang/bin/python3.12","/qualification/pressure_fixture.py","--binary","/candidate/telemetry-extension/bootstrap","--probe-binary","/qualification/probe/bootstrap","--supplemental-probe-source","/qualification/source/warm_protocol_probe.rs","--source-root","/qualification/source-root","--binding-plan","/qualification/current-binding-plan-v6.json","--launcher-binary","/candidate/telemetry-limit-launcher"]' > "$RESULTS/base-command.json"
docker run --rm --pull=never --platform=linux/amd64 --network=none --read-only --memory=192m --memory-swap=192m --cpus=2 --pids-limit=96 --cap-drop=ALL --security-opt=no-new-privileges --add-host=sandbox.localdomain:127.0.0.1 --tmpfs /tmp:rw,nosuid,nodev,size=96m --mount "type=bind,src=$OVERLAY,dst=/var/lang,readonly" --mount "type=bind,src=$CANDIDATE,dst=/candidate,readonly" --mount "type=bind,src=$CANDIDATE/telemetry-extension/bootstrap,dst=/opt/granular-telemetry/telemetry-extension,readonly" --mount "type=bind,src=$INPUT,dst=/qualification,readonly" --mount "type=bind,src=$TOOLS,dst=/tools,readonly" --mount "type=bind,src=$TLS_WORK,dst=/fixture-tls,readonly" --mount "type=bind,src=$RESULTS,dst=/output" --mount "type=bind,src=$RESULTS,dst=/output-root" --env QUALIFICATION_TLS_CERTIFICATE=/fixture-tls/server-cert.pem --env QUALIFICATION_TLS_PRIVATE_KEY=/fixture-tls/server-key.pem --env QUALIFICATION_TLS_SETUP_RECEIPT=/fixture-tls/openssl-setup.json --env QUALIFICATION_DEFAULT_CA_BUNDLE=/etc/pki/ca-trust/extracted/pem/tls-ca-bundle.pem --env PYTHONHOME=/var/lang --env LD_LIBRARY_PATH=/var/lang/lib --env PYTHONPATH=/qualification/source-root/python --env SCENARIO_ID="$SCENARIO_ID" --entrypoint /bin/sh "$IMAGE_ID" -euc 'python=/var/lang/bin/python3.12; "$python" /qualification/verify_input_bundle.py /qualification; cat /etc/os-release > /output/container-os-release.txt; "$python" -c "import platform;print(platform.platform());print(platform.libc_ver())" > /output/runtime-os.txt; ldd /candidate/telemetry-extension/bootstrap > /output/helper-ldd.txt 2>&1; test -s /output/overlay-member-verification.json; "$python" /tools/verify_python_overlay.py; cp /output-root/python-runtime-probe.json /output/python-runtime-probe-from-verified-overlay.json; "$python" /qualification/run_matrix.py --command-json /output/base-command.json --output-root /output/scenario --scenario-id "$SCENARIO_ID"'
