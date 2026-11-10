"""Serve exactly the study HTML on loopback for a local visual check."""
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

STUDY = Path(__file__).resolve().parents[8] / 'reports/study-guide/edinburgh-study-guide.html'
PAYLOAD = STUDY.read_bytes()


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path != '/study.html':
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.send_header('Content-Length', str(len(PAYLOAD)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(PAYLOAD)

    def log_message(self, *args):
        pass


with HTTPServer(('127.0.0.1', 0), Handler) as server:
    print('http://127.0.0.1:' + str(server.server_port) + '/study.html', flush=True)
    server.serve_forever()
