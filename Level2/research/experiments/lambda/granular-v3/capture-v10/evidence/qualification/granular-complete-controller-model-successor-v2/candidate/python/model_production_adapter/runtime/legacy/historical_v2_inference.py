"""Pure, versioned inference shared by fitting, reports and snapshot verification.

All features are raw pre-execution values. Version 1 intentionally applies no
feature transforms, preserving the archived control's arithmetic and clipping.
"""
import math

RAW_FEATURES = frozenset((
    'input_bytes', 'input_rows', 'object_count', 'memory_mb', 'target_partitions',
    'scans', 'joins', 'sorts', 'aggregates', 'repartitions',
    'projected_column_fraction',
))
DERIVED_FEATURES = {
    'byte_ram_ratio': {'operation': 'divide', 'numerator': 'input_bytes',
                       'denominator': 'memory_mb', 'denominator_multiplier': 1048576},
}
STAGES = {
    'B': ('fetch', 'execution', 'other_sequential_stages'),
    'C': ('fetch', 'execution', 'verification', 'remaining'),
}
LEGACY_STAGES = STAGES['B']


def number(value, context):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f'{context} must be numeric')
    result = float(value)
    if not math.isfinite(result):
        raise ValueError(f'{context} must be finite')
    return result


def transform_features(specs, raw_features):
    """Return ordered transformed values without altering the observed features."""
    if not isinstance(raw_features, dict):
        raise ValueError('raw features must be an object')
    values = []
    for spec in specs:
        source = spec['source']
        if source == 'byte_ram_ratio':
            memory = number(raw_features.get('memory_mb'), 'memory_mb')
            byte_count = number(raw_features.get('input_bytes'), 'input_bytes')
            if memory <= 0 or byte_count < 0:
                raise ValueError('invalid byte_ram_ratio domain')
            value = byte_count / (memory * 1048576.0)
        else:
            if source not in RAW_FEATURES:
                raise ValueError(f'unknown feature source: {source}')
            value = number(raw_features.get(source), source)
            if value < 0 or (source in ('memory_mb', 'target_partitions') and value == 0):
                raise ValueError(f'invalid feature domain: {source}')
            if source == 'projected_column_fraction' and value > 1:
                raise ValueError('projected_column_fraction must be in [0,1]')
        transform = spec['transform']
        if transform == 'log1p':
            if value < 0:
                raise ValueError('invalid log1p domain')
            value = math.log1p(value)
        elif transform == 'log':
            if value <= 0:
                raise ValueError('invalid log domain')
            value = math.log(value)
        elif transform != 'identity':
            raise ValueError(f'unknown feature transform: {transform}')
        if not math.isfinite(value):
            raise ValueError('nonfinite transformed feature')
        values.append(value)
    return values


def validate_model(model, version):
    if version not in (1, 2) or not isinstance(model, dict):
        raise ValueError('unsupported model format')
    names = model.get('features')
    if (not isinstance(names, list) or not names or
            any(not isinstance(name, str) or not name for name in names) or
            len(names) != len(set(names))):
        raise ValueError('invalid ordered model features')
    for field in ('mean', 'std', 'coefficients'):
        values = model.get(field)
        if not isinstance(values, list) or len(values) != len(names):
            raise ValueError(f'malformed model {field} array')
        for value in values:
            numeric = number(value, field)
            if field == 'std' and numeric <= 0:
                raise ValueError('invalid frozen model standard deviation')
    number(model.get('intercept'), 'intercept')
    if model.get('target_transform') != 'log1p_ns':
        raise ValueError('unsupported timing transform')
    if version == 2:
        specs = model.get('feature_specs')
        if (not isinstance(specs, list) or len(specs) != len(names) or
                any(not isinstance(spec, dict) or set(spec) != {'name', 'source', 'transform'}
                    for spec in specs)):
            raise ValueError('malformed ordered feature specifications')
        if [spec['name'] for spec in specs] != names:
            raise ValueError('feature specification order mismatch')
        for spec in specs:
            if not isinstance(spec['source'], str) or spec['source'] not in RAW_FEATURES | {'byte_ram_ratio'}:
                raise ValueError('unknown feature source')
            if not isinstance(spec['transform'], str) or spec['transform'] not in ('identity', 'log1p', 'log'):
                raise ValueError('unknown feature transform')
    else:
        if 'feature_specs' in model:
            raise ValueError('version 1 may not contain transformed features')
        if any(name not in RAW_FEATURES for name in names):
            raise ValueError('unknown legacy feature source')
    return model


