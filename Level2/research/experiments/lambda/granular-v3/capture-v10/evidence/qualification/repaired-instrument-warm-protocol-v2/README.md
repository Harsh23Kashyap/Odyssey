# Repaired warm protocol v2 preparation

This namespace corrects the supplemental fail-closed exhaustion marker by restoring the exact reviewed warm20 run011 implementation. Its source SHA-256 is f9915cf63a6250342d02d94d35a2a1a8689b35c8dd565d6a44d0a2685983bad8.

build_probe_v2.py prepares content-bound offline cargo-lambda build inputs only. The recorded prepared receipt states build_executed=false; it does not build. After a separately reviewed build yields the v2 binary hash, stage_input_bundle_v2.py requires that binary and hash explicitly. It stages the actual frozen Python/Rust/Cargo fixture dependency closure, helper, launcher, v2 probe, and validation inputs. It never starts a VM or cloud action.

prepare_vm_sources_v2.py generates no-NIC AL2023 scenario scripts with the pinned AL2023 image and Python overlay, bounded disk/VM guards, explicit /var/lang Python environment, /opt/granular-telemetry/telemetry-extension helper bind, container OS/glibc/ELF runtime capture, and TLS setup receipt. Generated scripts are preparation only.

Tests parse the actual fixture's declared source paths against the frozen source bundle and execute the embedded TLS receipt code on tiny local files. No source bundle is staged by these tests.

The v2 stager pins the prepared and actual build receipt digests, probe binary/source identities, generated Cargo inputs, frozen source/build manifests, and v2 source Cargo files. Before creating the destination it totals every staged file plus a 2 MiB manifest/filesystem margin and requires that payload above the fixed floor plus 3 GiB. It rechecks remaining payload headroom before each copy and reserves the manifest margin through the final manifest write.
