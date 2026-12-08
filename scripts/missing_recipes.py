"""Compare published arm64 package names and resolve their source recipes."""
import gzip
import json
import re
import urllib.request


def index_names(base):
    path = '/dists/stable/main/binary-aarch64/Packages.gz'
    with urllib.request.urlopen(base + path, timeout=90) as response:
        return set(re.findall(rb'^Package: (\S+)', gzip.decompress(response.read()), re.M))


def missing_recipes(paths, available, token):
    wanted = index_names('https://packages.termux.dev/apt/termux-main')
    have = index_names('https://huatien23.github.io/Tmod/apt')
    page = 1
    while True:
        url = f'https://api.github.com/repos/huatien23/Tmod/releases?per_page=100&page={page}'
        request = urllib.request.Request(url)
        request.add_unredirected_header('Authorization', 'Bearer ' + token)
        with urllib.request.urlopen(request, timeout=90) as response:
            releases = json.load(response)
        for release in releases:
            if release['draft'] or not release['tag_name'].startswith(('tmod-main-', 'tmod-retry-', 'tmod-batch-')):
                continue
            for asset in release['assets']:
                name = asset['name']
                if asset['size'] and asset['state'] == 'uploaded' and name.endswith(('_all.deb', '_aarch64.deb', '_arm64.deb')):
                    have.add(name.split('_', 1)[0].encode())
        if len(releases) < 100:
            break
        page += 1
    owners = {}
    for path in paths:
        match = re.fullmatch(r'packages/([^/]+)/([^/]+)\.subpackage\.sh', path)
        if match:
            owners[match[2]] = match[1]
    recipes, unresolved = set(), []
    for raw in sorted(wanted - have):
        name = raw.decode()
        owner = name if name in available else owners.get(name)
        if not owner and name.endswith('-static'):
            owner = name[:-7]
        if owner in available:
            recipes.add(owner)
        else:
            unresolved.append(name)
    import sys
    print(f'{len(wanted-have)} missing packages, {len(recipes)} recipes, unresolved: {unresolved}', file=sys.stderr)
    return sorted(recipes)
