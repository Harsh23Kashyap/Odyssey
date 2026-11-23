import json
import socket
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest.mock import patch
import boto3
from botocore.config import Config
from auditor_transport_candidate import configure_auditor_keepalive

class Tests(unittest.TestCase):
    def client(self, endpoint='http://127.0.0.1:9'):
        return boto3.client('lambda', region_name='us-west-1', endpoint_url=endpoint,
            aws_access_key_id='fixture', aws_secret_access_key='fixture',
            config=Config(connect_timeout=1, read_timeout=2, tcp_keepalive=True,
                retries={'total_max_attempts':1,'mode':'standard'}))

    def test_real_socket_has_short_keepalive_without_changing_global_defaults(self):
        server=HTTPServer(('127.0.0.1',0),BaseHTTPRequestHandler)
        client=self.client('http://127.0.0.1:'+str(server.server_port))
        try:
            configure_auditor_keepalive(client)
            pool=client._endpoint.http_session._manager.connection_from_url(client.meta.endpoint_url)
            connection=pool._new_conn()
            try:
                connection.connect()
                sock=connection.sock
                idle=getattr(socket,'TCP_KEEPIDLE',getattr(socket,'TCP_KEEPALIVE',None))
                self.assertTrue(sock.getsockopt(socket.SOL_SOCKET,socket.SO_KEEPALIVE))
                self.assertEqual(sock.getsockopt(socket.IPPROTO_TCP,idle),30)
                self.assertEqual(sock.getsockopt(socket.IPPROTO_TCP,socket.TCP_KEEPINTVL),10)
                self.assertEqual(sock.getsockopt(socket.IPPROTO_TCP,socket.TCP_KEEPCNT),5)
            finally: connection.close()
        finally: client.close();server.server_close()

    def test_dropped_response_does_not_retry_invoke(self):
        requests=[]
        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                requests.append(self.path)
                self.rfile.read(int(self.headers['Content-Length']))
                self.connection.shutdown(socket.SHUT_RDWR)
                self.connection.close()
            def log_message(self,*args):pass
        server=HTTPServer(('127.0.0.1',0),Handler)
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        client=configure_auditor_keepalive(self.client('http://127.0.0.1:'+str(server.server_port)))
        try:
            with self.assertRaises(Exception):
                client.invoke(FunctionName='fixture',InvocationType='RequestResponse',Payload=b'{}')
            self.assertEqual(len(requests),1)
        finally: client.close();server.shutdown();server.server_close();thread.join()

    def test_already_used_client_is_rejected(self):
        client=self.client()
        try:
            client._endpoint.http_session._manager.connection_from_url(client.meta.endpoint_url)
            with self.assertRaisesRegex(RuntimeError,'UNUSED_SUPPORTED_CLIENT'):
                configure_auditor_keepalive(client)
        finally:client.close()

    def test_unsupported_platform_fails_closed(self):
        client=self.client()
        try:
            with patch.object(socket,'TCP_KEEPINTVL',None):
                with self.assertRaisesRegex(RuntimeError,'UNSUPPORTED'):
                    configure_auditor_keepalive(client)
        finally:client.close()

if __name__=='__main__':unittest.main(verbosity=2)
