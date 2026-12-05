#!/usr/bin/env python3
"""Dispatch another package build for recipes that failed in a completed run."""

import io
import json
import os
import re
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

TOKEN = os.environ['CONTINUE_TOKEN']
RUN_ID = os.environ['RUN_ID']
REPO = os.environ.get('GITHUB_REPOSITORY', 'huatien23/Tmod')
API = 'https://api.github.com'
HEADERS = {
    'Authorization': 'Bearer ' + TOKEN,
    'Accept': 'application/vnd.github+json',
    'User-Agent': 'tmod-continue',
    'Content-Type': 'application/json',
}
STATE = Path('build-audit/continue-last.txt')


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


OPENER = urllib.request.build_opener(NoRedirect)


def request(url, method='GET', payload=None, headers=None):
    data = None if payload is None else json.dumps(payload).encode()
    req = urllib.request.Request(url, data=data, headers=headers or HEADERS, method=method)
    delay = 2
    for attempt in range(5):
        try:
            with OPENER.open(req, timeout=120) as response:
                return response.status, response.read()
        except urllib.error.HTTPError as error:
            if error.code in (301, 302, 303, 307, 308) and error.headers.get('Location'):
                return error.code, error.headers.get('Location').encode()
            if error.code in (502, 503, 504) and attempt < 4:
                time.sleep(delay)
                delay *= 2
                continue
            raise
        except urllib.error.URLError:
            if attempt < 4:
                time.sleep(delay)
                delay *= 2
                continue
            raise
    raise RuntimeError(f'unreachable: {url}')


def download_redirect(url):
    code, location = request(url)
    if code not in (301, 302, 303, 307, 308):
        raise RuntimeError(f'{url} returned {code}')
    delay = 2
    last = None
    for attempt in range(5):
        try:
            req = urllib.request.Request(location.decode(), headers={'User-Agent': 'tmod-continue'})
            with urllib.request.urlopen(req, timeout=180) as response:
                return response.read()
        except urllib.error.HTTPError as error:
            last = error
            if error.code in (502, 503, 504) and attempt < 4:
                time.sleep(delay)
                delay *= 2
                continue
            raise
    raise last


def failed_from_artifacts():
    status, body = request(f'{API}/repos/{REPO}/actions/runs/{RUN_ID}/artifacts?per_page=100')
    if status != 200:
        return set(), False
    names = set()
    found = False
    for artifact in json.loads(body).get('artifacts', []):
        if not artifact['name'].startswith('failed-recipes'):
            continue
        found = True
        blob = download_redirect(artifact['archive_download_url'])
        with zipfile.ZipFile(io.BytesIO(blob)) as archive:
            for info in archive.infolist():
                text = archive.read(info).decode('utf-8', 'replace')
                names.update(re.findall(r'(?m)^[A-Za-z0-9+._-]+$', text))
    return names, found


def failed_from_logs():
    status, body = request(f'{API}/repos/{REPO}/actions/runs/{RUN_ID}/jobs?per_page=100')
    if status != 200:
        raise RuntimeError(f'job list returned {status}')
    names = set()
    for job in json.loads(body).get('jobs', []):
        if not job['name'].startswith('build'):
            continue
        try:
            blob = download_redirect(f"{API}/repos/{REPO}/actions/jobs/{job['id']}/logs")
        except urllib.error.HTTPError as error:
            print('log unavailable', job['id'], error.code)
            continue
        for raw in blob.splitlines():
            line = re.sub(r'^\d{4}-\d{2}-\d{2}T[\d:.]+Z\s*', '', raw.decode('utf-8', 'replace').strip())
            match = re.fullmatch(r'Failed recipe: ([A-Za-z0-9+._-]+)', line)
            if match:
                names.add(match.group(1))
    return names


def package_names(blob):
    import gzip
    text = gzip.decompress(blob).decode('utf-8', 'replace')
    return {line[9:].strip() for line in text.splitlines() if line.startswith('Package: ')}


