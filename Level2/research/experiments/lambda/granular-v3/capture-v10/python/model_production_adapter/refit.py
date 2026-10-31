"""Reproduce a frozen discovery fit without opening confirmation or reserve inputs."""
import copy


def reproduce(pipeline, root, bundle, store, catalog, old):
    """Require byte-equivalent canonical model content; publish no replacement model.

    The schema-four fitting route has no creation clock. All coefficient arrays,
    preprocessing, validation folds, selected candidates and source identities
    must therefore reproduce exactly in the archived pinned numerical runtime.
    A platform-dependent numerical difference is a failed exact reproduction,
    never permission to change the frozen model or tune on confirmation.
    """
    with pipeline.offline():
        pipeline.validate_production(bundle, old)
        pipeline.f.need(bundle.get('schema_version') == 4, 'REFIT_SCHEMA_FOUR_REQUIRED')
        manifest = copy.deepcopy(bundle['production_input_manifest'])
        pipeline.f.need(manifest['block'] == 'discovery', 'REFIT_DISCOVERY_ONLY')
        auxiliary = copy.deepcopy(bundle.get('auxiliary_input_manifest'))
        if auxiliary is not None:
            pipeline.f.need(auxiliary['block'] == 'auxiliary', 'REFIT_AUXILIARY_ONLY')
        # Recreate the original pre-auxiliary store rather than feeding the
        # enriched frozen store through auxiliary admission a second time.
        original_store = pipeline.c.verified_main_store(root)
        variants = tuple(v for v in pipeline.c.ORDER
                         if v in bundle['objectives']['handler_ns']['results'])
        rebuilt = pipeline.freeze_discovery(root, manifest, original_store, catalog,
                                            old, variants=variants,
                                            auxiliary_manifest=auxiliary)
        pipeline.f.need(rebuilt == bundle, 'OFFLINE_DISCOVERY_REFIT_MISMATCH')
        return {'schema_version': 1,
                'status': 'EXACT_DISCOVERY_FIT_REPRODUCED',
                'model_sha256': bundle['model_sha256'],
                'production_input_manifest_sha256': manifest['manifest_sha256'],
                'comparison': 'Entire frozen bundle including coefficients, folds, selections and preprocessing',
                'replacement_model_written': False,
                'confirmation_or_reserve_read': False,
                'network': 'PYTHON_SOCKET_SUBPROCESS_DENIED_NOT_OS_SANDBOX'}
