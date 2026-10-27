"""Actual botocore exception and malformed-error-envelope regressions; no network."""
import importlib.util
from pathlib import Path
import sys
import unittest
from botocore.exceptions import ReadTimeoutError, ClientError

HERE=Path(__file__).resolve()
for ancestor in HERE.parents:
    if (ancestor/'python/trace_reader.py').is_file():
        sys.path.insert(0,str(ancestor/'python'))
        break
SPEC=importlib.util.spec_from_file_location('staged_auditor_null',HERE.parents[1]/'python/archive_auditor_session.py')
client=importlib.util.module_from_spec(SPEC);SPEC.loader.exec_module(client)

class FailingS3:
    def __init__(self,error):self.error=error;self.calls=0
    def get_object(self,**kwargs):self.calls+=1;raise self.error

class EnvelopeError(Exception):
    def __init__(self,response):self.response=response

def session(error):
    obj=object.__new__(client.SessionClient)
    obj.s3=FailingS3(error);obj.binding={'bucket':'fixture-only'}
    return obj

class NullResponseTests(unittest.TestCase):
    def assert_failed(self,error,allow_missing):
        obj=session(error)
        with self.assertRaises(client.SessionAuditError) as caught:
            obj._get_json('not-a-real-key',allow_missing=allow_missing)
        self.assertEqual(str(caught.exception),'SESSION_OBJECT_GET_FAILED')
        self.assertIs(caught.exception.__cause__,error)
        self.assertEqual(obj.s3.calls,1,'transport errors must not be retried')

    def test_actual_botocore_read_timeout_preserved_with_and_without_missing_option(self):
        for missing in (False,True):
            with self.subTest(allow_missing=missing):
                error=ReadTimeoutError(endpoint_url='https://example.invalid')
                self.assertIsNone(error.response)
                self.assert_failed(error,missing)

    def test_missing_and_malformed_response_shapes_are_failures(self):
        for response in (None,False,0,'404',[],['404'],{'Error':None},
                         {'Error':[]},{'Error':'NoSuchKey'},
                         {'ResponseMetadata':None},{'ResponseMetadata':[]},
                         {'Error':{'Code':'AccessDenied'},'ResponseMetadata':{'HTTPStatusCode':403}},
                         {'Error':{'Code':None},'ResponseMetadata':{'HTTPStatusCode':None}}):
            for missing in (False,True):
                with self.subTest(response=response,allow_missing=missing):
                    self.assert_failed(EnvelopeError(response),missing)
        self.assert_failed(RuntimeError('no response attribute'),True)

    def test_allow_missing_accepts_only_existing_explicit_not_found_signals(self):
        responses=[{'Error':{'Code':code}} for code in ('NoSuchKey','NotFound','404')]
        responses += [{'ResponseMetadata':{'HTTPStatusCode':404}},
                      {'Error':None,'ResponseMetadata':{'HTTPStatusCode':404}},
                      {'Error':{'Code':'NoSuchKey'},'ResponseMetadata':None}]
        for response in responses:
            with self.subTest(response=response):
                error=ClientError(response,'GetObject') if isinstance(response.get('Error'),dict) and response.get('ResponseMetadata',{}) is not None else EnvelopeError(response)
                obj=session(error)
                self.assertIsNone(obj._get_json('fixture',allow_missing=True))
                self.assertEqual(obj.s3.calls,1)
                self.assert_failed(error,False)

if __name__=='__main__':unittest.main()
