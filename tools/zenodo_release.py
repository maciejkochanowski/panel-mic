"""Archive a release as the next version of the Zenodo record of Panel-MIC.

    python tools/zenodo_release.py check --citation CITATION.cff
    python tools/zenodo_release.py publish --citation CITATION.cff --metadata .zenodo.json \
        --version 3.1.1 --date 2026-12-18 --tag-url URL FILE ...
    python tools/zenodo_release.py create --metadata paper/.zenodo.json --version 1.0.0 --date 2026-12-19 \
        --tag-url URL FILE ...

The access token is read from the environment variable ZENODO_TOKEN and sent only in the Authorization header,
over HTTPS (plain HTTP only to this computer, for the tests); requests that are redirected are refused, so the
token goes nowhere else. It needs the scopes deposit:write and deposit:actions.

check finds the latest version of the record whose concept DOI CITATION.cff cites (the public address of the
concept record, read without the token, leads to it; no ID of a version is needed, since a version can be deleted)
and confirms that the token reads it. publish then creates a new version from the latest one, removes any files Zenodo copied into the draft,
uploads FILE ..., compares the MD5 and size that Zenodo reports for each with the local file, sets the metadata
(those of the previous version in Zenodo's own terms, with the title, creators, keywords and description of
.zenodo.json, the version, the date, open access and a link to the tag), checks that the draft holds exactly
these files, and publishes it. create makes the first version of a new record from .zenodo.json alone (used for
the reproducibility package of the article, folder paper/ of the branch paper). An upload, a read or a deletion
that Zenodo's gateway answers with HTTP 502, 503 or 504 is sent again, up to three times. Nothing is published if any step fails; a
failed run leaves at most an unpublished draft, which the next run of publish takes over: it finds the draft among
the versions of the record and removes its files, after which Zenodo gives the same draft as the new version. If
Zenodo still refuses a new version, the error says to discard that draft. Uses the Zenodo deposit API (https://developers.zenodo.org/) and the
standard library only.
"""
import argparse
import hashlib
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

API = 'https://zenodo.org/api'
TIMEOUT = 900
ATTEMPTS = 3                   # per request, when Zenodo's gateway answers 502, 503 or 504
WAIT = 20                      # seconds between them
GATEWAY = (502, 503, 504)


class ZenodoError(Exception):
    pass


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ZenodoError(f'{req.get_method()} {_path(req.full_url)} was redirected ({code}); refused')


_OPENER = urllib.request.build_opener(_NoRedirect)


def _gateway(error):
    """Whether a ZenodoError is an answer of Zenodo's gateway (HTTP 502, 503 or 504) rather than of Zenodo."""
    return any(f'gave HTTP {c}:' in str(error) for c in GATEWAY)


def _path(url):
    return urllib.parse.urlsplit(url).path


def _check_base(api):
    parts = urllib.parse.urlsplit(api)
    local = parts.hostname in ('127.0.0.1', 'localhost', '::1')
    if parts.scheme != 'https' and not (parts.scheme == 'http' and local):
        raise ZenodoError(f'the API address must use HTTPS: {api}')
    return api.rstrip('/')


