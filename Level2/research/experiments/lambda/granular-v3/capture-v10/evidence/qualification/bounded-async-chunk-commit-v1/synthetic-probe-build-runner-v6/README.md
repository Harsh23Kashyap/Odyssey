# Hosted synthetic probe build v6

Draft probe-only hosted build for the qualification-specific 50,000-event
synthetic remote-trace probe. It binds current source candidate 54, its root
source review, independent archive audit, exact probe derivation review, and
the existing reviewed Linux x86_64 toolchain.

The separately reviewed workflow fetches the fresh source GET URL at job start, uses only
the probe Cargo target, enforces 85 minutes, 120 minutes total, Cargo -j2, a
10 GiB start free-space threshold, and a 2 GiB stop threshold. This v6 successor has not run a build. It corrects the controller receipt
parser for the real 5,282,708-byte source index; worker telemetry limits are unchanged. A separate root execution review is required. This is not helper,
query, Lambda, deployment, or admission evidence.
