#!/usr/bin/env python3
"""Prepare a bounded, deterministic local evidence packet. No AWS calls."""
from __future__ import annotations
import gzip, hashlib, io, json, os, tarfile
from pathlib import Path, PurePosixPath

ROOT = Path('/Users/harshkashyap/Projects/Research/University of Edinburgh/Level2/research/experiments/lambda/granular-v3/capture-v10')
HERE = Path(__file__).resolve().parent
OUT = HERE / 'prepared-local-v2'
MAX_MEMBER = 256 * 1024 * 1024
MAX_TOTAL = 512 * 1024 * 1024
BLOCK = 1024 * 1024
PROTO = 'evidence/qualification/memory-probe/full-bootstrap-buffer-repair-v1/protocol-sixcase-v1'
PRESS = 'evidence/qualification/memory-probe/full-bootstrap-bounded-drain-v1/full-truststore-v1'

# Paths are relative to ROOT. Raw evidence and audit records are retained as
# opaque files; source selection is intentionally narrow and never traverses a tree.
FILES = {
 'raw/protocol-sixcase-run001.tar.gz': (f'{PROTO}/run001-output/remote-buffer-repair-protocol-v1-b9b4350f-d5fe-4e61-95c6-3d2d74fc748b.tar.gz', '47c29b01d10a93b32af44888933a0605d78cd5e38a472c1310caca80cf0a0d06'),
 'raw/protocol-sixcase-run001.receipt.json': (f'{PROTO}/run001-output/remote-buffer-repair-protocol-v1-b9b4350f-d5fe-4e61-95c6-3d2d74fc748b.receipt.json', None),
 'audit/protocol-sixcase-current-v2.json': (f'{PROTO}/audit-report-current-v2.json', 'c3505f5f7f0fffba30260d53d71ef179378cb3617ad24d59d0c544375c91020e'),
 'audit/protocol-sixcase-current-v3.json': (f'{PROTO}/audit-report-current-v3.json', '8f6afe358cd4e384b7396d08541f6419106014e248fe216be3d4594f1ef19c8f'),
 'audit/protocol-sixcase-current-v1.json': (f'{PROTO}/audit-report-current.json', None),
 'audit/protocol-sixcase-auditor-v2.py': (f'{PROTO}/audit_protocol_sixcase_current_v2.py', None),
 'audit/full-truststore-pressure-run001.tar.gz': (f'{PRESS}/run-001-output/full-truststore-v1-run-001-b80e8885-2875-4758-beff-2d7a395af2fa.tar.gz', '9ce7abccd671506458cb4029ba207c7191efae48e351f69a616bc1a4ee1f6e13'),
 'audit/full-truststore-pressure-run001.receipt.json': (f'{PRESS}/run-001-output/full-truststore-v1-run-001-b80e8885-2875-4758-beff-2d7a395af2fa.receipt.json', None),
 'audit/full-truststore-independent-audit.json': (f'{PRESS}/independent-audit-run001-v1.json', 'b3bbf8a0ee324b79bc5420aab224397a78909fce850277ee04bc6e1bd94a695c'),
 'audit/full-truststore-strict-verification.json': (f'{PRESS}/strict-verification-run001-v1.json', '7c4ec553dc18c53df03ec5f457092eb56e84a45d3426e4b25a8c8405b35869e9'),
 'audit/full-truststore-run002.tar.gz': (f'{PRESS}/run-002-output/full-truststore-v1-run-002-68d26cfc-9048-468b-92aa-eb5eb2b8e404.tar.gz', '7eac7ee3b8e60e7f4d863d6dde3d5a534c192402a429f9b71fd2411498185b8d'),
 'audit/full-truststore-run002.receipt.json': (f'{PRESS}/run-002-output/full-truststore-v1-run-002-68d26cfc-9048-468b-92aa-eb5eb2b8e404.receipt.json', 'b7ec9d4835eb66e02add77512886d355031a51fff62fe53b99113828e653019f'),
 'audit/full-truststore-independent-audit-run002.json': (f'{PRESS}/independent-audit-run002-v1.json', '5989c281de9dab285adce76d66b3987dc651e5fa017841fcb72bd0cf03a8be75'),
 'audit/full-truststore-strict-verification-run002.json': (f'{PRESS}/strict-verification-run002-v1.json', 'ed67f8e8ac4ea721120b9c697f1c374e09671f5e86e8076594593bb5215794ec'),
 'audit/full-truststore-auditor.py': (f'{PRESS}/audit_full_truststore_v1.py', None),
 'audit/full-truststore-pre-ssl-import-auditor.py': (f'{PRESS}/audit_full_truststore_v1.pre-ssl-import.5b8ea729895218c1909851e44ce6ff841147fd099deaa8f91a458c878830c920.py', None),
 'candidate/manifest.json': (f'{PROTO}/candidate-run001/candidate-manifest.json', '80c05a630a25dd22240a7f0774b7209f826900648aa7cb21f709f7d3d6bd05c4'),
 'candidate/selected-files.json': (f'{PROTO}/candidate-run001/identities/selected-files.sha256.json', None),
 'candidate/canonical-build-manifest.json': (f'{PROTO}/candidate-run001/identities/canonical-build-manifest.json', None),
 'candidate/canonical-build-action.json': (f'{PROTO}/candidate-run001/identities/canonical-build-action.json', None),
 'candidate/source-freeze.json': (f'{PROTO}/candidate-run001/identities/source-freeze.json', None),
 'candidate/fixture-source-freeze-manifest.json': (f'{PROTO}/candidate-run001/identities/fixture-source-freeze-manifest.json', None),
 'candidate/probe-build-action.json': (f'{PROTO}/candidate-run001/identities/probe-build-action.json', 'd7e7291757b079be8a957e1cd25d31b22d0c79b45f5e4cf6aaa23b90c8a2b7fa'),
 'candidate/x86-buffer-repair-probe-identity.json': (f'{PROTO}/candidate-run001/identities/x86-buffer-repair-probe-binary-identity.json', 'ab97987e00869336d43a043108d061652ed1cda46869136bf219e90464b8f857'),
 'candidate/guest-protocol-suite.sh': (f'{PROTO}/candidate-run001/guest_remote_protocol_suite.sh', None),
 'candidate/source-Cargo.toml': (f'{PROTO}/candidate-run001/source/Cargo.toml', None),
 'candidate/source-Cargo.lock': (f'{PROTO}/candidate-run001/source/Cargo.lock', None),
 'candidate/protocol-fixture-source.py': (f'{PROTO}/candidate-run001/source/python/remote_trace_protocol_fixture.py', None),
 'candidate/protocol-runner-source.py': (f'{PROTO}/candidate-run001/source/python/native_remote_trace_runner.py', None),
 'candidate/shared-ring-source.rs': (f'{PROTO}/candidate-run001/source/crates/telemetry-shared-ring/src/lib.rs', None),
 'candidate/granular-trace-memory-pool-source.rs': (f'{PROTO}/candidate-run001/source/crates/granular-trace/src/memory_pool.rs', None),
 'candidate/granular-trace-wire-source.rs': (f'{PROTO}/candidate-run001/source/crates/granular-trace/src/wire.rs', None),
 'candidate/granular-trace-arena-source.rs': (f'{PROTO}/candidate-run001/source/crates/granular-trace/src/arena.rs', None),
 'candidate/granular-trace-lib-source.rs': (f'{PROTO}/candidate-run001/source/crates/granular-trace/src/lib.rs', None),
 'candidate/protocol-suite-script.sh': (f'{PROTO}/guest_remote_protocol_suite.sh', None),
 'candidate/protocol-suite-preparation.py': (f'{PROTO}/prepare_protocol_suite.py', None),
 'candidate/current-protocol-probe-identity.json': (f'{PRESS}/protocol-build-output-current/protocol-current-binary-identity.json', None),
 'candidate/protocol-remote-query-probe': (f'{PRESS}/protocol-build-output-current/remote-query-probe/remote-query-probe/bootstrap', '0c97d2a1b1606d24992b014ec3fd99fbde05038b824c47ad53c3d9abc4301880'),
 'candidate/protocol-remote-trace-probe': (f'{PRESS}/protocol-build-output-current/remote-trace-probe/remote-trace-probe/bootstrap', '4c0693661dc9ffef4c9069aa148c9f3bb0505fbb2b3a7ac6e8df5bbf45ee00f9'),
 'candidate/protocol-runtime-response-probe': (f'{PRESS}/protocol-build-output-current/runtime-response-probe/runtime-response-probe/bootstrap', '730f8792bb6777e20749ab12613e4b5cd3f24d0aa21117ab67d7711237f6ea91'),
 'candidate/pressure-probe-x86_64': (f'{PRESS}/probe-reuse-output-001/pressure-probe-x86_64', None),
 'candidate/pressure-probe-build-receipt.json': (f'{PRESS}/probe-reuse-output-001/build-receipt.json', None),
 'candidate/pressure-probe-source-snapshot.json': (f'{PRESS}/probe-reuse-output-001/source-snapshot/snapshot-manifest.json', None),
 'candidate/pressure-probe-source.rs': (f'{PRESS}/probe/src/main.rs', None),
 'candidate/pressure-probe-Cargo.toml': (f'{PRESS}/probe/Cargo.toml', None),
 'candidate/pressure-probe-Cargo.lock': (f'{PRESS}/probe/Cargo.lock', None),
 'candidate/pressure-probe-build-script.py': (f'{PRESS}/build_pressure_probe.py', None),
 'candidate/current-probe-build-script.py': (f'{PRESS}/build_current_protocol_probes.py', None),
 'candidate/full-truststore-guest-script.sh': (f'{PRESS}/template/guest_full_truststore_v1.sh', None),
 'current/source-freeze.json': ('evidence/source/freeze.json', '4b8ed54372a49ae885e5f874b388a488590bc465dba52b5cf0f8b6abb6b1c6f0'),
 'current/build-manifest.json': ('evidence/build/manifest.json', '7705b0dde56eb805a37f8e07c9014cabbb58e10dce1ff9ea263bf2c59465f99a'),
 'current/canonical-build-terminal.json': ('evidence/actions/ad4680ad1d6d4178a51b59045710f3d0/terminal.json', None),
 'actions/protocol-audit-started.json': ('evidence/actions/75727944f8ae41a0890b938f6c206b5b/started.json', None),
 'actions/protocol-audit-terminal.json': ('evidence/actions/75727944f8ae41a0890b938f6c206b5b/terminal.json', None),
 'actions/protocol-host-started.json': ('evidence/actions/7620ae8c7d874c4eb80bd9f277eb61f6/started.json', None),
 'actions/protocol-host-terminal.json': ('evidence/actions/7620ae8c7d874c4eb80bd9f277eb61f6/terminal.json', None),
 'actions/probe-build-started.json': ('evidence/actions/99b56859b0b6426ba838a334f8f9097b/started.json', None),
 'actions/probe-build-terminal.json': ('evidence/actions/99b56859b0b6426ba838a334f8f9097b/terminal.json', None),
 'current/pinned-build-toolchain.json': ('config/build-toolchain.json', None),
 'current/pinned-conditional-put-get-utility.py': ('evidence/qualification/memory-probe/full-bootstrap-sf1-q9-v2b/archive-v1/archive-q9-v2b-success.py', '8efa3d88f4e608eeb7e8b147ffc9e7ffda11778e5eece713baf6b0f7ff4ba578'),
 'recipe/README.md': ('evidence/qualification/memory-probe/full-bootstrap-buffer-repair-v1/current-protocol-pressure-archive-v1/README.md', None),
 'recipe/prepare_packet.py': ('evidence/qualification/memory-probe/full-bootstrap-buffer-repair-v1/current-protocol-pressure-archive-v1/prepare_packet.py', None),
 'recipe/upload_after_review.py': ('evidence/qualification/memory-probe/full-bootstrap-buffer-repair-v1/current-protocol-pressure-archive-v1/upload_after_review.py', None),
 'readiness/candidate.json': ('evidence/qualification/memory-probe/full-bootstrap-buffer-repair-v1/local-readiness-candidate-v1.json', 'cfbf211ba4f1f9d68c40ccaed2bb090c87906d97f17576c654b0fbaf474c65fb'),
 'readiness/approved.json': ('evidence/qualification/memory-probe/full-bootstrap-buffer-repair-v1/local-readiness-approved-v1.json', '629444ca6720f3bd5a3340987f5ea7eb36d9bd8407ee99a69f4d97d0d637c310'),
 'readiness/promotion.json': ('evidence/qualification/memory-probe/full-bootstrap-buffer-repair-v1/local-readiness-promotion-v1.json', 'cc6f195aa3a84476b09859e20960eaf5d4f7ae717fe4a52d0ab744efa847d6ed'),
 'readiness/candidate-builder.py': ('evidence/qualification/memory-probe/full-bootstrap-buffer-repair-v1/prepare_local_readiness_candidate_v1.py', '71e4491e2db0b1f26692a2c39569efabb5a06dd19946a1e17d39e8195cf35821'),
 'readiness/promote.py': ('evidence/qualification/memory-probe/full-bootstrap-buffer-repair-v1/promote_local_readiness_v1.py', None),
 'readiness/review-build.py': ('evidence/qualification/memory-probe/full-bootstrap-buffer-repair-v1/review_build.py', None),
 'readiness/package-review.json': ('evidence/qualification/memory-probe/full-bootstrap-buffer-repair-v1/package-review-v1.json', '3c9aa1571b8791e729b290002e5d9e7c0e8a8e0656074fc213dd08089bb7157e'),
 'readiness/canonical-action-started.json': ('evidence/actions/dc93dfb2661048d3b5fa3b467173ecb8/started.json', None),
 'readiness/canonical-action-terminal.json': ('evidence/actions/dc93dfb2661048d3b5fa3b467173ecb8/terminal.json', None),
 'readiness/canonical-action-stdout.log': ('evidence/actions/dc93dfb2661048d3b5fa3b467173ecb8/command.stdout.log', None),
 'readiness/canonical-action-stderr.log': ('evidence/actions/dc93dfb2661048d3b5fa3b467173ecb8/command.stderr.log', None),
 'actions/pressure-run002-started.json': ('evidence/actions/99f47649b38f4ac68fbff5c9af57f44f/started.json', None),
 'actions/pressure-run002-terminal.json': ('evidence/actions/99f47649b38f4ac68fbff5c9af57f44f/terminal.json', None),
 'actions/pressure-run002-command-started.json': ('evidence/actions/99f47649b38f4ac68fbff5c9af57f44f/command-started.json', None),
 'actions/pressure-run002-command-exit.json': ('evidence/actions/99f47649b38f4ac68fbff5c9af57f44f/command-exit.json', None),
 'actions/pressure-run002-command.stdout.log': ('evidence/actions/99f47649b38f4ac68fbff5c9af57f44f/command.stdout.log', None),
 'actions/pressure-run002-command.stderr.log': ('evidence/actions/99f47649b38f4ac68fbff5c9af57f44f/command.stderr.log', None),
 'actions/pressure-run002-input-snapshots.json': ('evidence/actions/99f47649b38f4ac68fbff5c9af57f44f/input-snapshots.json', None),
 'actions/protocol-run002-started.json': ('evidence/actions/34cb1eb2b74e42e2a7695f6e19b4ea74/started.json', None),
 'actions/protocol-run002-terminal.json': ('evidence/actions/34cb1eb2b74e42e2a7695f6e19b4ea74/terminal.json', None),
 'actions/protocol-run002-command-started.json': ('evidence/actions/34cb1eb2b74e42e2a7695f6e19b4ea74/command-started.json', None),
 'actions/protocol-run002-command-exit.json': ('evidence/actions/34cb1eb2b74e42e2a7695f6e19b4ea74/command-exit.json', None),
 'actions/protocol-run002-command.stdout.log': ('evidence/actions/34cb1eb2b74e42e2a7695f6e19b4ea74/command.stdout.log', None),
 'actions/protocol-run002-command.stderr.log': ('evidence/actions/34cb1eb2b74e42e2a7695f6e19b4ea74/command.stderr.log', None),
 'actions/protocol-run002-input-snapshots.json': ('evidence/actions/34cb1eb2b74e42e2a7695f6e19b4ea74/input-snapshots.json', None),
 'pressure-work/preparation-receipt.json': (f'{PRESS}/run-002-work/preparation-receipt.json', 'c407eac2d12e175e0b3a40a7b152960b9de295da5e17c7132496096cfeaa4236'),
 'pressure-work/host-guard.json': (f'{PRESS}/run-002-work/host-guard-simultaneous-full-truststore-v1-run-002.json', '9f40958ed76986d493824661cbb24abb5db3ed2ac541628a464a37283828b260'),
 'pressure-work/host-guard.stdout.log': (f'{PRESS}/run-002-work/host-guard-simultaneous-full-truststore-v1-run-002.stdout.log', None),
 'pressure-work/host-guard.stderr.log': (f'{PRESS}/run-002-work/host-guard-simultaneous-full-truststore-v1-run-002.stderr.log', None),
 'pressure-work/launcher.sh': (f'{PRESS}/run-002-work/launch-through-guard.sh', None),
 'pressure-work/run-no-nic.sh': (f'{PRESS}/run-002-work/run-full-truststore-v1-no-nic.sh', None),
 'pressure-work/serial.log': (f'{PRESS}/run-002-work/serial.log', None),
 'pressure-work/guest-tool.sh': (f'{PRESS}/run-002-work/tools/guest_full_truststore_v1.sh', None),
 'pressure-work/process-sampler.py': (f'{PRESS}/run-002-work/tools/candidate_process_sampler.py', None),
 'pressure-work/archive-verifier.py': (f'{PRESS}/run-002-work/tools/verify_pressure_v4_archive.py', None),
 'pressure-work/vm-guard.py': (f'{PRESS}/run-002-work/tools/vm_guard.py', None),
 'pressure-work/tools-preparation-receipt.json': (f'{PRESS}/run-002-work/tools/preparation-receipt.json', None),
 'protocol-work/raw-run002.tar.gz': (f'{PROTO}/run002-output/remote-buffer-repair-protocol-v1-3d253911-4486-4ab3-84d3-09f800bdb309.tar.gz', 'e10670caadffb7c025f126b41d604dcf2626f2ef134fdb8b65c3c6e3638b0b41'),
 'protocol-work/raw-run002.receipt.json': (f'{PROTO}/run002-output/remote-buffer-repair-protocol-v1-3d253911-4486-4ab3-84d3-09f800bdb309.receipt.json', 'dcbe9309af5f5d2c19d7c1eed54491649faae06f96b0320ef24c4c19029a24af'),
 'protocol-work/preparation-receipt.json': (f'{PROTO}/run002-work/preparation-receipt.json', '066a8bcc0ddf057048d975022df5085ef1a8a1e7ad6de1aaa7febcc600349d32'),
 'protocol-work/host-guard.json': (f'{PROTO}/run002-work/host-guard-buffer-repair-protocol-v1.json', '87aa0aa376e364c54153863a6ea0b90bc07e3ae09d0127a055deb63937f2e647'),
 'protocol-work/host-guard.stdout.log': (f'{PROTO}/run002-work/host-guard-buffer-repair-protocol-v1.stdout.log', None),
 'protocol-work/host-guard.stderr.log': (f'{PROTO}/run002-work/host-guard-buffer-repair-protocol-v1.stderr.log', None),
 'protocol-work/launcher.sh': (f'{PROTO}/run002-work/launch-through-guard.sh', None),
 'protocol-work/run-no-nic.sh': (f'{PROTO}/run002-work/run-fresh-no-nic.sh', '417d7d66cfa7dce44d5b636d713bff204381b52ef31f87bfa8c3182014aa9530'),
 'protocol-work/serial.log': (f'{PROTO}/run002-work/serial.log', None),
 'protocol-work/guest-tool.sh': (f'{PROTO}/run002-work/tools/guest_remote_protocol_suite.sh', None),
 'protocol-work/tools-preparation-receipt.json': (f'{PROTO}/run002-work/tools/preparation-receipt.json', None),
}

