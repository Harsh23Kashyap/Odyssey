def session_clients(config):
    import boto3
    from botocore.config import Config
    aws = config['aws']
    controls = config['controls']
    session = boto3.Session(profile_name=aws['profile'], region_name=aws['region'])
    identity = session.client('sts').get_caller_identity()
    if identity['Account'] != aws['account']:
        raise ValueError('AWS_ACCOUNT_MISMATCH')
    from auditor_transport import configure_auditor_keepalive
    invoke = configure_auditor_keepalive(session.client('lambda', config=Config(connect_timeout=controls['controller_connect_timeout_seconds'], read_timeout=controls['controller_read_timeout_seconds'], retries={'total_max_attempts': 1})))
    s3 = session.client('s3', config=Config(retries={'total_max_attempts': controls['s3_max_attempts'], 'mode': 'standard'}, s3={'addressing_style': 'path'}))
    return (session, invoke, s3, identity)
