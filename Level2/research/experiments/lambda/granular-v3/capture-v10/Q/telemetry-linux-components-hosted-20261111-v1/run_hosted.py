"""Three bounded Linux component probes; no Lambda or campaign admission."""
import datetime
import hashlib
import json
import os
import platform
import shutil
import subprocess
import urllib.request
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
CAP = HERE.parents[1]


def need(ok, code):
    if not ok:
        raise RuntimeError(code)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def command(argv, out, label, env=None, timeout=180):
    result = subprocess.run(argv, env=env, cwd=out.parent / 'telemetry-component-work', capture_output=True, timeout=timeout)
    (out / (label + '.stdout')).write_bytes(result.stdout)
    (out / (label + '.stderr')).write_bytes(result.stderr)
    need(result.returncode == 0, label.upper() + '_FAILED')
    return result.stdout


def main():
    need(os.environ.get('GITHUB_ACTIONS') == 'true', 'HOSTED_ONLY')
    need(platform.system() == 'Linux' and platform.machine() == 'x86_64', 'LINUX_X86_ONLY')
    need(os.environ.get('GITHUB_REF') == 'refs/heads/codex/lambda-granular-v3-r10', 'BRANCH')
    temp = Path(os.environ['RUNNER_TEMP']).resolve()
    work = temp / 'telemetry-component-work'
    out = temp / 'telemetry-component-results'
    work.mkdir(); out.mkdir()
    pins = json.loads((HERE / 'input-pins.json').read_text())
    for row in pins['files']:
        rel = Path(row['path'])
        need(not rel.is_absolute() and '..' not in rel.parts, 'SOURCE_PATH')
        path = CAP / rel
        need(path.is_file() and not path.is_symlink(), 'SOURCE_REGULAR')
        need(path.stat().st_size == row['bytes'] and digest(path) == row['sha256'], 'SOURCE_DRIFT')
    shutil.copyfile(HERE / 'input-pins.json', out / 'input-pins.json')
    clean = {k: v for k, v in os.environ.items() if not k.startswith(('AWS_', 'COMPONENT_'))}
    clean['CARGO_TARGET_DIR'] = str(work / 'target')
    toolchain = command(['rustc', '--version', '--verbose'], out, 'rustc', clean).decode()
    need('rustc 1.96.0 (ac68faa20' in toolchain, 'RUST_TOOLCHAIN')

    # The URL is a short-lived read-only capability. Never log or archive it.
    url = os.environ['COMPONENT_LAYER_READ_URL']
    need(url.startswith('https://'), 'LAYER_HTTPS')
    layer = work / 'layer.zip'
    with urllib.request.urlopen(url, timeout=30) as source, layer.open('xb') as target:
        count = 0
        while True:
            chunk = source.read(1024 * 1024)
            if not chunk:
                break
            count += len(chunk)
            need(count <= 32 * 1024 * 1024, 'LAYER_DOWNLOAD_CAP')
            target.write(chunk)
    need(digest(layer) == pins['layer_sha256'], 'LAYER_IDENTITY')
    launcher = work / 'telemetry-limit-launcher'
    with zipfile.ZipFile(layer) as archive:
        info = archive.getinfo('extensions/granular-telemetry')
        need(info.file_size == 23632, 'LAUNCHER_SIZE')
        launcher.write_bytes(archive.read(info))
    need(digest(launcher) == pins['launcher_sha256'], 'LAUNCHER_IDENTITY')
    launcher.chmod(0o755)
    layer.unlink()

    worker = work / 'worker'
    (worker / 'src/bin').mkdir(parents=True)
    shutil.copyfile(CAP / 'crates/telemetry-fixed-heap/Cargo.toml', worker / 'Cargo.toml')
    shutil.copyfile(CAP / 'crates/telemetry-fixed-heap/src/lib.rs', worker / 'src/lib.rs')
    shutil.copyfile(CAP / pins['worker_probe'], worker / 'src/bin/heap_qualify.rs')
    helper = work / 'helper'
    (helper / 'src').mkdir(parents=True)
    (helper / 'Cargo.toml').write_text('[package]\nname="helper-cap-component"\nversion="0.1.0"\nedition="2021"\n[dependencies]\nlibc="=0.2.189"\n')
    shutil.copyfile(CAP / 'src/bin/telemetry_extension_allocator.rs', helper / 'src/telemetry_extension_allocator.rs')
    shutil.copyfile(CAP / pins['helper_probe'], helper / 'src/main.rs')
    # Dependency provisioning precedes network-isolated execution. Both builds
    # use the resulting lockfiles offline; no AWS credentials reach either.
    for name, root in [('worker', worker), ('helper', helper)]:
        command(['cargo', 'fetch', '--manifest-path', str(root / 'Cargo.toml')], out, name + '-fetch', clean)
        command(['cargo', 'build', '--offline', '--locked', '--release', '--target', 'x86_64-unknown-linux-gnu', '-j', '2', '--manifest-path', str(root / 'Cargo.toml')], out, name + '-build', clean)
        shutil.copyfile(root / 'Cargo.lock', out / (name + '-Cargo.lock'))
    payload = work / 'as-payload'
    payload.mkdir()
    command(['cc', '-O2', '-Wall', '-Wextra', '-Werror', '-fno-builtin-malloc', '-fno-builtin-free', str(CAP / pins['as_probe']), '-o', str(payload / 'telemetry-extension')], out, 'native-build', clean)
    binaries = {'worker': work / 'target/x86_64-unknown-linux-gnu/release/heap_qualify', 'helper': work / 'target/x86_64-unknown-linux-gnu/release/helper-cap-component', 'native': launcher}
    reports = {}
    for name, binary in binaries.items():
        # A fresh network namespace has no external interfaces. The native
        # probe additionally receives the unmodified launcher's hardcoded path
        # via a private mount, which disappears with the namespace.
        script = 'mount --make-rprivate /; '
        if name == 'native':
            script += 'mkdir -p /opt/granular-telemetry; mount --bind "$1" /opt/granular-telemetry; shift; '
        script += 'exec prlimit --as=268435456 --cpu=20 -- "$@"'
        args = [str(binary)] + (['--run'] if name == 'worker' else [])
        mount_arg = [str(payload)] if name == 'native' else []
        argv = ['sudo', '-n', 'unshare', '--net', '--mount', '--fork', '--', '/usr/bin/env', '-i', 'PATH=/usr/bin:/bin', '/bin/sh', '-ec', script, 'component'] + mount_arg + args
        raw = command(argv, out, name + '-run', timeout=30)
        reports[name] = json.loads(raw)
    native_stderr = (out / 'native-run.stderr').read_text()
    need('GRANULAR_TELEMETRY_LAUNCHER_RLIMIT_AS requested_bytes=41943040 effective_bytes=41943040 hard_bytes=41943040' in native_stderr, 'LAUNCHER_READBACK_MARKER')
    w, h, a = (reports[n] for n in ('worker', 'helper', 'native'))
    need(w['result'] == 'pass' and w['cap_bytes'] == 16777216 and w['denied_allocations'] > 0 and w['charged_live_final_bytes'] == 0 and w['charged_peak_bytes'] <= w['cap_bytes'] and w['charged_saturation_permille'] >= 900, 'WORKER_RESULT')
    need(h['status'] == 'PASS_COMPONENT_ONLY' and h['cap_bytes'] == 32505856 and h['denied_allocations'] > 0 and h['high_water_bytes'] <= h['cap_bytes'] and h['recovery_after_denial'], 'HELPER_RESULT')
    need(a['status'] == 'PASS' and a['effective_before_bytes'] == 41943040 and a['hard_before_bytes'] == 41943040 and a['malloc_failed'] and a['mmap_failed'] and a['caps_unchanged'], 'NATIVE_RESULT')
    result = {'schema': 'linux-telemetry-components-result-v1', 'status': 'THREE_COMPONENTS_PASSED_NOT_FULL_NATIVE_ADMISSION', 'utc': datetime.datetime.now(datetime.timezone.utc).isoformat(), 'host': {'os': platform.system(), 'arch': platform.machine(), 'kernel': platform.release(), 'rustc': toolchain}, 'github': {k: os.environ[k] for k in ['GITHUB_RUN_ID', 'GITHUB_RUN_ATTEMPT', 'GITHUB_SHA', 'GITHUB_WORKFLOW_REF']}, 'binaries': {n: {'sha256': digest(p), 'bytes': p.stat().st_size} for n, p in binaries.items()}, 'native_probe_sha256': digest(payload / 'telemetry-extension'), 'reports': reports, 'network_isolation': 'sudo unshare --net for each execution; env -i; separate private mount namespace', 'execution_as_ceiling_bytes': 268435456, 'actual_helper_pressure_tested': False, 'lambda_invoked': False, 'campaign_admission': False, 'physical_rss_hard_cap': False}
    (out / 'result.json').write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result, sort_keys=True))
    archive_path = work / 'component-results.zip'
    members = []
    total = 0
    with zipfile.ZipFile(archive_path, 'x', compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(out.iterdir()):
            need(path.is_file() and not path.is_symlink(), 'RESULT_MEMBER_REGULAR')
            total += path.stat().st_size
            need(total <= 2 * 1024 * 1024, 'RESULT_BYTES_CAP')
            members.append({'path': path.name, 'bytes': path.stat().st_size, 'sha256': digest(path)})
            archive.write(path, path.name)
        archive.writestr('archive-members.json', json.dumps({'members': members}, sort_keys=True))
    need(archive_path.stat().st_size <= 2 * 1024 * 1024, 'RESULT_ARCHIVE_CAP')
    upload_url = os.environ['COMPONENT_RESULT_WRITE_URL']
    need(upload_url.startswith('https://'), 'RESULT_HTTPS')
    request = urllib.request.Request(upload_url, data=archive_path.read_bytes(), method='PUT', headers={'Content-Type': 'application/zip', 'If-None-Match': '*'})
    with urllib.request.urlopen(request, timeout=30) as uploaded:
        need(uploaded.status == 200, 'RESULT_UPLOAD')
    print(json.dumps({'schema': 'component-result-archive-upload-v1', 'status': 'PUT_COMPLETED_REQUIRES_ROOT_FULL_GET', 'run_id': os.environ['GITHUB_RUN_ID'], 'bytes': archive_path.stat().st_size, 'sha256': digest(archive_path), 'member_count': len(members)}))


if __name__ == '__main__':
    main()
