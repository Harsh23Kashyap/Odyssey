"""Short read-only Lambda metadata calls; original Invoke clients are unchanged."""
import contextlib
import copy
import hashlib
import json
import threading
import time
from retry_verifier import need

def metadata_client(config, boto3_module=None):
    if boto3_module is None:
        import boto3 as boto3_module
    from botocore.config import Config
    aws = config['aws']
    need(bool(aws.get('profile')) and bool(aws.get('region')), 'METADATA_NAMED_PROFILE_REQUIRED')
    session = boto3_module.Session(profile_name=aws['profile'], region_name=aws['region'])
    return session.client('lambda', region_name=aws['region'], config=Config(
        connect_timeout=5, read_timeout=10, retries={'total_max_attempts': 3, 'mode': 'standard'}))

class MetadataRoute:
    def __init__(self, config, journal, factory=metadata_client):
        self.config = copy.deepcopy(config)
        self.journal = journal
        self.factory = factory
        self.client = None
        self.lock = threading.Lock()

    def get_function_configuration(self, **kwargs):
        need(set(kwargs) <= {'FunctionName', 'Qualifier'} and isinstance(kwargs.get('FunctionName'), str), 'METADATA_GET_CONFIG_ARGUMENTS')
        started = time.monotonic_ns()
        event = {'operation': 'get_function_configuration', 'arguments': kwargs,
                 'profile': self.config['aws']['profile'], 'region': self.config['aws']['region'],
                 'connect_timeout_seconds': 5, 'read_timeout_seconds': 10,
                 'sdk_total_attempts': 3, 'invoke_client_unchanged': True, 'hard_wall_deadline': False}
        self.journal({'event': 'LAMBDA_METADATA_STARTED', **event})
        try:
            with self.lock:
                if self.client is None:
                    self.client = self.factory(self.config)
            response = self.client.get_function_configuration(**kwargs)
        except BaseException as error:
            details = getattr(error, 'response', {})
            metadata = details.get('ResponseMetadata', {}) if isinstance(details, dict) else {}
            self.journal({'event': 'LAMBDA_METADATA_FAILED', **event,
                          'exception_type': type(error).__name__, 'response_metadata': metadata,
                          'elapsed_ns': time.monotonic_ns() - started})
            raise
        # Configuration may include secret environment values. Record a hash and
        # safe identity/status fields, not the complete configuration document.
        encoded = json.dumps(response, sort_keys=True, separators=(',', ':'), default=str).encode()
        self.journal({'event': 'LAMBDA_METADATA_SUCCEEDED', **event,
                      'response_sha256': hashlib.sha256(encoded).hexdigest(),
                      'response_metadata': response.get('ResponseMetadata'),
                      'function_arn': response.get('FunctionArn'), 'version': response.get('Version'),
                      'code_sha256': response.get('CodeSha256'),
                      'elapsed_ns': time.monotonic_ns() - started})
        return response

class LambdaMetadataProxy:
    def __init__(self, original, route):
        self.original = original
        self.route = route
    def get_function_configuration(self, **kwargs):
        return self.route.get_function_configuration(**kwargs)
    def __getattr__(self, name):
        return getattr(self.original, name)

class SessionMetadataProxy:
    def __init__(self, original, route):
        self.original = original
        self.route = route
    def client(self, service_name, *args, **kwargs):
        client = self.original.client(service_name, *args, **kwargs)
        return LambdaMetadataProxy(client, self.route) if service_name == 'lambda' else client
    def __getattr__(self, name):
        return getattr(self.original, name)

@contextlib.contextmanager
def installed_metadata_clients(controller, config, journal, factory=metadata_client):
    """Patch only returned client routing; restore the original session factory."""
    original = controller.session_clients
    frozen = copy.deepcopy(config)
    route = MetadataRoute(frozen, journal, factory)
    def session_clients(actual_config):
        need(actual_config == frozen, 'METADATA_CONFIG_CHANGED')
        session, invoke, s3, identity = original(actual_config)
        return SessionMetadataProxy(session, route), LambdaMetadataProxy(invoke, route), s3, identity
    controller.session_clients = session_clients
    try:
        yield
    finally:
        controller.session_clients = original