class Client:
    def __init__(self, api, token):
        self.api = _check_base(api)
        self.host = urllib.parse.urlsplit(self.api).netloc
        self.token = token

    def request(self, method, url, body=None, json_body=None, expect=(200,), size=None):
        """One request. A GET or DELETE that Zenodo's gateway answers with HTTP 502, 503 or 504 is sent again, up to
        ATTEMPTS times: the answer says nothing about whether the request was carried out, and both can be
        repeated; a DELETE answered 404 after such an answer counts as done (the first one removed the file)."""
        for attempt in range(1, ATTEMPTS + 1):
            try:
                done = expect + ((404,) if attempt > 1 and method == 'DELETE' else ())
                return self._request(method, url, body, json_body, done, size)
            except ZenodoError as e:
                if method not in ('GET', 'DELETE') or attempt == ATTEMPTS or not _gateway(e):
                    raise
                print(f'{str(e)[:100]}; sending it again', file=sys.stderr)
            time.sleep(WAIT)

    def _request(self, method, url, body, json_body, expect, size):
        if not url.startswith(('http://', 'https://')):
            url = self.api + url
        if urllib.parse.urlsplit(url).netloc != self.host:
            raise ZenodoError(f'Zenodo gave an address on another host: {url}')
        headers = {'Authorization': f'Bearer {self.token}', 'Accept': 'application/json'}
        data = body
        if json_body is not None:
            data = json.dumps(json_body).encode('utf-8')
            headers['Content-Type'] = 'application/json'
        elif body is not None:
            headers['Content-Type'] = 'application/octet-stream'
            headers['Content-Length'] = str(size)
        req = urllib.request.Request(url, data=data, method=method, headers=headers)
        try:
            with _OPENER.open(req, timeout=TIMEOUT) as resp:
                status, text = resp.status, resp.read().decode('utf-8', 'replace')
        except urllib.error.HTTPError as e:
            status, text = e.code, e.read().decode('utf-8', 'replace')
        if status not in expect:
            raise ZenodoError(f'{method} {_path(url)} gave HTTP {status}: {text[:2000]}')
        return json.loads(text) if text.strip() else None

    def public_get(self, url):
        """GET a public address of the API without the token; redirects are followed (nothing secret is sent),
        and the answer must come from the same host. A gateway error is answered as in request."""
        for attempt in range(1, ATTEMPTS + 1):
            try:
                return self._public_get(url)
            except ZenodoError as e:
                if attempt == ATTEMPTS or not _gateway(e):
                    raise
                print(f'{str(e)[:100]}; sending it again', file=sys.stderr)
            time.sleep(WAIT)

    def _public_get(self, url):
        if urllib.parse.urlsplit(url).netloc != self.host:
            raise ZenodoError(f'Zenodo gave an address on another host: {url}')
        req = urllib.request.Request(url, headers={'Accept': 'application/json'})
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
                final, text = resp.geturl(), resp.read().decode('utf-8', 'replace')
        except urllib.error.HTTPError as e:
            raise ZenodoError(f'GET {_path(url)} gave HTTP {e.code}: {e.read().decode("utf-8", "replace")[:2000]}')
        if urllib.parse.urlsplit(final).netloc != self.host:
            raise ZenodoError(f'GET {_path(url)} ended on another host')
        return json.loads(text)


def citation_doi(path):
    with open(path, encoding='utf-8') as f:
        for line in f:
            m = re.match(r'^doi:\s*"?([^"\s]+)"?\s*$', line)
            if m:
                return m.group(1)
    raise ZenodoError(f'{path} names no DOI')


def md5(path):
    h = hashlib.md5(usedforsecurity=False)
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def latest_version(client, doi):
    """The deposition of the latest published version of the record whose concept DOI is doi. The public address
    of the concept record, .../api/records/CONCEPT, redirects to the record of the latest version; a deleted version
    is never read (on 2026-12-21 zenodo.org took 19 s or timed out on the latest version of a deleted one)."""
    m = re.fullmatch(r'10\.5281/zenodo\.(\d+)', doi)
    if not m:
        raise ZenodoError(f'{doi} of CITATION.cff is not a Zenodo DOI')
    concept = m.group(1)
    rec = client.public_get(f'{client.api}/records/{concept}')
    latest_id = str(rec.get('id', ''))
    if not latest_id.isdigit() or str(rec.get('conceptrecid')) != concept or rec.get('conceptdoi') != doi:
        raise ZenodoError(f'{doi} of CITATION.cff is not the concept DOI of a record: it leads to record '
                          f'{latest_id or "?"} of the concept DOI {rec.get("conceptdoi")}')
    dep = client.request('GET', f'/deposit/depositions/{latest_id}')
    if dep.get('conceptdoi') != doi:
        raise ZenodoError(f'deposition {latest_id} belongs to the concept DOI {dep.get("conceptdoi")}, not to {doi}')
    return latest_id, dep