def repo_missing_count():
    import gzip
    status, blob = request('https://packages.termux.dev/apt/termux-main/dists/stable/main/binary-aarch64/Packages.gz', headers={'User-Agent': 'tmod-continue'})
    if status != 200:
        raise SystemExit(f'termux index returned {status}')
    wanted = package_names(blob)
    status, blob = request('https://huatien23.github.io/Tmod/apt/dists/stable/main/binary-aarch64/Packages.gz', headers={'User-Agent': 'tmod-continue'})
    have = package_names(blob) if status == 200 else set()
    page = 1
    while page <= 8:
        status, body = request(f'{API}/repos/{REPO}/releases?per_page=100&page={page}')
        if status != 200:
            break
        releases = json.loads(body)
        if not releases:
            break
        for rel in releases:
            if not rel['tag_name'].startswith(('tmod-main-', 'tmod-batch-', 'tmod-retry-')):
                continue
            for asset in rel.get('assets') or []:
                # Release metadata already contains every deb asset. Debian
                # package names cannot contain underscores, so this avoids
                # downloading hundreds of redirected Packages indexes.
                if asset['name'].endswith('.deb'):
                    have.add(asset['name'].split('_', 1)[0])
                    continue
                if asset['name'] not in ('Packages.gz', 'Packages'):
                    continue
                try:
                    raw = download_redirect(asset['browser_download_url'])
                except (urllib.error.HTTPError, urllib.error.URLError, RuntimeError, TimeoutError, OSError):
                    continue
                if asset['name'].endswith('.gz'):
                    have |= package_names(raw)
                else:
                    have |= {line[9:].strip() for line in raw.decode('utf-8', 'replace').splitlines() if line.startswith('Package: ')}
        if len(releases) < 100:
            break
        page += 1
    missing = wanted - have
    print('missing_packages', len(missing))
    return len(missing)


def dispatch_apk():
    if repo_missing_count() != 0:
        print('package repository is not complete, APK is not started')
        return
    status, body = request(
        f'{API}/repos/{REPO}/actions/workflows/tmod-build.yml/dispatches',
        'POST',
        {'ref': 'main'},
    )
    print('apk', status, body[:80])
    if status != 204:
        raise SystemExit(f'apk dispatch returned {status}')


def main():
    failed_names, found_artifacts = failed_from_artifacts()
    failed = sorted(failed_names if found_artifacts else failed_from_logs())
    print('failed', len(failed))
    if not failed:
        print('package batch has no failed recipes')
        dispatch_apk()
        return
    previous = set(STATE.read_text().split()) if STATE.is_file() else set()
    if previous == set(failed):
        # The failed list can be stable while other missing recipes have
        # never been scheduled. Re-enumerate the whole missing set before
        # giving up; this prevents one bad recipe from blocking all others.
        print('same failures as the last round, dispatching the full missing set')
        status, body = request(
            f'{API}/repos/{REPO}/actions/workflows/tmod-full-packages.yml/dispatches',
            'POST',
            {'ref': 'main', 'inputs': {'selection': 'missing'}},
        )
        print('dispatch missing', status, body[:120])
        if status != 204:
            raise SystemExit(f'missing dispatch returned {status}')
        return
    remote = 'https://x-access-token:${CONTINUE_TOKEN}@github.com/huatien23/Tmod.git'
    if os.system(f'git fetch "{remote}" main && git checkout -B main FETCH_HEAD') != 0:
        raise SystemExit('could not update main')
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text('\n'.join(failed) + '\n')
    if os.system('git add build-audit/continue-last.txt && git -c user.name=tmod-continue -c user.email=tmod-continue@localhost commit -m "Record recipes still failing"') != 0:
        raise SystemExit('could not record the failure list')
    push = os.system(f'git push "{remote}" HEAD:main')
    if push != 0:
        raise SystemExit('could not record the failure list, not dispatching another identical run')
    status, body = request(
        f'{API}/repos/{REPO}/actions/workflows/tmod-full-packages.yml/dispatches',
        'POST',
        {'ref': 'main', 'inputs': {'selection': 'missing', 'recipes': ' '.join(failed)}},
    )
    print('dispatch', status, body[:120])
    if status != 204:
        raise SystemExit(f'dispatch returned {status}')


if __name__ == '__main__':
    main()
