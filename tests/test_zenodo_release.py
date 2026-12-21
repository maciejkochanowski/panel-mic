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
    def __init__(self, corrupt=False, redirect=False, latest_version='3.0.0', no_draft=False, left_draft=False,
                 gateway_errors=0, gateway_deletes=0, gateway_gets=0, gateway_public=0):
        self.corrupt, self.redirect, self.latest_version, self.no_draft = corrupt, redirect, latest_version, no_draft
        # left_draft: a run stopped before publishing and left the draft 200, which holds a file: the versions of
        # the concept list it with submitted false, the latest version does not name it, Zenodo refuses another
        # new version while it holds files and gives the same draft once it is empty; gateway_errors: that many
        # uploads are answered with 504 although the file arrived (all as zenodo.org answered on 2026-12-21)
        self.left_draft, self.gateway_errors = left_draft, gateway_errors
        # gateway_deletes: that many deletions of a file are answered with 504 although the file was removed, and a
        # deletion of a file that is not there gives 404; gateway_gets: that many reads of the draft's file list are
        # answered with 504 (as zenodo.org answered on 2026-12-21)
        self.gateway_deletes, self.gateway_gets = gateway_deletes, gateway_gets
        self.gateway_public = gateway_public   # that many reads of the concept record are answered with 504
        self.requests, self.uploads, self.metadata = [], {}, None
        self.files = [{'id': 'f0', 'filename': 'panel-mic-3.0.0-source.zip'}]
        self.files3 = []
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
        # The shapes of the answers are those of zenodo.org on 2026-12-18 and 2026-12-21: the concept record
        # /api/records/CONCEPT redirects to the record of the latest version.
        api = self.base + '/api'
        dep = '/api/deposit/depositions'
        if method == 'GET' and path == '/api/records/99':
            if self.gateway_public:
                self.gateway_public -= 1
                return 504, {'message': 'Gateway Time-out'}, []
            return 302, None, [('Location', f'{api}/records/101')]
        if self.redirect and method == 'GET' and path == f'{dep}/101':
            return 302, None, [('Location', 'https://elsewhere.example/steal')]
        if method == 'GET' and path in (f'{dep}/100', f'{dep}/101'):
            rid = path.rsplit('/', 1)[1]
            return 200, {'id': int(rid), 'conceptrecid': '99', 'conceptdoi': DOI, 'submitted': True, 'state': 'done',
                         'metadata': {'version': self.latest_version if rid == '101' else '3.0.0',
                                      'license': 'mit-license', 'language': 'eng', 'access_right': 'restricted',
                                      'access_conditions': 'On request.', 'doi': f'10.5281/zenodo.{rid}',
                                      'prereserve_doi': {'doi': f'10.5281/zenodo.{rid}', 'recid': int(rid)},
                                      'description': 'old words'},
                         'links': {'self': f'{api}/records/{rid}', 'latest': f'{api}/records/{rid}/versions/latest',
                                   'latest_draft': f'{api}/deposit/depositions/{rid}'}}, []
        if method == 'GET' and path == f'{dep}?q=conceptrecid:99&all_versions=true&size=100':
            return 200, ([{'id': 100, 'conceptrecid': '99', 'submitted': True},
                          {'id': 101, 'conceptrecid': '99', 'submitted': True}]
                         + ([{'id': 200, 'conceptrecid': '99', 'submitted': False}] if self.left_draft else [])), []
        if method == 'GET' and path == '/api/records/101':
            return 200, {'id': 101, 'recid': '101', 'conceptrecid': '99', 'conceptdoi': DOI}, []
        if method == 'POST' and path == f'{dep}/101/actions/newversion' and self.left_draft and self.files:
            return 400, {'status': 400, 'message': 'A validation error occurred.',
                         'errors': [{'field': 'files.enabled', 'messages': ['Please remove all files first.']}]}, []
        if method == 'POST' and path == f'{dep}/101/actions/newversion':
            draft = 101 if self.no_draft else 200
            return 201, {'id': 101, 'links': {'self': f'{api}/records/101',
                                              'latest_draft': f'{api}/deposit/depositions/{draft}'}}, []
        if method == 'POST' and path == dep:
            return 201, {'id': 300, 'submitted': False, 'links': {'bucket': f'{api}/files/bucket-3'}}, []
        if method == 'GET' and path == f'{dep}/300/files':
            return 200, self.files3, []
        if method == 'PUT' and path.startswith('/api/files/bucket-3/'):
            name = path.rsplit('/', 1)[1]
            self.uploads[name] = body
            self.files3.append({'id': 'n' + name, 'filename': name})
            return 201, {'key': name, 'size': len(body), 'checksum': f'md5:{hashlib.md5(body).hexdigest()}'}, []
        if method == 'PUT' and path == f'{dep}/300':
            self.metadata = json.loads(body)['metadata']
            return 200, {'id': 300}, []
        if method == 'POST' and path == f'{dep}/300/actions/publish':
            return 202, {'doi': '10.5281/zenodo.300', 'links': {'html': 'https://zenodo.org/records/300'}}, []
        if method == 'GET' and path == f'{dep}/200':
            return 200, {'id': 200, 'submitted': False, 'links': {'bucket': f'{api}/files/bucket-1'}}, []
        if method == 'GET' and path == f'{dep}/200/files':
            if self.gateway_gets:
                self.gateway_gets -= 1
                return 504, {'message': 'Gateway Time-out'}, []
            return 200, self.files, []
        if method == 'DELETE' and path.startswith(f'{dep}/200/files/'):
            fid = path.rsplit('/', 1)[1]
            if not any(f['id'] == fid for f in self.files):
                return 404, {'status': 404, 'message': 'File does not exist.'}, []
            self.files = [f for f in self.files if f['id'] != fid]
            if self.gateway_deletes:
                self.gateway_deletes -= 1
                return 504, {'message': 'Gateway Time-out'}, []
            return 204, None, []
        if method == 'PUT' and path.startswith('/api/files/bucket-1/'):
            name = path.rsplit('/', 1)[1]
            self.uploads[name] = body
            self.files = [f for f in self.files if f['filename'] != name] + [{'id': 'n' + name, 'filename': name}]
            if self.gateway_errors:
                self.gateway_errors -= 1
                return 504, {'message': 'Gateway Time-out'}, []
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
    args = [command, '--citation', str(tmp / 'CITATION.cff'), '--api', fake.base + '/api']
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
    assert 'The token reads deposition 101, the latest version of 10.5281/zenodo.99.' in capsys.readouterr().out
    # the concept record leads to the latest version; no other version (one may be deleted) is read
    assert [(m, p) for m, p, _ in fake.requests] == [('GET', '/api/records/99'), ('GET', '/api/records/101'),
                                                     ('GET', '/api/deposit/depositions/101')]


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
    assert calls[:7] == [('GET', '/api/records/99'), ('GET', '/api/records/101'),
                         ('GET', f'{dep}/101'), ('GET', f'{dep}?q=conceptrecid:99&all_versions=true&size=100'),
                         ('POST', f'{dep}/101/actions/newversion'), ('GET', f'{dep}/200'), ('GET', f'{dep}/200/files')]
    assert calls[7] == ('DELETE', f'{dep}/200/files/f0')
    assert calls[-1] == ('POST', f'{dep}/200/actions/publish')
    assert {Path(p).name: Path(p).read_bytes() for p in paths} == fake.uploads
    assert sorted(f['filename'] for f in fake.files) == sorted(Path(p).name for p in paths)
    meta = fake.metadata
    assert meta['version'] == '3.1.1' and meta['publication_date'] == '2026-12-18'
    assert meta['access_right'] == 'open' and 'access_conditions' not in meta
    assert meta['license'] == 'mit-license' and meta['language'] == 'eng'
    assert 'doi' not in meta and 'prereserve_doi' not in meta
    assert meta['related_identifiers'] == [{'identifier': 'https://github.com/maciejkochanowski/panel-mic/tree/v3.1.1',
                                            'relation': 'isSupplementTo'}]
    assert meta['description'].startswith('<p>Counting rule &lt;MIC90&gt;.</p><p>Version 3.1.1.')
    assert '<li>panel-mic_3.1.1_docker_linux-amd64.tar.gz</li>' in meta['description']
    assert all(auth == f'Bearer {TOKEN}' for _, p, auth in fake.requests if not p.startswith('/api/records/'))
    assert all(auth is None for _, p, auth in fake.requests if p.startswith('/api/records/'))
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
    (tmp / 'CITATION.cff').write_text('doi: "10.5281/zenodo.101"\n', encoding='utf-8')   # a version's DOI
    fake = FakeZenodo()
    try:
        assert run(fake, tmp, 'publish', publish_args(tmp, paths), monkeypatch) == 1
    finally:
        fake.close()
    assert '10.5281/zenodo.101 of CITATION.cff is not the concept DOI of a record' in capsys.readouterr().err
    assert [(m, p) for m, p, _ in fake.requests] == [('GET', '/api/records/101')]
    (tmp / 'CITATION.cff').write_text('doi: "10.1000/other.99"\n', encoding='utf-8')
    fake = FakeZenodo()
    try:
        assert run(fake, tmp, 'publish', publish_args(tmp, paths), monkeypatch) == 1
    finally:
        fake.close()
    assert 'is not a Zenodo DOI' in capsys.readouterr().err and not fake.requests
    (tmp / 'CITATION.cff').write_text(f'doi: "{DOI}"\n', encoding='utf-8')
    fake = FakeZenodo(latest_version='3.1.1')
    try:
        assert run(fake, tmp, 'publish', publish_args(tmp, paths), monkeypatch) == 1
    finally:
        fake.close()
    assert 'already version 3.1.1' in capsys.readouterr().err
    assert not any(m == 'POST' for m, _, _ in fake.requests)