def metadata(path, version, date, tag_url, files, previous=None):
    """The metadata of the new version: those Zenodo holds for the previous version, in its own terms (such as
    its license identifier), without the DOI and the access conditions of that version, with the title, creators,
    keywords and description of .zenodo.json and the version, date, open access and link to the tag."""
    with open(path, encoding='utf-8') as f:
        own = json.load(f)
    # files_note describes the files (not a Zenodo field); related_identifiers of .zenodo.json are added to the tag
    files_note = own.pop('files_note', None)
    extra = own.pop('related_identifiers', [])
    drop = ('doi', 'prereserve_doi', 'access_conditions', 'embargo_date', 'related_identifiers', 'description')
    meta = {k: v for k, v in (previous or {}).items() if k not in drop}
    meta.update({k: own[k] for k in ('title', 'upload_type', 'creators', 'keywords') if k in own})
    meta['license'] = meta.get('license') or own['license']
    names = ''.join(f'<li>{html.escape(os.path.basename(p))}</li>' for p in files)
    if files_note is None:
        files_note = ('The source code of the tag, the wheel and the source distribution (the same files as on PyPI), '
                      'and the Docker image for linux/amd64 and linux/arm64, which runs Panel-MIC with Python, NumPy, '
                      'SciPy and openpyxl fixed to the versions it was tested with, so that it gives the same results '
                      'whatever happens to these libraries later (docker load --input FILE; docker/README.md in the '
                      'source explains it). SHA256SUMS.txt gives the SHA-256 of every file.')
    meta['description'] = (f'<p>{html.escape(own["description"])}</p>'
                           f'<p>Version {html.escape(version)}. {html.escape(files_note)}</p><ul>{names}</ul>')
    meta['version'] = version
    meta['publication_date'] = date
    meta['access_right'] = 'open'
    meta['related_identifiers'] = [{'identifier': tag_url, 'relation': 'isSupplementTo'}] + list(extra)
    return meta


def file_names(files):
    for p in files:
        if not os.path.isfile(p):
            raise ZenodoError(f'no such file: {p}')
    names = [os.path.basename(p) for p in files]
    if len(set(names)) != len(names):
        raise ZenodoError('two files have the same name')
    return names


def upload(client, url, path, size):
    """PUT one file. A gateway error (HTTP 502, 503, 504) says nothing about whether the file arrived, and a PUT
    to the same name replaces it, so the file is sent again, up to ATTEMPTS times."""
    for attempt in range(1, ATTEMPTS + 1):
        with open(path, 'rb') as body:
            try:
                return client.request('PUT', url, body=body, size=size, expect=(200, 201))
            except ZenodoError as e:
                if attempt == ATTEMPTS or not _gateway(e):
                    raise
                print(f'{os.path.basename(path)}: {str(e)[:80]}; sending it again', file=sys.stderr)
        time.sleep(WAIT)


def clear_left_drafts(client, latest):
    """Delete the files of every unpublished draft of the record (left by a run that stopped before publishing).
    Zenodo refuses a new version while such a draft holds files, and returns the same draft once it is empty.
    As zenodo.org answered on 2026-12-21: the list of all versions of a concept includes the draft, with
    submitted false; the latest version does not name it."""
    concept = str(latest.get('conceptrecid', ''))
    if not concept.isdigit():
        raise ZenodoError('the latest version names no concept record')
    found = client.request('GET', f'/deposit/depositions?q=conceptrecid:{concept}&all_versions=true&size=100') or []
    for d in found:
        if d.get('submitted') or str(d.get('conceptrecid')) != concept:
            continue
        held = client.request('GET', f'/deposit/depositions/{d["id"]}/files') or []
        for f in held:
            client.request('DELETE', f'/deposit/depositions/{d["id"]}/files/{f["id"]}', expect=(204,))
        print(f'unpublished draft {d["id"]} of an earlier run: {len(held)} file(s) removed')


def fill_and_publish(client, draft_id, bucket, files, names, meta):
    """Upload the files to the draft, compare the MD5 and size Zenodo reports, set the metadata, check that the
    draft holds exactly these files, and publish it."""
    for p, name in zip(files, names):
        size = os.path.getsize(p)
        got = upload(client, f'{bucket}/{urllib.parse.quote(name)}', p, size)
        want = md5(p)
        if str(got.get('checksum', '')).split(':')[-1] != want or int(got.get('size', -1)) != size:
            raise ZenodoError(f'{name}: Zenodo holds {got.get("size")} bytes, {got.get("checksum")}; '
                              f'the file has {size} bytes, md5:{want}')
        print(f'uploaded {name} ({size} bytes, md5:{want})')
    client.request('PUT', f'/deposit/depositions/{draft_id}', json_body={'metadata': meta})
    held = sorted(f['filename'] for f in client.request('GET', f'/deposit/depositions/{draft_id}/files') or [])
    if held != sorted(names):
        raise ZenodoError(f'the draft holds {held}, not {sorted(names)}')
    return client.request('POST', f'/deposit/depositions/{draft_id}/actions/publish', expect=(202,))


