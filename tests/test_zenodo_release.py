"""tools/zenodo_release.py against a local imitation of the Zenodo deposit API: the order of the requests, the files
and metadata of the new version, the token sent only in the Authorization header, and no publication when a file
arrives changed, the record is another one, the version exists already or a request is redirected."""
import hashlib
import importlib.util
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('zenodo_release', ROOT / 'tools' / 'zenodo_release.py')
zr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(zr)

TOKEN = 'token-for-the-test-7f3a'
DOI = '10.5281/zenodo.99'


class FakeZenodo:
    def __init__(self, corrupt=False, redirect=False, latest_version='3.0.0'):
        self.corrupt, self.redirect, self.latest_version = corrupt, redirect, latest_version
        self.requests, self.uploads, self.metadata = [], {}, None
        self.files = [{'id': 'f0', 'filename': 'panel-mic-3.0.0-source.zip'}]
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _send(self, status, body=None, headers=()):
                data = b'' if body is None else json.dumps(body).encode()
                self.send_response(status)
                for k, v in headers:
                    self.send_header(k, v)
                self.send_header('Content-Length', str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def _handle(self):
                n = int(self.headers.get('Content-Length') or 0)
                body = self.rfile.read(n) if n else b''
                fake.requests.append((self.command, self.path, self.headers.get('Authorization')))
                status, reply, headers = fake.answer(self.command, self.path, body)
                self._send(status, reply, headers)

            do_GET = do_POST = do_PUT = do_DELETE = _handle

        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.base = f'http://127.0.0.1:{self.server.server_address[1]}'
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def answer(self, method, path, body):
        api = self.base + '/api'
        dep = '/api/deposit/depositions'
        if self.redirect and method == 'GET' and path == f'{dep}/100':
            return 302, None, [('Location', 'https://elsewhere.example/steal')]
        if method == 'GET' and path in (f'{dep}/100', f'{dep}/101'):
            rid = path.rsplit('/', 1)[1]
            return 200, {'id': int(rid), 'conceptdoi': DOI, 'submitted': True,
                         'metadata': {'version': self.latest_version if rid == '101' else '3.0.0'},
                         'links': {'self': f'{api}/deposit/depositions/{rid}', 'latest': f'{api}/records/101'}}, []
        if method == 'POST' and path == f'{dep}/101/actions/newversion':
            return 201, {'id': 101, 'links': {'self': f'{api}/deposit/depositions/101',
                                              'latest_draft': f'{api}/deposit/depositions/200'}}, []
        if method == 'GET' and path == f'{dep}/200':
            return 200, {'id': 200, 'submitted': False, 'links': {'bucket': f'{api}/files/bucket-1'}}, []
        if method == 'GET' and path == f'{dep}/200/files':
            return 200, self.files, []
        if method == 'DELETE' and path.startswith(f'{dep}/200/files/'):
            fid = path.rsplit('/', 1)[1]
            self.files = [f for f in self.files if f['id'] != fid]
            return 204, None, []
        if method == 'PUT' and path.startswith('/api/files/bucket-1/'):
            name = path.rsplit('/', 1)[1]
            self.uploads[name] = body
            self.files.append({'id': 'n' + name, 'filename': name})
            digest = hashlib.md5(body + (b'x' if self.corrupt else b'')).hexdigest()
            return 201, {'key': name, 'size': len(body), 'checksum': f'md5:{digest}'}, []
        if method == 'PUT' and path == f'{dep}/200':
            self.metadata = json.loads(body)['metadata']
            return 200, {'id': 200}, []
        if method == 'POST' and path == f'{dep}/200/actions/publish':
            return 202, {'doi': '10.5281/zenodo.200', 'links': {'html': 'https://zenodo.org/records/200'}}, []
        return 404, {'message': f'not imitated: {method} {path}'}, []

    def close(self):
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def files(tmp_path):
    (tmp_path / 'CITATION.cff').write_text(f'title: "x"\ndoi: "{DOI}"\n', encoding='utf-8')
    (tmp_path / '.zenodo.json').write_text(json.dumps({
        'title': 'Panel-MIC', 'upload_type': 'software', 'description': 'Counting rule <MIC90>.',
        'creators': [{'name': 'Kochanowski, Maciej', 'orcid': '0000-0002-9982-3028'}], 'license': 'MIT',
        'keywords': ['MIC90']}), encoding='utf-8')
    out = []
    for name, data in [('panel_mic-3.1.1-py3-none-any.whl', b'wheel' * 1000),
                       ('panel_mic-3.1.1.tar.gz', b'sdist' * 999),
                       ('panel-mic_3.1.1_docker_linux-amd64.tar.gz', bytes(range(256)) * 300),
                       ('SHA256SUMS.txt', b'abc  x\n')]:
        (tmp_path / name).write_bytes(data)
        out.append(str(tmp_path / name))
    return tmp_path, out


def run(fake, tmp, command, extra=(), monkeypatch=None):
    monkeypatch.setenv('ZENODO_TOKEN', TOKEN)
    args = [command, '--record', '100', '--citation', str(tmp / 'CITATION.cff'), '--api', fake.base + '/api']
    return zr.main(args + list(extra))


def publish_args(tmp, paths):
    return ['--metadata', str(tmp / '.zenodo.json'), '--version', '3.1.1', '--date', '2026-12-18',
            '--tag-url', 'https://github.com/maciejkochanowski/panel-mic/tree/v3.1.1', *paths]


def test_check_names_the_latest_version(files, monkeypatch, capsys):
    tmp, _ = files
    fake = FakeZenodo()
    try:
        assert run(fake, tmp, 'check', monkeypatch=monkeypatch) == 0
    finally:
        fake.close()
    assert 'the latest version is 101' in capsys.readouterr().out
    assert [(m, p) for m, p, _ in fake.requests] == [('GET', '/api/deposit/depositions/100')]


def test_publish_makes_the_next_version_with_exactly_these_files(files, monkeypatch, capsys):
    tmp, paths = files
    fake = FakeZenodo()
    try:
        assert run(fake, tmp, 'publish', publish_args(tmp, paths), monkeypatch) == 0
    finally:
        fake.close()
    out = capsys.readouterr()
    calls = [(m, p) for m, p, _ in fake.requests]
    dep = '/api/deposit/depositions'
    assert calls[:5] == [('GET', f'{dep}/100'), ('GET', f'{dep}/101'), ('POST', f'{dep}/101/actions/newversion'),
                         ('GET', f'{dep}/200'), ('GET', f'{dep}/200/files')]
    assert calls[5] == ('DELETE', f'{dep}/200/files/f0')
    assert calls[-1] == ('POST', f'{dep}/200/actions/publish')
    assert {Path(p).name: Path(p).read_bytes() for p in paths} == fake.uploads
    assert sorted(f['filename'] for f in fake.files) == sorted(Path(p).name for p in paths)
    meta = fake.metadata
    assert meta['version'] == '3.1.1' and meta['publication_date'] == '2026-12-18'
    assert meta['access_right'] == 'open' and 'access_conditions' not in meta and meta['license'] == 'mit'
    assert meta['related_identifiers'] == [{'identifier': 'https://github.com/maciejkochanowski/panel-mic/tree/v3.1.1',
                                            'relation': 'isSupplementTo'}]
    assert meta['description'].startswith('<p>Counting rule &lt;MIC90&gt;.</p><p>Version 3.1.1.')
    assert '<li>panel-mic_3.1.1_docker_linux-amd64.tar.gz</li>' in meta['description']
    assert all(auth == f'Bearer {TOKEN}' for _, _, auth in fake.requests)
    assert all(TOKEN not in p for _, p, _ in fake.requests)
    assert TOKEN not in out.out + out.err
    assert 'doi:10.5281/zenodo.200' in out.out


def test_a_file_that_arrives_changed_stops_before_publishing(files, monkeypatch, capsys):
    tmp, paths = files
    fake = FakeZenodo(corrupt=True)
    try:
        assert run(fake, tmp, 'publish', publish_args(tmp, paths), monkeypatch) == 1
    finally:
        fake.close()
    assert 'Zenodo holds' in capsys.readouterr().err
    assert not any(p.endswith('/actions/publish') for _, p, _ in fake.requests)
    assert fake.metadata is None


def test_another_record_or_an_existing_version_is_refused(files, monkeypatch, capsys):
    tmp, paths = files
    (tmp / 'CITATION.cff').write_text('doi: "10.5281/zenodo.1"\n', encoding='utf-8')
    fake = FakeZenodo()
    try:
        assert run(fake, tmp, 'publish', publish_args(tmp, paths), monkeypatch) == 1
    finally:
        fake.close()
    assert 'not to 10.5281/zenodo.1 of CITATION.cff' in capsys.readouterr().err
    assert len(fake.requests) == 1
    (tmp / 'CITATION.cff').write_text(f'doi: "{DOI}"\n', encoding='utf-8')
    fake = FakeZenodo(latest_version='3.1.1')
    try:
        assert run(fake, tmp, 'publish', publish_args(tmp, paths), monkeypatch) == 1
    finally:
        fake.close()
    assert 'already version 3.1.1' in capsys.readouterr().err
    assert not any(m == 'POST' for m, _, _ in fake.requests)


def test_a_redirect_is_refused_and_the_token_goes_nowhere_else(files, monkeypatch, capsys):
    tmp, _ = files
    fake = FakeZenodo(redirect=True)
    try:
        assert run(fake, tmp, 'check', monkeypatch=monkeypatch) == 1
    finally:
        fake.close()
    err = capsys.readouterr().err
    assert 'was redirected (302); refused' in err and TOKEN not in err


def test_the_token_is_sent_only_over_https_or_to_this_computer():
    with pytest.raises(zr.ZenodoError, match='must use HTTPS'):
        zr.Client('http://zenodo.org/api', TOKEN)
    assert zr.Client('https://sandbox.zenodo.org/api/', TOKEN).api == 'https://sandbox.zenodo.org/api'
    client = zr.Client('http://127.0.0.1:9/api', TOKEN)
    with pytest.raises(zr.ZenodoError, match='another host'):
        client.request('GET', 'https://elsewhere.example/api/files/x')


def test_without_a_token_nothing_is_requested(files, monkeypatch, capsys):
    tmp, _ = files
    monkeypatch.delenv('ZENODO_TOKEN', raising=False)
    assert zr.main(['check', '--record', '100', '--citation', str(tmp / 'CITATION.cff'),
                    '--api', 'http://127.0.0.1:9/api']) == 1
    assert 'ZENODO_TOKEN is not set' in capsys.readouterr().err


def test_the_metadata_file_of_the_repository_agrees_with_citation_cff():
    meta = json.loads((ROOT / '.zenodo.json').read_text(encoding='utf-8'))
    cff = (ROOT / 'CITATION.cff').read_text(encoding='utf-8')
    assert f'title: "{meta["title"]}"' in cff
    assert meta['creators'][0]['orcid'] in cff and meta['license'] == 'mit' and 'license: MIT' in cff
    assert meta['upload_type'] == 'software'