def test_a_draft_left_by_a_stopped_run_is_taken_over(files, monkeypatch, capsys):
    tmp, paths = files
    fake = FakeZenodo(left_draft=True)
    try:
        assert run(fake, tmp, 'publish', publish_args(tmp, paths), monkeypatch) == 0
    finally:
        fake.close()
    out = capsys.readouterr()
    calls = [(m, p) for m, p, _ in fake.requests]
    dep = '/api/deposit/depositions'
    assert calls[2:9] == [('GET', f'{dep}/101'), ('GET', f'{dep}?q=conceptrecid:99&all_versions=true&size=100'),
                          ('GET', f'{dep}/200/files'), ('DELETE', f'{dep}/200/files/f0'),
                          ('POST', f'{dep}/101/actions/newversion'), ('GET', f'{dep}/200'), ('GET', f'{dep}/200/files')]
    assert calls[-1] == ('POST', f'{dep}/200/actions/publish')
    assert sorted(f['filename'] for f in fake.files) == sorted(Path(p).name for p in paths)
    assert 'unpublished draft 200 of an earlier run: 1 file(s) removed' in out.out and 'doi:10.5281/zenodo.200' in out.out


def test_a_refused_new_version_names_the_draft_to_discard(files, monkeypatch, capsys):
    tmp, paths = files
    fake = FakeZenodo(left_draft=True)
    monkeypatch.setattr(zr, 'clear_left_drafts', lambda *a: None)   # the draft was not found, so it keeps its file
    try:
        assert run(fake, tmp, 'publish', publish_args(tmp, paths), monkeypatch) == 1
    finally:
        fake.close()
    err = capsys.readouterr().err
    assert 'Discard that draft on Zenodo' in err and 'Please remove all files first.' in err
    assert not fake.uploads


