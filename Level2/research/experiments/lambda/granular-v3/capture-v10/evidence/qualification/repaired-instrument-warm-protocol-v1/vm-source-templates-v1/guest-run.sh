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
test "$(sha256sum "$IMAGE" | awk '{print $1}')" = 36074d65f9fc0e374385509d21ec732c3f56fe08aa38de5943e313ba32faf091
test "$(sha256sum "$OVERLAY/overlay-files.sha256.json" | awk '{print $1}')" = 44773d5ce97f8f5c015d5ba75a4b1f5d52fdb5796d092081c06f1ed97f02ca04
docker load --input "$IMAGE" > "$RESULTS/docker-load.stdout.log" 2> "$RESULTS/docker-load.stderr.log"
IMAGE_ID=$(sed -n 's/^Loaded image ID: //p' "$RESULTS/docker-load.stdout.log" | tail -1)
test "$IMAGE_ID" = sha256:cf372407df7d815064757de1f75ed003d020d5255f77b963f2da7583d00fdaaa
printf '%s' '["/var/lang/bin/python3.12","/qualification/pressure_fixture.py","--binary","/candidate/telemetry-extension/bootstrap","--probe-binary","/qualification/probe/bootstrap","--supplemental-probe-source","/qualification/source/warm_protocol_probe.rs","--source-root","/qualification","--binding-plan","/qualification/current-binding-plan-v6.json","--launcher-binary","/candidate/telemetry-limit-launcher"]' > "$RESULTS/base-command.json"
docker run --rm --pull=never --platform=linux/amd64 --network=none --read-only --memory=192m --memory-swap=192m --cpus=2 --pids-limit=96 --cap-drop=ALL --security-opt=no-new-privileges --add-host=sandbox.localdomain:127.0.0.1 --tmpfs /tmp:rw,nosuid,nodev,size=96m --mount "type=bind,src=$OVERLAY,dst=/var/lang,readonly" --mount "type=bind,src=$CANDIDATE,dst=/candidate,readonly" --mount "type=bind,src=$INPUT,dst=/qualification,readonly" --mount "type=bind,src=$RESULTS,dst=/output" --env SCENARIO_ID="$SCENARIO_ID" --entrypoint /bin/sh "$IMAGE_ID" -euc 'python=/var/lang/bin/python3.12; "$python" -c "import platform;print(platform.platform());print(platform.libc_ver())" > /output/runtime-os.txt; ldd /candidate/telemetry-extension/bootstrap > /output/helper-ldd.txt 2>&1; "$python" /qualification/run_matrix.py --command-json /output/base-command.json --output-root /output/scenario --scenario-id "$SCENARIO_ID"'
