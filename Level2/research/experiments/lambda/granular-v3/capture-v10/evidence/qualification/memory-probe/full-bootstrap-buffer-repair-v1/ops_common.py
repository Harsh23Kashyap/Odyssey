"""Shared exact-build checks for buffer-repair offline fixture preparation."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
HEX64 = re.compile(r'^[0-9a-f]{64}$')
HEX32 = re.compile(r'^[0-9a-f]{32}$')
EXPECTED_BUILD_ACTION = 'ad4680ad1d6d4178a51b59045710f3d0'
EXPECTED_FREEZE_SHA256 = '4b8ed54372a49ae885e5f874b388a488590bc465dba52b5cf0f8b6abb6b1c6f0'
EXPECTED_MANIFEST_SHA256 = '7705b0dde56eb805a37f8e07c9014cabbb58e10dce1ff9ea263bf2c59465f99a'
EXPECTED_FREEZE_ACTION = '03e262ec3d6d4898b2c69f32d755b86b'


def sha(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def ident(path: Path) -> dict:
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise ValueError(f'EXPECTED_REGULAR_NON_SYMLINK_FILE:{path}')
    return {'path': str(path.resolve()), 'bytes': path.stat().st_size, 'sha256': sha(path)}


def json_object(path: Path) -> dict:
    value = json.loads(Path(path).read_text(encoding='utf-8'))
    if not isinstance(value, dict):
        raise ValueError(f'EXPECTED_JSON_OBJECT:{path}')
    return value


def checked_build(build_action: str, expected_manifest_sha256: str):
    if build_action != EXPECTED_BUILD_ACTION:
        raise ValueError('BUILD_ACTION_DIFFERS_FROM_BUFFER_REPAIR_V1_PIN')
    if expected_manifest_sha256 != EXPECTED_MANIFEST_SHA256:
        raise ValueError('BUILD_MANIFEST_DIFFERS_FROM_BUFFER_REPAIR_V1_PIN')
    if not HEX64.fullmatch(expected_manifest_sha256):
        raise ValueError('EXPECTED_MANIFEST_SHA256_REQUIRED')
    freeze_path = ROOT / 'evidence/source/freeze.json'
    manifest_path = ROOT / 'evidence/build/manifest.json'
    freeze_id, manifest_id = ident(freeze_path), ident(manifest_path)
    if freeze_id['sha256'] != EXPECTED_FREEZE_SHA256:
        raise ValueError('CURRENT_SOURCE_FREEZE_DIFFERS_FROM_BUFFER_REPAIR_V1_PIN')
    if manifest_id['sha256'] != expected_manifest_sha256:
        raise ValueError('CURRENT_BUILD_MANIFEST_DIFFERS_FROM_EXPLICIT_EXPECTED_SHA256')
    freeze_terminal_path = ROOT / 'evidence/actions' / EXPECTED_FREEZE_ACTION / 'terminal.json'
    ident(freeze_terminal_path)
    freeze_terminal = json_object(freeze_terminal_path)
    if (freeze_terminal.get('operation') != 'freeze-source' or freeze_terminal.get('status') != 'SUCCEEDED'
            or not any(isinstance(row, dict) and row.get('sha256') == freeze_id['sha256']
                       for row in freeze_terminal.get('outputs', []))):
        raise ValueError('SOURCE_FREEZE_ACTION_DOES_NOT_BIND_EXPECTED_FREEZE')
    manifest = json_object(manifest_path)
    if manifest.get('source_freeze_sha256') != freeze_id['sha256']:
        raise ValueError('BUILD_MANIFEST_DOES_NOT_BIND_CURRENT_SOURCE_FREEZE')
    if not HEX32.fullmatch(build_action or ''):
        raise ValueError('BUILD_ACTION_ID_INVALID')
    terminal_path = ROOT / 'evidence/actions' / build_action / 'terminal.json'
    terminal_id = ident(terminal_path)
    terminal = json_object(terminal_path)
    if (terminal.get('operation') != 'build' or terminal.get('status') != 'SUCCEEDED'
            or terminal.get('result', {}).get('status') != 'BUILT_NOT_DEPLOYED'):
        raise ValueError('BUILD_ACTION_NOT_SUCCESSFUL_NONDEPLOYMENT')
    if not any(isinstance(row, dict) and row.get('path', '').endswith('/build/manifest.json')
               and row.get('sha256') == manifest_id['sha256'] and row.get('bytes') == manifest_id['bytes']
               for row in terminal.get('outputs', [])):
        raise ValueError('BUILD_ACTION_DOES_NOT_BIND_EXPECTED_MANIFEST')
    return freeze_path, manifest_path, manifest, terminal_path, terminal, freeze_id, manifest_id, terminal_id


def artifact(root: Path, relative: str, expected_sha: str) -> dict:
    rel = Path(relative)
    if rel.is_absolute() or '..' in rel.parts:
        raise ValueError('BUILD_ARTIFACT_PATH_UNSAFE')
    path = Path(root) / rel
    current = Path(root)
    for part in rel.parts:
        current = current / part
        if current.is_symlink():
            raise ValueError('BUILD_ARTIFACT_PATH_SYMLINK')
    result = ident(path)
    if result['sha256'] != expected_sha:
        raise ValueError('BUILD_ARTIFACT_SHA_MISMATCH:' + relative)
    return result