def test_an_upload_answered_with_a_gateway_error_is_sent_again(files, monkeypatch, capsys):
    tmp, paths = files
    monkeypatch.setattr(zr, 'WAIT', 0)
    fake = FakeZenodo(gateway_errors=2)
    try:
        assert run(fake, tmp, 'publish', publish_args(tmp, paths), monkeypatch) == 0
    finally:
        fake.close()
    puts = [p for m, p, _ in fake.requests if m == 'PUT' and p.startswith('/api/files/')]
    assert len(puts) == len(paths) + 2 and puts[0] == puts[1] == puts[2]
    assert sorted(f['filename'] for f in fake.files) == sorted(Path(p).name for p in paths)
    assert 'sending it again' in capsys.readouterr().err
    fake = FakeZenodo(gateway_errors=3)                              # three in a row: the run stops, nothing published
    try:
        assert run(fake, tmp, 'publish', publish_args(tmp, paths), monkeypatch) == 1
    finally:
        fake.close()
    assert not any(p.endswith('/actions/publish') for _, p, _ in fake.requests)


def test_a_deletion_or_a_read_answered_with_a_gateway_error_is_sent_again(files, monkeypatch, capsys):
    tmp, paths = files
    monkeypatch.setattr(zr, 'WAIT', 0)
    fake = FakeZenodo(gateway_deletes=1, gateway_gets=1, gateway_public=1)
    try:
        assert run(fake, tmp, 'publish', publish_args(tmp, paths), monkeypatch) == 0
    finally:
        fake.close()
    calls = [(m, p) for m, p, _ in fake.requests]
    dep = '/api/deposit/depositions'
    assert calls.count(('GET', f'{dep}/200/files')) == 3          # 504, then the list, then the check of the uploads
    assert calls.count(('DELETE', f'{dep}/200/files/f0')) == 2     # 504 although removed, then 404: done
    assert calls.count(('GET', '/api/records/99')) == 2           # the public read of the concept record too
    assert calls[-1] == ('POST', f'{dep}/200/actions/publish')
    assert sorted(f['filename'] for f in fake.files) == sorted(Path(p).name for p in paths)
    assert capsys.readouterr().err.count('sending it again') == 3
    fake = FakeZenodo(gateway_gets=3)                                # three in a row: the run stops, nothing published
    try:
        assert run(fake, tmp, 'publish', publish_args(tmp, paths), monkeypatch) == 1
    finally:
        fake.close()
    assert not any(p.endswith('/actions/publish') for _, p, _ in fake.requests)