def create(client, meta_path, version, date, tag_url, files):
    names = file_names(files)
    meta = metadata(meta_path, version, date, tag_url, files)
    if not meta.get('license'):
        raise ZenodoError(f'{meta_path} names no license')
    dep = client.request('POST', '/deposit/depositions', json_body={}, expect=(201,))
    return fill_and_publish(client, dep['id'], dep['links']['bucket'], files, names, meta)


def publish(client, doi, meta_path, version, date, tag_url, files):
    names = file_names(files)
    latest_id, latest = latest_version(client, doi)
    if latest.get('metadata', {}).get('version') == version:
        raise ZenodoError(f'the latest published version {latest_id} is already version {version}')
    meta = metadata(meta_path, version, date, tag_url, files, latest.get('metadata'))
    clear_left_drafts(client, latest)
    try:
        made = client.request('POST', f'/deposit/depositions/{latest_id}/actions/newversion', expect=(200, 201))
    except ZenodoError as e:
        if 'gave HTTP 400:' in str(e) and 'remove all files' in str(e):
            raise ZenodoError('Zenodo refuses a new version because an unpublished draft of this record still '
                              'holds files (left by a run that stopped before publishing). Discard that draft '
                              f'on Zenodo (My dashboard, Uploads, "Discard version") and run this again. {e}')
        raise
    draft_url = made.get('links', {}).get('latest_draft')
    if not draft_url:
        raise ZenodoError('Zenodo gave no new draft')
    draft = client.request('GET', draft_url)
    if draft.get('submitted') or str(draft.get('id')) == latest_id:
        raise ZenodoError(f'Zenodo gave no new draft (it named {draft.get("id")})')
    draft_id = draft['id']
    for f in client.request('GET', f'/deposit/depositions/{draft_id}/files') or []:
        client.request('DELETE', f'/deposit/depositions/{draft_id}/files/{f["id"]}', expect=(204,))
    return fill_and_publish(client, draft_id, draft['links']['bucket'], files, names, meta)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('command', choices=['check', 'publish', 'create'])
    ap.add_argument('--citation', help='CITATION.cff, whose doi is the concept DOI of the record (check, publish)')
    ap.add_argument('--metadata', help='.zenodo.json')
    ap.add_argument('--version')
    ap.add_argument('--date', help='publication date, YYYY-MM-DD')
    ap.add_argument('--tag-url')
    ap.add_argument('--api', default=API)
    ap.add_argument('files', nargs='*')
    # Intermixed: the files follow the options, after the command; parse_args of Python 3.11 and early 3.12
    # refuses them there.
    a = ap.parse_intermixed_args(argv)
    token = os.environ.get('ZENODO_TOKEN', '')
    try:
        if not token:
            raise ZenodoError('ZENODO_TOKEN is not set')
        client = Client(a.api, token)
        if a.command != 'create' and not a.citation:
            raise ZenodoError(f'{a.command} needs --citation')
        doi = citation_doi(a.citation) if a.command != 'create' else None
        if a.command == 'check':
            latest_id, _ = latest_version(client, doi)
            print(f'The token reads deposition {latest_id}, the latest version of {doi}.')
            return 0
        if not (a.metadata and a.version and a.date and a.tag_url and a.files):
            raise ZenodoError(f'{a.command} needs --metadata, --version, --date, --tag-url and the files')
        if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', a.date):
            raise ZenodoError(f'the date must be YYYY-MM-DD: {a.date}')
        if a.command == 'create':
            done = create(client, a.metadata, a.version, a.date, a.tag_url, a.files)
        else:
            done = publish(client, doi, a.metadata, a.version, a.date, a.tag_url, a.files)
        url = done.get('links', {}).get('html') or done.get('links', {}).get('record_html', '')
        line = f'Published version {a.version} on Zenodo: doi:{done.get("doi")} {url}'
        print(line)
        summary = os.environ.get('GITHUB_STEP_SUMMARY')
        if summary:
            with open(summary, 'a', encoding='utf-8') as f:
                f.write(line + '\n')
        return 0
    except (ZenodoError, OSError, ValueError, KeyError) as e:
        print(f'zenodo_release: {type(e).__name__}: {e}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