def digest(path: Path) -> tuple[str, int]:
    h=hashlib.sha256(); n=0
    with path.open('rb') as f:
        while b:=f.read(BLOCK): h.update(b); n+=len(b)
    return h.hexdigest(), n

def build():
    if OUT.exists() or OUT.is_symlink(): raise RuntimeError(f'IMMUTABLE_OUTPUT_EXISTS:{OUT}')
    rows=[]; total=0
    for name,(rel,expected) in FILES.items():
        pp=PurePosixPath(name); src=ROOT/rel
        if pp.is_absolute() or '..' in pp.parts or src.is_symlink() or not src.is_file(): raise RuntimeError(f'INVALID_OR_MISSING_MEMBER:{name}:{src}')
        resolved=src.resolve(strict=True)
        if not resolved.is_relative_to(ROOT.resolve()): raise RuntimeError(f'SOURCE_OUTSIDE_ROOT:{src}')
        sha,size=digest(src)
        if size>MAX_MEMBER: raise RuntimeError(f'MEMBER_LIMIT:{name}')
        if expected and sha!=expected: raise RuntimeError(f'PINNED_HASH_MISMATCH:{name}:{sha}')
        total+=size
        if total>MAX_TOTAL: raise RuntimeError('SELECTED_BYTES_LIMIT_512_MIB')
        rows.append({'path':name,'source_path':rel,'sha256':sha,'bytes':size})
    # Add the exact promoted 36-item readiness evidence set as referenced
    # records. Avoid duplicate source files already represented above.
    approved_path='evidence/qualification/memory-probe/full-bootstrap-buffer-repair-v1/local-readiness-approved-v1.json'
    approved=json.loads((ROOT/approved_path).read_text())
    existing_sources={r['source_path'] for r in rows}
    for item in approved.get('evidence',[]):
        rel=item['path']
        if rel in existing_sources:
            continue
        src=ROOT/rel
        if src.is_symlink() or not src.is_file(): raise RuntimeError(f'APPROVED_EVIDENCE_MISSING:{rel}')
        sha,size=digest(src)
        if (sha,size)!=(item.get('sha256'),item.get('bytes')): raise RuntimeError(f'APPROVED_EVIDENCE_IDENTITY_MISMATCH:{rel}')
        member='promoted-readiness/'+rel
        pp=PurePosixPath(member)
        if pp.is_absolute() or '..' in pp.parts: raise RuntimeError(f'UNSAFE_MEMBER:{member}')
        total+=size
        if size>MAX_MEMBER or total>MAX_TOTAL: raise RuntimeError('PROMOTED_EVIDENCE_SIZE_LIMIT')
        rows.append({'path':member,'source_path':rel,'sha256':sha,'bytes':size})
        existing_sources.add(rel)
    idx={'schema_version':1,'status':'LOCAL_SELECTION_PREPARED_NO_AWS','source_freeze_sha256':'4b8ed54372a49ae885e5f874b388a488590bc465dba52b5cf0f8b6abb6b1c6f0','canonical_build_manifest_sha256':'7705b0dde56eb805a37f8e07c9014cabbb58e10dce1ff9ea263bf2c59465f99a','canonical_build_action_id':'ad4680ad1d6d4178a51b59045710f3d0','probe_build_action_id':'99b56859b0b6426ba838a334f8f9097b','protocol_run002_action_id':'34cb1eb2b74e42e2a7695f6e19b4ea74','pressure_run002_action_id':'99f47649b38f4ac68fbff5c9af57f44f','readiness_promotion_action_id':'dc93dfb2661048d3b5fa3b467173ecb8','readiness_candidate_sha256':'cfbf211ba4f1f9d68c40ccaed2bb090c87906d97f17576c654b0fbaf474c65fb','readiness_approved_canonical_sha256':'629444ca6720f3bd5a3340987f5ea7eb36d9bd8407ee99a69f4d97d0d637c310','readiness_promotion_sha256':'cc6f195aa3a84476b09859e20960eaf5d4f7ae717fe4a52d0ab744efa847d6ed','sixcase_candidate_manifest_sha256':'80c05a630a25dd22240a7f0774b7209f826900648aa7cb21f709f7d3d6bd05c4','sixcase_probe_identity_sha256':'ab97987e00869336d43a043108d061652ed1cda46869136bf219e90464b8f857','protocol_run002_raw_sha256':'e10670caadffb7c025f126b41d604dcf2626f2ef134fdb8b65c3c6e3638b0b41','protocol_run002_audit_sha256':'8f6afe358cd4e384b7396d08541f6419106014e248fe216be3d4594f1ef19c8f','pressure_run002_raw_sha256':'7eac7ee3b8e60e7f4d863d6dde3d5a534c192402a429f9b71fd2411498185b8d','pressure_run002_audit_sha256':'5989c281de9dab285adce76d66b3987dc651e5fa017841fcb72bd0cf03a8be75','pressure_run002_strict_verification_sha256':'ed67f8e8ac4ea721120b9c697f1c374e09671f5e86e8076594593bb5215794ec','selected_file_count':len(rows),'selected_bytes':total,'max_selected_bytes':MAX_TOTAL,'destination':{'account':'356764711652','profile':'edinburgh-shyam','region':'us-west-1','bucket':'harsh-lambda-full-v1-356764711652','prefix':'campaigns/lambda-granular-v3-capture-r10/qualification-host/current-protocol-pressure-archive-v1/4b8ed54372a49ae885e5f874b388a488590bc465dba52b5cf0f8b6abb6b1c6f0/7705b0dde56eb805a37f8e07c9014cabbb58e10dce1ff9ea263bf2c59465f99a'},'scope':'Selected evidence packet only; not full closure; local components are not main admission. Historical run001 audits and durable run002 plus promoted readiness evidence are retained. The pressure run002 independent audit is a supplemental local pass; its separate strict-verification result is preserved verbatim.','exclusions':['datasets and dataset payloads','downloaded Docker images and toolchains','overlays and seed media','reserve evidence','model results','QMP socket itself (text pointer files may be retained)'],'files':rows}
    return idx

