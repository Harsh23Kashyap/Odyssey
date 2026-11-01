"""Immutable local identity and receipt validation for versioned deployments."""
from __future__ import annotations

import hashlib
import json
import re
import base64
from dataclasses import dataclass
from pathlib import Path


_SHA256 = re.compile(r'^[0-9a-f]{64}$')
_LAMBDA_NAME = re.compile(r'^[A-Za-z0-9_-]{1,64}$')


def _file_sha(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def _contained_regular_file(root, candidate, label, root_alias=None):
    """Check lexical containment and every path component before resolving."""
    root = Path(root)
    candidate = Path(candidate)
    if not candidate.is_absolute():
        candidate = root / candidate
    component_root = root
    try:
        relative = candidate.relative_to(root)
    except ValueError:
        if root_alias is None:
            raise ValueError('DEPLOYMENT_GENERATION_' + label + '_INVALID')
        try:
            relative = candidate.relative_to(root_alias)
            component_root = root_alias
        except ValueError as exc:
            raise ValueError('DEPLOYMENT_GENERATION_' + label + '_INVALID') from exc
    if '..' in relative.parts:
        raise ValueError('DEPLOYMENT_GENERATION_' + label + '_INVALID')
    current = component_root
    for part in relative.parts:
        current = current / part
        if current.is_symlink():
            raise ValueError('DEPLOYMENT_GENERATION_' + label + '_SYMLINK')
    if not candidate.is_file():
        raise ValueError('DEPLOYMENT_GENERATION_' + label + '_INVALID')
    return candidate


@dataclass(frozen=True)
class DeploymentGeneration:
    source_freeze_sha256: str
    build_manifest_sha256: str
    worker_package_sha256: str
    telemetry_layer_sha256: str | None
    function_prefix: str
    directory: Path


def resolve_generation(root, config, worker_package, layer_package=None):
    """Bind the active source freeze, build manifest and exact package bytes."""
    root_alias = Path(root).absolute()
    root = root_alias.resolve()
    freeze = root / 'evidence/source/freeze.json'
    manifest_path = root / 'evidence/build/manifest.json'
    try:
        freeze = _contained_regular_file(root, freeze, 'SOURCE_FREEZE', root_alias)
        manifest_path = _contained_regular_file(root, manifest_path, 'BUILD_MANIFEST', root_alias)
    except ValueError as exc:
        raise ValueError('DEPLOYMENT_GENERATION_SOURCE_OR_BUILD_MANIFEST_MISSING') from exc
    source_sha = _file_sha(freeze)
    manifest_sha = _file_sha(manifest_path)
    try:
        manifest = json.loads(manifest_path.read_text())
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError('DEPLOYMENT_GENERATION_BUILD_MANIFEST_INVALID') from exc
    if not isinstance(manifest, dict):
        raise ValueError('DEPLOYMENT_GENERATION_BUILD_MANIFEST_INVALID')
    if manifest.get('source_freeze_sha256') != source_sha:
        raise ValueError('DEPLOYMENT_GENERATION_BUILD_SOURCE_MISMATCH')
    worker_package = _contained_regular_file(root, worker_package, 'WORKER_PACKAGE', root_alias)
    worker_sha = _file_sha(worker_package)
    if manifest.get('package_sha256') != worker_sha:
        raise ValueError('DEPLOYMENT_GENERATION_WORKER_BUILD_IDENTITY_MISMATCH')
    layer_sha = None
    if layer_package is not None:
        layer_package = _contained_regular_file(root, layer_package, 'LAYER_PACKAGE', root_alias)
        layer_sha = _file_sha(layer_package)
        if manifest.get('telemetry_layer_sha256') != layer_sha:
            raise ValueError('DEPLOYMENT_GENERATION_LAYER_BUILD_IDENTITY_MISMATCH')
    elif manifest.get('telemetry_layer_sha256') is not None:
        raise ValueError('DEPLOYMENT_GENERATION_UNEXPECTED_BUILD_LAYER')
    base = config['aws']['function_prefix']
    prefix = f'{base}-g{source_sha[:12]}-{manifest_sha[:8]}'
    if not _LAMBDA_NAME.fullmatch(prefix):
        raise ValueError('DEPLOYMENT_GENERATION_FUNCTION_PREFIX_INVALID_OR_TOO_LONG')
    for memory in config['matrix']['memory_mb']:
        if not _LAMBDA_NAME.fullmatch(f'{prefix}-m{memory}'):
            raise ValueError('DEPLOYMENT_GENERATION_FUNCTION_NAME_INVALID_OR_TOO_LONG')
    if layer_sha is not None and not _LAMBDA_NAME.fullmatch(prefix + '-telemetry'):
        raise ValueError('DEPLOYMENT_GENERATION_LAYER_NAME_INVALID_OR_TOO_LONG')
    directory = root / 'evidence/deployment/generations' / source_sha / manifest_sha
    current = root
    for part in directory.relative_to(root).parts:
        current = current / part
        if current.is_symlink():
            raise ValueError('DEPLOYMENT_GENERATION_DIRECTORY_SYMLINK')
    return DeploymentGeneration(source_sha, manifest_sha, worker_sha, layer_sha, prefix, directory)


def generation_index_path(generation):
    return generation.directory / 'index.json'


def validate_generation_index(index, generation, config):
    """Reject stale, mixed, tampered, or legacy generation records before use."""
    if not isinstance(index, dict):
        raise ValueError('DEPLOYMENT_GENERATION_IDENTITY_MISMATCH')
    identity = index.get('generation')
    expected = {
        'source_freeze_sha256': generation.source_freeze_sha256,
        'build_manifest_sha256': generation.build_manifest_sha256,
        'worker_package_sha256': generation.worker_package_sha256,
        'telemetry_layer_sha256': generation.telemetry_layer_sha256,
        'function_prefix': generation.function_prefix,
    }
    if index.get('schema_version') != 1 or identity != expected:
        raise ValueError('DEPLOYMENT_GENERATION_IDENTITY_MISMATCH')
    if index.get('account') != config['aws']['account']:
        raise ValueError('DEPLOYMENT_GENERATION_ACCOUNT_MISMATCH')
    rows = index.get('functions')
    memories = config['matrix']['memory_mb']
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows) or [row.get('memory_mb') for row in rows] != memories:
        raise ValueError('DEPLOYMENT_GENERATION_FUNCTION_SET_MISMATCH')
    for row in rows:
        if (row.get('source_freeze_sha256') != expected['source_freeze_sha256']
                or row.get('build_manifest_sha256') != expected['build_manifest_sha256']
                or row.get('package_sha256') != expected['worker_package_sha256']
                or row.get('telemetry_layer_sha256') != expected['telemetry_layer_sha256']
                or row.get('function_name') != f"{generation.function_prefix}-m{row['memory_mb']}"):
            raise ValueError('DEPLOYMENT_GENERATION_FUNCTION_IDENTITY_MISMATCH')
        if not str(row.get('version', '')).isdigit() or int(row['version']) < 1:
            raise ValueError('DEPLOYMENT_GENERATION_VERSION_INVALID')
        actual = row.get('configuration')
        expected_code = base64.b64encode(bytes.fromhex(generation.worker_package_sha256)).decode()
        if (not isinstance(actual, dict) or actual.get('FunctionName') != row['function_name']
                or actual.get('CodeSha256') != expected_code):
            raise ValueError('DEPLOYMENT_GENERATION_CONFIGURATION_RECEIPT_MISMATCH')
        if not isinstance(actual.get('Layers', []), list) or any(not isinstance(item, dict) for item in actual.get('Layers', [])):
            raise ValueError('DEPLOYMENT_GENERATION_CONFIGURATION_RECEIPT_MISMATCH')
    layer = index.get('telemetry_layer')
    if generation.telemetry_layer_sha256 is None:
        if layer is not None:
            raise ValueError('DEPLOYMENT_GENERATION_UNEXPECTED_LAYER')
    elif (not isinstance(layer, dict) or layer.get('layer_name') != generation.function_prefix + '-telemetry'
          or layer.get('source_freeze_sha256') != generation.source_freeze_sha256
          or layer.get('build_manifest_sha256') != generation.build_manifest_sha256
          or layer.get('package_sha256') != generation.telemetry_layer_sha256):
        raise ValueError('DEPLOYMENT_GENERATION_LAYER_IDENTITY_MISMATCH')
    if layer is not None:
        version = layer.get('version')
        if isinstance(version, bool) or not isinstance(version, int) or version < 1:
            raise ValueError('DEPLOYMENT_GENERATION_LAYER_REFERENCE_MISMATCH')
        expected_arn = (f"arn:aws:lambda:{config['aws']['region']}:{config['aws']['account']}"
                        f":layer:{generation.function_prefix}-telemetry:{version}")
        if (not isinstance(layer.get('arn'), str) or layer['arn'] != expected_arn
                or any(row.get('telemetry_layer_arn') != layer['arn'] for row in rows)):
            raise ValueError('DEPLOYMENT_GENERATION_LAYER_REFERENCE_MISMATCH')
    expected_layers = [layer['arn']] if layer is not None else []
    for row in rows:
        actual_layers = row.get('configuration', {}).get('Layers', [])
        if (not isinstance(actual_layers, list) or any(not isinstance(entry, dict) for entry in actual_layers)
                or [entry.get('Arn') for entry in actual_layers] != expected_layers
                or row.get('telemetry_layer_arn') != (layer['arn'] if layer is not None else None)):
            raise ValueError('DEPLOYMENT_GENERATION_CONFIGURATION_LAYER_MISMATCH')
    return index


def load_generation_index(generation, config):
    path = generation_index_path(generation)
    current = generation.directory.parents[2]
    for part in generation.directory.relative_to(current).parts:
        current = current / part
        if current.is_symlink():
            raise ValueError('DEPLOYMENT_GENERATION_DIRECTORY_SYMLINK')
    if path.is_symlink() or not path.is_file():
        raise ValueError('DEPLOYMENT_GENERATION_INDEX_MISSING')
    try:
        index = json.loads(path.read_text())
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError('DEPLOYMENT_GENERATION_INDEX_INVALID') from exc
    return validate_generation_index(index, generation, config)
