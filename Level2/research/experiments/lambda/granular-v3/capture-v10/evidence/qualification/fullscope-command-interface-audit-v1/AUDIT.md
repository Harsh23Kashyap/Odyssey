# Approved interface versus installed controllers

Read-only source audit, 2026-11-01. No commands/validators, SDK, locks, gates, canonical changes or protected data were executed/read. This Markdown contains no preservation-target identifiers. Source inspection establishes implementation presence, not operational qualification or completed science.

## Authority and entrypoint distinction

Approved source `../evidence/sources/approved-plan-f72af31df61a26f592724455aedfc366c8519bb0bd650e15928d2875f8e264ae.md:1074–1104` explicitly calls the list a **Proposed command interface**, commands **to implement**, and requires exact executable/arguments, checked resume and offline reproduction. Its final acceptance requirements at1106–1118 are binding outcomes; spelling differences do not replace those semantics.

The phase-root `../python/campaign.py:311–485` is an older independent controller, not a forwarding shim to capture-v10. It has direct block commands but lacks inspect, freeze-source, verify-archive, run/--until, freeze-model and --offline aliases. Passing a newer root does not change that old program. Do not launch the outer program against the newer capture configuration.

Installed `python/campaign.py:1211–1233` first invokes `operations.resolve_command_alias` through the strict schema4 frontdoor. Reading only argparse choices would falsely report missing commands. Existing source runbook `schema4-runbook-frontdoor-candidate-v2/DESIGN.md` describes the routing; actual installed bodies were checked directly. The older proposal is not the installed source authority.

## Complete command map

| Proposed interface | Installed capture-v10 implementation | Finding |
|---|---|---|
| prepare | campaign.dispatch999→prepare | Present; normal evidence/gates |
| inspect | operations201,211–232 alias→status; campaign1204 | Present alias; status is not a comprehensive new validation pass |
| verify-local | campaign1038–1040 | Present, references prerequisite |
| build | campaign1059–1060 | Present; explicit identical-worker reuse option, no assumed equality |
| freeze-source | campaign1041–1046 | Present; pending approval status explicit |
| run --until readiness | operations202–228 cumulative readiness+platform-readiness | Present, existing current gates checked after each step |
| run --until qualification | same, adds stress/platform, calibration/platform, overhead/platform, faults/platform, operator-mapping, qualification | Present; no automatic waiver or success on PARTIAL |
| run --until discovery | same, adds auxiliary/platform and discovery/platform | Present; full qualification and genuine auxiliary roles still required |
| freeze-model | operations201 plus model adapter cli108–147→model-freeze4 | Present schema4 route; explicit model-runbook+SHA required; no silent schema3 fallback |
| run --until confirmation | cumulative expansion adds schema4 freeze, confirmation/platform, schema4 report | Present; binding main/T/evaluation manifests and frozen prediction semantics still required |
| run --until reserve | cumulative expansion adds reserve/platform | Present; explicit --sealed-reserve and independent outer recorder sealed scope required; no unseal permission |
| export | campaign1125–1128→native export_block | Present; block/output required, protected export remains separately gated |
| verify-archive | campaign1047–1058 | Present; full-local vs local-analysis vs remote-complete scopes materially differ |
| replay --offline | operations229–230 plus strict frontdoor→model-replay4 | Present; manifest/runbook authority, frozen model/report gates and network-denying replay required |
| report | frontdoor→model-report4, operations_hook | Present schema4 once-evaluation route; explicit authority required |
| status | campaign1204–1205 | Present |
| reconcile | campaign1200–1203→resolve_attempt | Present; exact proof/block/attempt required; not arbitrary retry/refund |
| render-journal | campaign1206–1207→actions.render_journal | Present |
| close | campaign1148–1184 | Present closure assembly with pending checks; not synonymous with cleanup or full remote audit |

## Real behavioral limits, not missing aliases

1. `run --until` is cumulative from readiness. campaign1215–1228 recursively runs each actual command and requires its resulting gate. Already-current gates reuse only through normal native validation. A process returning PARTIAL/STOP_REQUESTED cannot advance. Stop authorization, current context, pending/fatal checks and all native caps remain mandatory. The alias has no --limit propagation grammar; bounded capture must use direct block commands and the reviewed bounded runner. Do not add automatic retries to solve this.
2. Pre-capture prepare/references/verify-local/freeze/build/forecast/input/deploy prerequisites are not automatically synthesized by run. Actual runbooks must list them explicitly. Naming run a whole campaign bootstrap would overclaim.
3. `model_production_adapter/cli.py:108–147` requires explicit hash-bound schema4 runbook. `operations_hook.py:6–30` requires real freeze/build/qualification/discovery/platform/auxiliary/mapping gates and verifies actual input authority. Missing actual admitted populations/manifests are operational prerequisites, not missing fitting implementation. Explicit legacy schema3 is a separate choice, unsuitable as silent fulfillment of the rich-model plan.
4. Offline default schema4 replay is implemented through actual replay_archive; legacy offline_replay.py15–24 separately denies Python sockets/subprocess and checks retained derived/prediction/report equality. Neither Python barrier is an OS isolation claim. Local-analysis only verifies retained analysis/reference bindings; it cannot claim full remote raw closure. A real final offline reproduction remains to be executed.
5. Close distinguishes bounded local closure from complete remote audit, returns complete_remote_raw_audit=false, and does not delete workers. Explicit archive-upload/remote-complete verification and cleanup routes exist separately (campaign1185–1199). PLAN1118 exact-resource cleanup/storage accounting must still be demonstrated. Do not execute close now: its implementation traverses protected block accounting; this audit read code only.

## Safe next action

No new CLI implementation or outer wrapper is presently necessary. Record the exact capture-v10/python/campaign.py executable path in the canonical phase runbook, with explicit schema4 runbook refs, direct bounded capture commands, platform steps, complete archive scope and separate cleanup. If a single phase-root spelling is later desired, a separately reviewed external forwarding shim may supply it without editing frozen backend bytes, but must refuse root mismatch and preserve complete argv/private recorder semantics. This is convenience work, not a scientific blocker. Current operational prerequisites and final acceptance remain pending until real evidence exists; this audit supplies no admission or execution authorization.