def test_no_new_draft_stops_before_any_upload(files, monkeypatch, capsys):
    tmp, paths = files
    fake = FakeZenodo(no_draft=True)
    try:
        assert run(fake, tmp, 'publish', publish_args(tmp, paths), monkeypatch) == 1
    finally:
        fake.close()
    assert 'Zenodo gave no new draft' in capsys.readouterr().err
    assert not fake.uploads and not any(m in ('PUT', 'DELETE') for m, _, _ in fake.requests)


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
    assert zr.main(['check', '--citation', str(tmp / 'CITATION.cff'),
                    '--api', 'http://127.0.0.1:9/api']) == 1
    assert 'ZENODO_TOKEN is not set' in capsys.readouterr().err


def test_the_metadata_file_of_the_repository_agrees_with_citation_cff():
    meta = json.loads((ROOT / '.zenodo.json').read_text(encoding='utf-8'))
    cff = (ROOT / 'CITATION.cff').read_text(encoding='utf-8')
    assert f'title: "{meta["title"]}"' in cff
    assert meta['creators'][0]['orcid'] in cff and meta['license'] == 'mit' and 'license: MIT' in cff
    assert meta['upload_type'] == 'software'


def test_create_makes_a_new_record_from_its_metadata_file(files, monkeypatch, capsys, tmp_path):
    tmp, paths = files
    meta = tmp_path / 'paper.zenodo.json'
    meta.write_text(json.dumps({
        'title': 'Reproducibility package', 'upload_type': 'software', 'description': 'Code and outputs.',
        'creators': [{'name': 'Kochanowski, Maciej'}], 'license': 'mit-license', 'keywords': ['MIC90'],
        'files_note': 'The folder paper/ of the commit, and SHA256SUMS.txt.',
        'related_identifiers': [{'identifier': '10.5281/zenodo.25399039', 'relation': 'requires'}]}),
        encoding='utf-8')
    fake = FakeZenodo()
    monkeypatch.setenv('ZENODO_TOKEN', TOKEN)
    try:
        assert zr.main(['create', '--metadata', str(meta), '--version', '1.0.0', '--date', '2026-12-19',
                        '--tag-url', 'https://github.com/maciejkochanowski/panel-mic/tree/abc/paper',
                        '--api', fake.base + '/api', *paths[:2]]) == 0
    finally:
        fake.close()
    out = capsys.readouterr()
    dep = '/api/deposit/depositions'
    calls = [(m, p) for m, p, _ in fake.requests]
    assert calls[0] == ('POST', dep) and calls[-1] == ('POST', f'{dep}/300/actions/publish')
    assert [c for c in calls if c[0] == 'PUT' and c[1].startswith('/api/files/')] == [
        ('PUT', '/api/files/bucket-3/' + Path(p).name) for p in paths[:2]]
    m = fake.metadata
    assert m['license'] == 'mit-license' and m['version'] == '1.0.0' and m['access_right'] == 'open'
    assert 'files_note' not in m and 'The folder paper/ of the commit' in m['description']
    assert m['related_identifiers'] == [
        {'identifier': 'https://github.com/maciejkochanowski/panel-mic/tree/abc/paper', 'relation': 'isSupplementTo'},
        {'identifier': '10.5281/zenodo.25399039', 'relation': 'requires'}]
    assert all(auth == f'Bearer {TOKEN}' for _, _, auth in fake.requests)
    assert 'doi:10.5281/zenodo.300' in out.out and TOKEN not in out.out + out.err


def test_check_and_publish_need_the_citation(monkeypatch, capsys):
    monkeypatch.setenv('ZENODO_TOKEN', TOKEN)
    assert zr.main(['check', '--api', 'http://127.0.0.1:9/api']) == 1
    assert 'check needs --citation' in capsys.readouterr().err
