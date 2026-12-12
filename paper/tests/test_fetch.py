"""Downloads are tested against a server on this computer that ends every transfer early."""
import http.server
import threading

import pytest

from reproduce import compare, fetch

CONTENT = bytes(range(256)) * 40          # 10,240 bytes
CHUNK = 3000                              # the server sends at most this many bytes per request


class Handler(http.server.BaseHTTPRequestHandler):
    ranges = True
    requests = []

    def do_GET(self):
        Handler.requests.append(self.headers.get('Range'))
        if self.path == '/missing':
            self.send_error(404)
            return
        body = CONTENT if self.path == '/file' else b'x' * len(CONTENT)
        start = 0
        rng = self.headers.get('Range')
        if rng and Handler.ranges:
            start = int(rng.split('=')[1].rstrip('-'))
            self.send_response(206)
        else:
            self.send_response(200)
        self.send_header('Content-Length', str(len(body) - start))      # promised, then cut short
        self.end_headers()
        self.wfile.write(body[start:start + CHUNK])

    def log_message(self, *args):
        pass


@pytest.fixture()
def server(monkeypatch):
    httpd = http.server.HTTPServer(('127.0.0.1', 0), Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    Handler.ranges, Handler.requests = True, []
    monkeypatch.setattr(fetch.time, 'sleep', lambda seconds: None)
    yield f'http://127.0.0.1:{httpd.server_address[1]}'
    httpd.shutdown()
    httpd.server_close()


def test_a_transfer_that_ends_early_is_continued(server, tmp_path):
    used, message = fetch.download(server + '/file', tmp_path / 'f.bin', len(CONTENT), compare.sha256_bytes(CONTENT),
                                   log=lambda text: None)
    assert used == server + '/file' and message == 'downloaded and verified'
    assert (tmp_path / 'f.bin').read_bytes() == CONTENT
    assert Handler.requests == [None, 'bytes=3000-', 'bytes=6000-', 'bytes=9000-']
    assert not (tmp_path / 'f.bin.part').exists()


def test_a_server_that_cannot_continue_never_gives_a_complete_file(server, tmp_path):
    Handler.ranges = False
    used, message = fetch.download(server + '/file', tmp_path / 'f.bin', len(CONTENT), compare.sha256_bytes(CONTENT),
                                   log=lambda text: None)
    assert used is None and 'transfer ended after 3,000 of 10,240 bytes' in message
    assert len(Handler.requests) == fetch.ATTEMPTS
    assert not (tmp_path / 'f.bin').exists() and not (tmp_path / 'f.bin.part').exists()


def test_a_complete_file_with_other_content_is_rejected_at_once(server, tmp_path):
    used, message = fetch.download(server + '/other', tmp_path / 'f.bin', len(CONTENT), compare.sha256_bytes(CONTENT),
                                   log=lambda text: None)
    assert used is None and 'rejected' in message and 'SHA-256' in message
    assert len(Handler.requests) == 4                       # one complete transfer, not asked again
    assert not (tmp_path / 'f.bin').exists()


def test_obtain_reports_a_failed_download(server, tmp_path):
    exp = dict(bytes=len(CONTENT), sha256=compare.sha256_bytes(CONTENT))
    got = fetch.obtain('f.bin', exp, [tmp_path], tmp_path, server + '/missing', log=lambda text: None)
    assert got['status'] == 'failed' and got['path'] is None and '404' in got['detail']
    assert len(Handler.requests) == 1                       # "no such file" is not asked again
    got = fetch.obtain('f.bin', exp, [tmp_path], tmp_path, server + '/file', log=lambda text: None)
    assert got['status'] == 'ok' and got['source'] == server + '/file'
    assert fetch.obtain('f.bin', exp, [tmp_path])['source'] == 'found'