def predict_model(model, raw_features, version=1):
    validate_model(model, version)
    if version == 1:
        values = transform_features([{'name': name, 'source': name, 'transform': 'identity'}
                                     for name in model['features']], raw_features)
    else:
        values = transform_features(model['feature_specs'], raw_features)
    score = float(model['intercept'])
    # The archived control uses sequential additions rather than a BLAS dot.
    for index, value in enumerate(values):
        score += ((value - float(model['mean'][index])) /
                  float(model['std'][index])) * float(model['coefficients'][index])
    if not math.isfinite(score):
        raise ValueError('nonfinite model score')
    return max(0.0, math.expm1(min(700.0, max(-20.0, score))))


def bundle_version(bundle):
    if not isinstance(bundle, dict):
        raise ValueError('frozen manifest must be an object')
    version = bundle.get('model_format_version', 1 if bundle.get('schema_version') == 1 else None)
    if type(version) is not int or version not in (1, 2):
        raise ValueError('unsupported model format version')
    if type(bundle.get('schema_version')) is not int or bundle.get('schema_version') != version:
        raise ValueError('schema/model format version mismatch')
    if bundle.get('status') != 'FROZEN' or bundle.get('selection_block') != 'discovery':
        raise ValueError('invalid frozen manifest status/selection block')
    return version


def validate_bundle(bundle):
    version = bundle_version(bundle)
    if version == 1:
        if not isinstance(bundle.get('models'), dict) or set(bundle['models']) != set(LEGACY_STAGES):
            raise ValueError('invalid legacy stage set')
        for stage in LEGACY_STAGES:
            validate_model(bundle['models'][stage]['model'], 1)
        return bundle
    if bundle.get('purpose') not in ('HISTORICAL_SEED', 'CONFIRMATION'):
        raise ValueError('invalid frozen model purpose')
    if bundle.get('campaign_id') != 'lambda-model-v2':
        raise ValueError('invalid frozen model campaign')
    if bundle.get('selected_candidate') not in ('B', 'C'):
        raise ValueError('invalid selected candidate')
    if (bundle.get('derived_features') != DERIVED_FEATURES or
            type(bundle['derived_features']['byte_ram_ratio']['denominator_multiplier']) is not int):
        raise ValueError('unsupported derived feature definitions')
    candidates = bundle.get('candidates')
    if not isinstance(candidates, dict) or set(candidates) != {'A', 'B', 'C'}:
        raise ValueError('frozen bundle must contain exactly A, B and C')
    control = candidates['A']
    if (not isinstance(control, dict) or type(control.get('model_format_version')) is not int or
            control.get('model_format_version') != 1 or not isinstance(control.get('models'), dict) or
            set(control['models']) != set(LEGACY_STAGES)):
        raise ValueError('invalid original control')
    for stage in LEGACY_STAGES:
        validate_model(control['models'][stage]['model'], 1)
    for candidate, expected in STAGES.items():
        if not isinstance(candidates[candidate], dict):
            raise ValueError('invalid candidate specification')
        stages = candidates[candidate].get('stages')
        if (not isinstance(stages, list) or any(not isinstance(item, dict) for item in stages) or
                tuple(item.get('name') for item in stages) != expected):
            raise ValueError('invalid ordered candidate stages')
        for item in stages:
            validate_model(item.get('model'), 2)
    return bundle


def predict_bundle(bundle, raw_features):
    validate_bundle(bundle)
    if bundle_version(bundle) == 1:
        candidates = {'A': {'model_format_version': 1, 'models': bundle['models']}}
    else:
        candidates = bundle['candidates']
    results = {}
    for name, candidate in candidates.items():
        if name == 'A':
            stages = [(stage, candidate['models'][stage]['model']) for stage in LEGACY_STAGES]
            version = 1
        else:
            stages = [(item['name'], item['model']) for item in candidate['stages']]
            version = 2
        predicted = {f'{stage}_ns': predict_model(model, raw_features, version) for stage, model in stages}
        predicted['handler_ns'] = sum(predicted.values())
        if not math.isfinite(predicted['handler_ns']):
            raise ValueError('nonfinite summed handler prediction')
        results[name] = predicted
    return results


def predict_selected(bundle, raw_features):
    predictions = predict_bundle(bundle, raw_features)
    candidate = 'A' if bundle_version(bundle) == 1 else bundle['selected_candidate']
    return predictions[candidate]
