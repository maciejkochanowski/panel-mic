"""Files that are not part of the reproducibility package: the raw CRyPTIC files and, on request, the eight large outputs of the
clustered-sampling study. A file is accepted only when its size and SHA-256 equal the recorded values; a file
that is present with other content is never overwritten.

Standard library only.
"""
import http.client
import os
import shutil
import time
import urllib.error
import urllib.request
from pathlib import Path

from .compare import sha256_file

# Where the eight large outputs of the clustered-sampling study are published: release assets of the Panel-MIC
# repository, which holds this reproducibility package in its folder paper/. The tag is the one constant to change when another
# release holds the assets.
RELEASE_REPOSITORY = 'https://github.com/maciejkochanowski/panel-mic'
RELEASE_TAG = 'paper-v1.0.5'

ATTEMPTS = 12                  # per address; a transfer that ends early continues from where it stopped
TIMEOUT = 60
USER_AGENT = 'panel-mic-paper-reproduce'


def release_url(name):
    return f'{RELEASE_REPOSITORY}/releases/download/{RELEASE_TAG}/{name}'


def check(path, expected_bytes, expected_sha256):
    """'ok', 'absent' or a description of the mismatch."""
    path = Path(path)
    if not path.is_file():
        return 'absent'
    size = path.stat().st_size
    if size != expected_bytes:
        return f'{size} bytes, expected {expected_bytes}'
    got = sha256_file(path)
    if got != expected_sha256:
        return f'SHA-256 {got}, expected {expected_sha256}'
    return 'ok'


def addresses(url):
    """The address as recorded, then the same address over http. The content is verified by size and SHA-256
    in both cases, so the transport does not decide whether a file is accepted."""
    out = [url]
    if url.startswith('https://ftp.ebi.ac.uk/'):
        out.append('http://' + url[len('https://'):])
    return out


def _transfer(address, part, have):
    """Append to the partial file from byte `have` on (HTTP Range); start again from zero when the server does not
    continue a transfer. Returns the size of the partial file afterwards."""
    headers = {'User-Agent': USER_AGENT}
    if have:
        headers['Range'] = f'bytes={have}-'
    req = urllib.request.Request(address, headers=headers)
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        resumed = have and getattr(resp, 'status', 200) == 206
        with open(part, 'ab' if resumed else 'wb') as fh:
            try:
                shutil.copyfileobj(resp, fh, 1 << 20)
            except (OSError, http.client.HTTPException):
                pass                                    # keep what arrived; the size check below decides
    return part.stat().st_size


def download(url, dest, expected_bytes, expected_sha256, log=print):
    """Download url to dest and verify it. A transfer that ends early is continued from where it stopped.
    Returns (address used or None, message)."""
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + '.part')
    last = 'no attempt made'
    for address in addresses(url):
        part.unlink(missing_ok=True)
        have = 0
        for attempt in range(1, ATTEMPTS + 1):
            try:
                got = _transfer(address, part, have)
            except urllib.error.HTTPError as err:
                last = f'{address}: {err}'
                if 400 <= err.code < 500 and err.code not in (408, 429):
                    log(f'  download failed ({last})')
                    break                               # the address answers that it has no such file
                log(f'  download failed ({last}), attempt {attempt} of {ATTEMPTS}')
                time.sleep(2)
                continue
            except (urllib.error.URLError, OSError, ValueError, http.client.HTTPException) as err:
                last = f'{address}: {err}'
                log(f'  download failed ({last}), attempt {attempt} of {ATTEMPTS}')
                time.sleep(2)
                continue
            if got < expected_bytes:
                last = f'{address}: the transfer ended after {got:,} of {expected_bytes:,} bytes'
                if got > have:
                    log(f'  {last}; continuing')
                else:
                    log(f'  {last}, attempt {attempt} of {ATTEMPTS}')
                    time.sleep(2)
                have = got
                continue
            state = check(part, expected_bytes, expected_sha256)
            if state == 'ok':
                os.replace(part, dest)
                return address, 'downloaded and verified'
            last = f'{address}: downloaded file rejected ({state})'
            log('  ' + last)
            break                                       # complete but wrong content: do not ask this address again
        part.unlink(missing_ok=True)
    return None, last


def obtain(name, expected, folders, download_to=None, url=None, log=print):
    """Find one file by name in the given folders, or download it.

    Returns dict(name, status, path, source, detail) with status 'ok', 'absent', 'wrong' or 'failed'.
    A file found with the wrong content gives 'wrong' and is left as it is."""
    for folder in folders:
        if folder is None:
            continue
        p = Path(folder) / name
        state = check(p, expected['bytes'], expected['sha256'])
        if state == 'ok':
            return dict(name=name, status='ok', path=p, source='found', detail='size and SHA-256 verified')
        if state != 'absent':
            return dict(name=name, status='wrong', path=p, source='found', detail=state)
    if download_to is None or url is None:
        return dict(name=name, status='absent', path=None, source=None, detail='not present')
    log(f'  downloading {name} ({expected["bytes"]:,} bytes)')
    used, message = download(url, Path(download_to) / name, expected['bytes'], expected['sha256'], log)
    if used:
        return dict(name=name, status='ok', path=Path(download_to) / name, source=used, detail=message)
    return dict(name=name, status='failed', path=None, source=None, detail=message)