def main():
    idx=build()
    manifest_path=HERE/'selection-manifest-review-v2.json'
    with manifest_path.open('x') as mf: mf.write(json.dumps(idx,sort_keys=True,indent=2)+'\n')
    OUT.mkdir(mode=0o700)
    data=(json.dumps(idx,sort_keys=True,indent=2)+'\n').encode()
    (OUT/'selection-index.json').write_bytes(data)
    archive=OUT/'current-protocol-pressure-evidence.tar.gz'
    with archive.open('xb') as raw:
        with gzip.GzipFile(filename='',fileobj=raw,mode='wb',compresslevel=1,mtime=0) as gz:
            with tarfile.open(fileobj=gz,mode='w|',format=tarfile.PAX_FORMAT) as tar:
                for row in idx['files']:
                    src=ROOT/row['source_path']; info=tarfile.TarInfo(row['path']); info.size=row['bytes']; info.mode=0o600; info.uid=info.gid=info.mtime=0; info.uname=info.gname=''
                    h=hashlib.sha256(); count=0
                    with src.open('rb') as stream:
                        class HashReader:
                            def read(self, amount=-1):
                                nonlocal count
                                block=stream.read(amount)
                                if block: h.update(block); count+=len(block)
                                return block
                        tar.addfile(info,HashReader())
                    if (h.hexdigest(),count)!=(row['sha256'],row['bytes']): raise RuntimeError(f'INPUT_CHANGED_DURING_ARCHIVE:{row["path"]}')
                info=tarfile.TarInfo('selection-index.json'); info.size=len(data); info.mode=0o600; info.uid=info.gid=info.mtime=0; info.uname=info.gname=''; tar.addfile(info,io.BytesIO(data))
    sha,size=digest(archive)
    if size>MAX_TOTAL: raise RuntimeError('ARCHIVE_SIZE_LIMIT')
    with tarfile.open(archive,'r:gz') as tf:
        seen=set()
        for member in tf:
            pp=PurePosixPath(member.name)
            if not member.isfile() or member.name in seen or pp.is_absolute() or '..' in pp.parts: raise RuntimeError(f'UNSAFE_OR_DUPLICATE_TAR_MEMBER:{member.name}')
            seen.add(member.name)
            f=tf.extractfile(member)
            if f is None: raise RuntimeError(f'UNREADABLE_TAR_MEMBER:{member.name}')
            if member.name!='selection-index.json':
                row=next((r for r in idx['files'] if r['path']==member.name),None)
                if row is None: raise RuntimeError(f'UNEXPECTED_TAR_MEMBER:{member.name}')
                h=hashlib.sha256(); n=0
                while b:=f.read(BLOCK): h.update(b); n+=len(b)
                if (h.hexdigest(),n)!=(row['sha256'],row['bytes']): raise RuntimeError(f'TAR_MEMBER_HASH_MISMATCH:{member.name}')
        if len(seen)!=len(idx['files'])+1 or seen!={r['path'] for r in idx['files']}|{'selection-index.json'}: raise RuntimeError('TAR_MEMBER_SET_MISMATCH')
    receipt={'status':'LOCAL_PACKET_PREPARED_NO_AWS','archive':'current-protocol-pressure-evidence.tar.gz','archive_sha256':sha,'archive_bytes':size,'selection_index_sha256':hashlib.sha256(data).hexdigest(),'selected_file_count':idx['selected_file_count'],'selected_bytes':idx['selected_bytes'],'s3_upload_performed':False}
    (OUT/'preparation-receipt.json').write_text(json.dumps(receipt,sort_keys=True,indent=2)+'\n')
    print(json.dumps(receipt,sort_keys=True))
if __name__=='__main__': main()
